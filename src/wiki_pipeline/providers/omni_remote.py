"""Remote Omni ASR runner executed on the SSH host.

This module only imports the standard library at import time; ``mlx_vlm`` is
imported lazily inside ``main`` so it can be unit tested without MLX.
"""

import argparse
import json
from pathlib import Path


_SENSITIVE = ("api_key", "token", "authorization", "password", "secret")
_ERROR_LIMIT = 300


def extract_text(out) -> str:
    if isinstance(out, str):
        return out
    if hasattr(out, "text"):
        value = out.text
        if isinstance(value, str):
            return value
        raise ValueError(
            f"expected str text attribute, got {type(value).__name__}"
        )
    if isinstance(out, dict):
        for key in ("text", "response", "output"):
            if key in out:
                value = out[key]
                if isinstance(value, str):
                    return value
                raise ValueError(
                    f"expected str for {key!r}, got {type(value).__name__}"
                )
        raise ValueError("dict output missing text/response/output key")
    raise ValueError(f"unsupported output type: {type(out).__name__}")


def _safe_error(error: Exception) -> str:
    message = f"{type(error).__name__}: {error}"
    lines = [
        line
        for line in message.splitlines()
        if not any(marker in line.lower() for marker in _SENSITIVE)
    ]
    return "\n".join(lines).strip()[:_ERROR_LIMIT]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    prompt_text = manifest.get("prompt") or "请将这段中文语音转换为纯文本。"
    windows = manifest.get("windows") or []

    from mlx_vlm import generate, load
    from mlx_vlm.prompt_utils import apply_chat_template

    model, processor = load(args.model)
    out_path = Path(args.out)
    with out_path.open("w", encoding="utf-8") as handle:
        for entry in windows:
            index = int(entry["index"])
            path = str(entry["path"])
            try:
                prompt = apply_chat_template(
                    processor, model.config, prompt_text, num_audios=1
                )
                output = generate(
                    model,
                    processor,
                    prompt,
                    audio=[path],
                    max_tokens=900,
                    temperature=0.0,
                    top_k=1,
                    top_p=0.1,
                    verbose=False,
                )
                record = {"index": index, "text": extract_text(output).strip()}
            except Exception as error:  # noqa: BLE001
                record = {
                    "index": index,
                    "error": _safe_error(error),
                }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
