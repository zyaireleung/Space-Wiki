import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Sequence

from wiki_pipeline.config import OmniAsrConfig

_SCRIPT = Path(__file__).with_name("omni_remote.py")
_SENSITIVE = ("api_key", "token", "authorization", "password", "secret")


class OmniAsrError(RuntimeError):
    def __init__(self, message: str, raw_output: str | None = None):
        super().__init__(message)
        self.raw_output = raw_output


def _safe_tail(text: str | None, limit: int = 300) -> str:
    if not text:
        return ""
    lines = [
        line
        for line in str(text).splitlines()
        if not any(marker in line.lower() for marker in _SENSITIVE)
    ]
    return "\n".join(lines).strip()[-limit:]


def _command_error(label: str, completed) -> OmniAsrError:
    tail = _safe_tail(completed.stderr or completed.stdout)
    message = f"OmniAsrError: {label} exit {completed.returncode}"
    if tail:
        message += "\n" + tail
    return OmniAsrError(message[:500])


def _clean_message(message: str, limit: int = 500) -> str:
    lines = [
        line
        for line in str(message).splitlines()
        if not any(marker in line.lower() for marker in _SENSITIVE)
    ]
    return "\n".join(lines).strip()[:limit]


class OmniAsrClient:
    def __init__(self, config: OmniAsrConfig):
        self.config = config

    def _ssh_argv(self, remote_command: str) -> list[str]:
        return [
            "ssh",
            "-o",
            "BatchMode=yes",
            self.config.ssh_target,
            remote_command,
        ]

    def _scp_argv(self, *args: str) -> list[str]:
        return ["scp", "-o", "BatchMode=yes", *args]

    def _run(self, argv: list[str], timeout: float | None = None):
        try:
            return subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            raise OmniAsrError(
                _clean_message(f"TimeoutExpired: {error}")
            ) from error
        except OSError as error:
            raise OmniAsrError(
                _clean_message(f"{type(error).__name__}: {error}")
            ) from error

    def transcribe_windows(self, windows: Sequence[Path]) -> list[str]:
        if not windows:
            return []
        local_tmp = Path(tempfile.mkdtemp(prefix="wikipi-omni-"))
        remote_dir: str | None = None
        try:
            remote_root = self.config.remote_dir.rstrip("/") or "/"
            pattern = f"{remote_root}/wikipi-omni-XXXXXX"
            create_cmd = f"mktemp -d {shlex.quote(pattern)}"
            created = self._run(
                self._ssh_argv(create_cmd),
                timeout=self.config.timeout_sec,
            )
            if created.returncode != 0:
                raise _command_error("mktemp", created)
            lines = [line.strip() for line in (created.stdout or "").splitlines() if line.strip()]
            if not lines:
                raise OmniAsrError("OmniAsrError: mktemp returned no path")
            remote_dir = lines[-1]

            local_windows: list[Path] = []
            manifest_windows = []
            for index, source in enumerate(windows):
                name = f"window_{index:03d}.wav"
                target = local_tmp / name
                shutil.copy2(Path(source), target)
                local_windows.append(target)
                manifest_windows.append(
                    {
                        "index": index,
                        "path": f"{remote_dir.rstrip('/')}/{name}",
                    }
                )
            manifest = {
                "prompt": self.config.prompt,
                "windows": manifest_windows,
            }
            manifest_path = local_tmp / "manifest.json"
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
            )

            remote_dest = f"{self.config.ssh_target}:{shlex.quote(remote_dir)}/"
            upload = self._run(
                self._scp_argv(
                    str(_SCRIPT),
                    *[str(path) for path in local_windows],
                    str(manifest_path),
                    remote_dest,
                ),
                timeout=self.config.timeout_sec,
            )
            if upload.returncode != 0:
                raise _command_error("scp upload", upload)

            python_argv = shlex.split(self.config.python)
            if not python_argv:
                raise OmniAsrError("OmniAsrError: empty python command")
            remote_args = python_argv + [
                "omni_remote.py",
                "--model",
                self.config.model_path,
                "--manifest",
                "manifest.json",
                "--out",
                "results.jsonl",
            ]
            remote_command = (
                f"cd {shlex.quote(remote_dir)} && "
                + " ".join(shlex.quote(item) for item in remote_args)
            )
            executed = self._run(
                self._ssh_argv(remote_command),
                timeout=self.config.timeout_sec,
            )
            if executed.returncode != 0:
                raise _command_error("remote run", executed)

            local_results = local_tmp / "results.jsonl"
            remote_results = f"{remote_dir.rstrip('/')}/results.jsonl"
            download = self._run(
                self._scp_argv(
                    f"{self.config.ssh_target}:{shlex.quote(remote_results)}",
                    str(local_results),
                ),
                timeout=self.config.timeout_sec,
            )
            if download.returncode != 0:
                raise _command_error("scp results", download)

            raw_results = local_results.read_text(encoding="utf-8")
            return self._parse(raw_results, len(windows))
        finally:
            if remote_dir:
                try:
                    cleanup = subprocess.run(
                        self._ssh_argv(f"rm -rf {shlex.quote(remote_dir)}"),
                        capture_output=True,
                        text=True,
                        timeout=min(60, max(10, self.config.timeout_sec)),
                    )
                    _ = cleanup
                except Exception:
                    pass
            shutil.rmtree(local_tmp, ignore_errors=True)

    def _parse(self, raw_results: str, count: int) -> list[str]:
        records: dict[int, str] = {}
        for line in raw_results.splitlines():
            if not line.strip():
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError as error:
                raise OmniAsrError(
                    _clean_message(f"OmniAsrError: results.jsonl parse error: {error}"),
                    raw_output=raw_results[:4000],
                ) from error
            if not isinstance(data, dict) or "index" not in data:
                raise OmniAsrError(
                    _clean_message("OmniAsrError: invalid result record"),
                    raw_output=raw_results[:4000],
                )
            index = data["index"]
            if not isinstance(index, int) or isinstance(index, bool):
                raise OmniAsrError(
                    _clean_message("OmniAsrError: invalid result index"),
                    raw_output=raw_results[:4000],
                )
            if index in records:
                raise OmniAsrError(
                    _clean_message(f"OmniAsrError: duplicate index {index}")
                )
            if "error" in data and data["error"]:
                raise OmniAsrError(
                    _clean_message(
                        f"OmniAsrError: window {index} failed: {data['error']}"
                    )
                )
            text = data.get("text")
            if not isinstance(text, str):
                raise OmniAsrError(
                    _clean_message(
                        f"OmniAsrError: invalid text for window {index}"
                    ),
                    raw_output=raw_results[:4000],
                )
            records[index] = text
        missing = [index for index in range(count) if index not in records]
        if missing:
            raise OmniAsrError(
                _clean_message(
                    "OmniAsrError: missing window indexes: "
                    + ", ".join(str(index) for index in missing)
                )
            )
        extra = [index for index in records if index < 0 or index >= count]
        if extra:
            raise OmniAsrError(
                _clean_message(
                    "OmniAsrError: unexpected window indexes: "
                    + ", ".join(str(index) for index in sorted(extra))
                )
            )
        return [records[index] for index in range(count)]
