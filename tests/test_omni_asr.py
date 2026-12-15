import json
import shlex
import subprocess
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import wiki_pipeline.providers.omni_asr as omni_asr
from wiki_pipeline.config import OmniAsrConfig, Settings, load_settings
from wiki_pipeline.providers.factory import build_providers
from wiki_pipeline.providers.omni_asr import OmniAsrClient, OmniAsrError
from wiki_pipeline.providers.omni_remote import extract_text


def make_config(**overrides):
    values = dict(
        ssh_target="zyaire@192.168.1.112",
        python="uv run --with mlx-vlm --with mlx python",
        model_path="/Users/zyaire/.omlx/models/Qwen3-Omni-30B-A3B-Instruct-4bit",
        prompt="请将这段中文语音转换为纯文本。",
        timeout_sec=900,
        remote_dir="/tmp",
    )
    values.update(overrides)
    return OmniAsrConfig(**values)


def test_load_settings_reads_omni_asr_config(tmp_path: Path):
    config = tmp_path / "providers.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "guide_screenshots": False,
                "providers": {
                    "asr": {
                        "base_url": "http://x/v1",
                        "model": "m",
                        "endpoint": "/audio/transcriptions",
                    }
                },
                "omni_asr": {
                    "ssh_target": "user@host",
                    "python": "python3",
                    "model_path": "/models/omni",
                    "remote_dir": "/tmp/omni",
                },
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(config, tmp_path / "wiki")
    assert settings.omni_asr is not None
    assert settings.omni_asr.ssh_target == "user@host"
    assert settings.omni_asr.python == "python3"
    assert settings.omni_asr.timeout_sec == 900
    assert settings.omni_asr.prompt


def test_factory_optional_omni_and_required_providers(tmp_path: Path):
    required = {
        name: {
            "base_url": "http://x/v1",
            "model": "m",
            "endpoint": "/" + name,
        }
        for name in ("asr", "vision", "embedding", "llm")
    }
    with pytest.raises(ValueError, match="missing providers: vision"):
        build_providers(
            Settings(wiki_root=tmp_path, providers={"asr": required["asr"]})
        )
    without = build_providers(Settings(wiki_root=tmp_path, providers=required))
    assert without.omni_asr is None

    configured = build_providers(
        Settings(
            wiki_root=tmp_path,
            providers=required,
            omni_asr=make_config(),
        )
    )
    assert isinstance(configured.omni_asr, OmniAsrClient)


def test_extract_text_variants():
    assert extract_text("abc") == "abc"
    assert extract_text(SimpleNamespace(text="obj")) == "obj"
    assert extract_text({"text": "t"}) == "t"
    assert extract_text({"response": "r"}) == "r"
    assert extract_text({"output": "o"}) == "o"


