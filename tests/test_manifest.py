import json
from pathlib import Path

from wiki_pipeline.manifest import CounterStore, Manifest


def test_task_id_preview_is_read_only(tmp_path: Path):
    path = tmp_path / "counters.json"
    store = CounterStore(path)
    assert store.peek_task_id() == "task-000001"
    assert store.peek_task_id() == "task-000001"
    assert not path.exists()


def test_preview_continues_from_disk(tmp_path: Path):
    path = tmp_path / "counters.json"
    path.write_text(json.dumps({"task": 2}), encoding="utf-8")
    before = path.read_bytes()
    assert CounterStore(path).peek_task_id() == "task-000003"
    assert path.read_bytes() == before


def test_manifest_reuses_task_for_same_bundle(tmp_path: Path):
    manifest = Manifest(tmp_path / "manifest.jsonl")
    manifest.append({"kind": "task", "bundle_key": "a.mp4", "task_id": "task-000001"})
    assert manifest.find_task("a.mp4") == "task-000001"
    assert manifest.find_task("other.mp4") is None
