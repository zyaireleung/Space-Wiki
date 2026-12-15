import json
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Bundle:
    run_id: str
    staging: Path
    raw_src: Path
    raw_dst: Path
    text_writes: list[tuple[Path, str]]
    vectors: dict[str, dict]
    manifest_entry: dict | None
    counter_value: int | None
    raw_writes: list[tuple[Path, Path]] | None = None


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _snapshot(paths: list[Path], backup_dir: Path) -> list[dict]:
    backup_dir.mkdir(parents=True, exist_ok=True)
    items = []
    for index, path in enumerate(paths):
        item = {"path": str(path), "existed": path.exists(), "backup": None}
        if path.exists():
            backup = backup_dir / str(index)
            shutil.copy2(path, backup)
            item["backup"] = str(backup)
        items.append(item)
    return items


def _restore(items: list[dict]) -> None:
    for item in reversed(items):
        path = Path(item["path"])
        if item["existed"]:
            shutil.copy2(item["backup"], path)
        elif path.exists():
            path.unlink()


def _rollback(journal: dict) -> None:
    raw_dsts = journal.get("raw_dsts") or [journal["raw_dst"]]
    for raw_dst in map(Path, raw_dsts):
        if raw_dst.exists():
            raw_dst.unlink()

    manifest = Path(journal["manifest_path"])
    if journal["manifest_existed"]:
        with manifest.open("r+b") as handle:
            handle.truncate(journal["manifest_len"])
    elif manifest.exists():
        manifest.unlink()

    _restore(journal["targets"])


def commit_bundle(root: Path, bundle: Bundle) -> None:
    state = root / "_state"
    journal_dir = state / "journal"
    journal_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = journal_dir / f"{bundle.run_id}.bak"

    vectors_path = root / ".vectors.json"
    counters_path = state / "counters.json"
    manifest_path = state / "manifest.jsonl"
    targets = [path for path, _ in bundle.text_writes] + [vectors_path, counters_path]

    raw_writes = bundle.raw_writes or [(bundle.raw_src, bundle.raw_dst)]
    journal = {
        "run_id": bundle.run_id,
        "status": "committing",
        "raw_dst": str(raw_writes[0][1]),
        "raw_dsts": [str(dst) for _, dst in raw_writes],
        "manifest_path": str(manifest_path),
        "manifest_existed": manifest_path.exists(),
        "manifest_len": manifest_path.stat().st_size if manifest_path.exists() else 0,
        "targets": _snapshot(targets, backup_dir),
    }
    journal_path = journal_dir / f"{bundle.run_id}.json"
    _write_text(journal_path, json.dumps(journal, ensure_ascii=False))

    try:
        for raw_src, raw_dst in raw_writes:
            raw_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(raw_src), str(raw_dst))

        for path, text in bundle.text_writes:
            _write_text(path, text)

        vectors = {}
        if vectors_path.exists():
            vectors = json.loads(vectors_path.read_text(encoding="utf-8"))
        vectors.update(bundle.vectors)
        _write_text(vectors_path, json.dumps(vectors, ensure_ascii=False))

        if bundle.manifest_entry is not None:
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            with manifest_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(bundle.manifest_entry, ensure_ascii=False) + "\n")

        if bundle.counter_value is not None:
            _write_text(counters_path, json.dumps({"task": bundle.counter_value}))
    except Exception:
        _rollback(journal)
        journal_path.unlink(missing_ok=True)
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise

    journal_path.unlink(missing_ok=True)
    shutil.rmtree(backup_dir, ignore_errors=True)


def recover_pending(root: Path) -> list[str]:
    journal_dir = root / "_state" / "journal"
    if not journal_dir.exists():
        return []

    recovered = []
    for path in sorted(journal_dir.glob("*.json")):
        journal = json.loads(path.read_text(encoding="utf-8"))
        if journal.get("status") == "committing":
            _rollback(journal)
            recovered.append(journal.get("run_id", path.stem))
        path.unlink(missing_ok=True)
        shutil.rmtree(journal_dir / f"{path.stem}.bak", ignore_errors=True)
    return recovered