class FakeRunner:
    def __init__(self, results_text="", fail_on=None, stderr="", returncode=0, timeout_on=None, made_dir="/tmp/wikipi-omni-ABCDEF"):
        self.results_text = results_text
        self.fail_on = fail_on
        self.stderr = stderr
        self.returncode = returncode
        self.timeout_on = timeout_on
        self.made_dir = made_dir
        self.calls = []

    def __call__(self, argv, capture_output=True, text=True, timeout=None):
        self.calls.append(list(argv))
        index = len(self.calls)
        if self.timeout_on == index:
            raise subprocess.TimeoutExpired(argv, timeout or 0)
        if self.fail_on == index:
            return SimpleNamespace(returncode=self.returncode or 1, stdout="", stderr=self.stderr)
        if index == 1:
            return SimpleNamespace(returncode=0, stdout=self.made_dir + "\n", stderr="")
        if index == 4:
            local_path = Path(argv[-1])
            local_path.write_text(self.results_text, encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def test_client_success_jsonl_and_cleanup(tmp_path: Path, monkeypatch):
    audio = tmp_path / "window with space.wav"
    audio.write_bytes(b"wav")
    audio_two = tmp_path / "second.wav"
    audio_two.write_bytes(b"wav")
    local_tmp = tmp_path / "local dir with space"
    local_tmp.mkdir()
    monkeypatch.setattr(omni_asr.tempfile, "mkdtemp", lambda prefix="": str(local_tmp))
    runner = FakeRunner(
        results_text='{"index": 1, "text": "第二窗"}\n{"index": 0, "text": "第一窗"}\n',
        made_dir="/tmp/omni dir with space/wikipi-omni-ABCDEF",
    )
    monkeypatch.setattr(omni_asr.subprocess, "run", runner)
    client = OmniAsrClient(make_config(remote_dir="/tmp/omni dir with space"))
    texts = client.transcribe_windows([audio, audio_two])
    assert texts == ["第一窗", "第二窗"]

    create, upload, run, download, cleanup = runner.calls
    assert create[:4] == ["ssh", "-o", "BatchMode=yes", "zyaire@192.168.1.112"]
    assert shlex.quote("/tmp/omni dir with space/wikipi-omni-XXXXXX") in create[-1]
    assert upload[:3] == ["scp", "-o", "BatchMode=yes"]
    assert upload[-1] == (
        "zyaire@192.168.1.112:"
        + shlex.quote("/tmp/omni dir with space/wikipi-omni-ABCDEF")
        + "/"
    )
    assert any("local dir with space" in part for part in upload)
    remote = run[-1]
    assert f"cd {shlex.quote('/tmp/omni dir with space/wikipi-omni-ABCDEF')} && " in remote
    assert "uv run --with mlx-vlm --with mlx python" in remote
    assert shlex.quote("/Users/zyaire/.omlx/models/Qwen3-Omni-30B-A3B-Instruct-4bit") in remote
    assert download[-2] == (
        "zyaire@192.168.1.112:"
        + shlex.quote("/tmp/omni dir with space/wikipi-omni-ABCDEF/results.jsonl")
    )
    assert cleanup[-1] == (
        f"rm -rf {shlex.quote('/tmp/omni dir with space/wikipi-omni-ABCDEF')}"
    )
    assert not local_tmp.exists()


def test_client_error_sanitizes_stderr_and_cleans_up(tmp_path: Path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"wav")
    runner = FakeRunner(
        fail_on=3,
        stderr="line ok\ntoken=SUPERSECRET\nauthorization: Bearer xyz\n",
        returncode=2,
    )
    monkeypatch.setattr(omni_asr.subprocess, "run", runner)
    client = OmniAsrClient(make_config())
    with pytest.raises(OmniAsrError) as excinfo:
        client.transcribe_windows([audio])
    message = str(excinfo.value)
    assert "exit 2" in message
    assert "SUPERSECRET" not in message
    assert "authorization" not in message.lower()
    assert len(message) <= 500
    assert runner.calls[-1][-1].startswith("rm -rf ")


def test_client_timeout_still_cleans_up(tmp_path: Path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"wav")
    runner = FakeRunner(timeout_on=3)
    monkeypatch.setattr(omni_asr.subprocess, "run", runner)
    client = OmniAsrClient(make_config(timeout_sec=5))
    with pytest.raises(OmniAsrError, match="TimeoutExpired"):
        client.transcribe_windows([audio])
    assert runner.calls[-1][-1].startswith("rm -rf ")


def test_client_jsonl_errors(tmp_path: Path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"wav")

    def run_with(results_text, count=1):
        runner = FakeRunner(results_text=results_text)
        monkeypatch.setattr(omni_asr.subprocess, "run", runner)
        inputs = [audio] if count == 1 else [audio, tmp_path / "b.wav"]
        if count == 2:
            inputs[1].write_bytes(b"wav")
        return OmniAsrClient(make_config()).transcribe_windows(inputs)

    with pytest.raises(OmniAsrError) as parse_error:
        run_with("{not json}\n")
    assert parse_error.value.raw_output == "{not json}\n"

    with pytest.raises(OmniAsrError) as truncated:
        run_with("x" * 5000)
    assert len(truncated.value.raw_output or "") == 4000

    with pytest.raises(OmniAsrError, match="missing window indexes: 1"):
        run_with('{"index": 0, "text": "ok"}\n', count=2)
    with pytest.raises(OmniAsrError, match="duplicate index"):
        run_with('{"index": 0, "text": "a"}\n{"index": 0, "text": "b"}\n')
    with pytest.raises(OmniAsrError, match="failed"):
        run_with('{"index": 0, "error": "oom"}\n')

    two = tmp_path / "b.wav"
    two.write_bytes(b"wav")
    monkeypatch.setattr(omni_asr.subprocess, "run", FakeRunner(results_text='{"index": 0, "text": "a"}\n'))
    with pytest.raises(OmniAsrError, match="missing window indexes: 1"):
        OmniAsrClient(make_config()).transcribe_windows([audio, two])


def test_extract_text_rejects_non_string_fields():
    for value in (
        None,
        SimpleNamespace(text=None),
        {"text": None},
        {"text": 123},
        123,
        True,
        1.5,
        [],
        (),
        b"bytes",
        object(),
    ):
        with pytest.raises(ValueError):
            extract_text(value)
    with pytest.raises(ValueError):
        extract_text({"response": 123})
    with pytest.raises(ValueError):
        extract_text({"output": ["x"]})
    with pytest.raises(ValueError):
        extract_text({})


def test_remote_none_output_writes_error_record_not_text(tmp_path: Path, monkeypatch):
    import sys
    import types

    import wiki_pipeline.providers.omni_remote as omni_remote

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"prompt": "p", "windows": [{"index": 0, "path": "w.wav"}]}),
        encoding="utf-8",
    )
    out = tmp_path / "results.jsonl"

    fake_mlx_vlm = types.ModuleType("mlx_vlm")
    fake_mlx_vlm.load = lambda model: (SimpleNamespace(config=object()), object())
    fake_mlx_vlm.generate = lambda *args, **kwargs: None
    fake_prompt = types.ModuleType("mlx_vlm.prompt_utils")
    fake_prompt.apply_chat_template = lambda *args, **kwargs: "prompt"
    monkeypatch.setitem(sys.modules, "mlx_vlm", fake_mlx_vlm)
    monkeypatch.setitem(sys.modules, "mlx_vlm.prompt_utils", fake_prompt)

    assert omni_remote.main(
        ["--model", "m", "--manifest", str(manifest), "--out", str(out)]
    ) == 0
    raw = out.read_text(encoding="utf-8")
    record = json.loads(raw)
    assert record["index"] == 0
    assert "error" in record and "text" not in record
    assert '"text"' not in raw

    runner = FakeRunner(results_text=raw)
    monkeypatch.setattr(omni_asr.subprocess, "run", runner)
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"wav")
    with pytest.raises(OmniAsrError):
        OmniAsrClient(make_config()).transcribe_windows([audio])


