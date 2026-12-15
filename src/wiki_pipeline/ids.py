import hashlib
import re
from pathlib import Path


def _slug(raw_filename: str) -> str:
    stem = Path(raw_filename).stem
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", stem).strip("-").lower()
    return cleaned[:40] or "raw"


def task_id(task_name: str) -> str:
    stem = Path(task_name).stem
    digest = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:12]
    return f"task-{digest}"


def vector_id_raw(raw_filename: str, content: bytes | Path | None = None) -> str:
    payload = (
        content.read_bytes()
        if isinstance(content, Path)
        else content
        if content is not None
        else raw_filename.encode("utf-8")
    )
    digest = hashlib.sha256(payload).hexdigest()[:6]
    return f"vec-raw-{_slug(raw_filename)}-{digest}"


def vector_id_task(task_id: str) -> str:
    return f"vec-{task_id}"
