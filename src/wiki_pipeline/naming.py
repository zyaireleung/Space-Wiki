from pathlib import Path


def ensure_unique_raw(raw_dir: Path, filename: str) -> str:
    candidate = filename
    stem, ext = Path(filename).stem, Path(filename).suffix
    index = 2
    while (raw_dir / candidate).exists():
        candidate = f"{stem}_{index}{ext}"
        index += 1
    return candidate


def meta_name(raw_filename: str) -> str:
    return f"{Path(raw_filename).stem}_meta.md"


def task_name(bundle_name: str) -> str:
    return f"{bundle_name}_task.md"