def test_remote_error_record_sanitized_and_truncated(tmp_path: Path, monkeypatch):
    import sys
    import types

    import wiki_pipeline.providers.omni_remote as omni_remote

    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"prompt": "p", "windows": [{"index": 0, "path": "w.wav"}]}),
        encoding="utf-8",
    )
    out = tmp_path / "results.jsonl"

    def boom(*args, **kwargs):
        raise RuntimeError("token=SUPERSECRET\n" + "x" * 2000)

    fake_mlx_vlm = types.ModuleType("mlx_vlm")
    fake_mlx_vlm.load = lambda model: (SimpleNamespace(config=object()), object())
    fake_mlx_vlm.generate = boom
    fake_prompt = types.ModuleType("mlx_vlm.prompt_utils")
    fake_prompt.apply_chat_template = lambda *args, **kwargs: "prompt"
    monkeypatch.setitem(sys.modules, "mlx_vlm", fake_mlx_vlm)
    monkeypatch.setitem(sys.modules, "mlx_vlm.prompt_utils", fake_prompt)

    assert omni_remote.main(
        ["--model", "m", "--manifest", str(manifest), "--out", str(out)]
    ) == 0
    record = json.loads(out.read_text(encoding="utf-8"))
    assert "SUPERSECRET" not in record["error"]
    assert len(record["error"]) <= 300


def test_parse_rejects_invalid_text_types(tmp_path: Path):
    client = OmniAsrClient(make_config())
    invalid_payloads = [
        '{"index": 0, "text": null}\n',
        '{"index": 0}\n',
        '{"index": 0, "text": 123}\n',
        '{"index": 0, "text": true}\n',
        '{"index": 0, "text": ["a"]}\n',
        '{"index": 0, "text": {"a": "b"}}\n',
    ]
    for raw in invalid_payloads:
        with pytest.raises(OmniAsrError) as excinfo:
            client._parse(raw, 1)
        assert excinfo.value.raw_output == raw[:4000]
    assert client._parse('{"index": 0, "text": "合法文本"}\n', 1) == ["合法文本"]
    assert client._parse('{"index": 0, "text": ""}\n', 1) == [""]


def test_client_null_text_from_runner_raises(tmp_path: Path, monkeypatch):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"wav")
    runner = FakeRunner(results_text='{"index": 0, "text": null}\n')
    monkeypatch.setattr(omni_asr.subprocess, "run", runner)
    with pytest.raises(OmniAsrError) as excinfo:
        OmniAsrClient(make_config()).transcribe_windows([audio])
    assert excinfo.value.raw_output == '{"index": 0, "text": null}\n'
