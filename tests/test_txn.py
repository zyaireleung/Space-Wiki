import json

import pytest

import wiki_pipeline.txn as txn
from wiki_pipeline.txn import Bundle, commit_bundle, recover_pending


def make_bundle(root, text_writes, run_id="run1"):
    staged = root / "_state" / "staging" / run_id / "demo.mp4"
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(b"video-bytes")
    return Bundle(
        run_id=run_id,
        staging=staged.parent,
        raw_src=staged,
        raw_dst=root / "raw" / "demo.mp4",
        text_writes=text_writes,
        vectors={"vec-raw": {"layer": "raw", "vector": [0.1]}},
        manifest_entry={"kind": "task", "task_id": "task-000001"},
        counter_value=1,
    )


def test_failure_rolls_back_files_and_state(tmp_path, monkeypatch):
    meta = tmp_path / "meta" / "demo_meta.md"
    task = tmp_path / "task" / "demo_task.md"
    vectors = tmp_path / ".vectors.json"
    vectors.write_text('{"keep": 1}', encoding="utf-8")
    counters = tmp_path / "_state" / "counters.json"
    counters.parent.mkdir(parents=True)
    counters.write_text('{"task": 7}', encoding="utf-8")

    bundle = make_bundle(tmp_path, [(meta, "meta"), (task, "task")])
    real = txn._write_text

    def boom(path, text):
        if path == task:
            raise RuntimeError("disk full")
        real(path, text)

    monkeypatch.setattr(txn, "_write_text", boom)
    with pytest.raises(RuntimeError, match="disk full"):
        commit_bundle(tmp_path, bundle)

    assert not (tmp_path / "raw" / "demo.mp4").exists()
    assert not meta.exists()
    assert not task.exists()
    assert vectors.read_text(encoding="utf-8") == '{"keep": 1}'
    assert counters.read_text(encoding="utf-8") == '{"task": 7}'
    assert not list((tmp_path / "_state" / "journal").glob("*.json"))


def test_index_failure_restores_all_four_files(tmp_path, monkeypatch):
    index = tmp_path / "index"
    index.mkdir()
    names = ["sources_index.md", "tasks_index.md", "sources.json", "tasks.json"]
    for name in names:
        (index / name).write_text(f"old:{name}", encoding="utf-8")

    writes = [(index / name, f"new:{name}") for name in names]
    bundle = make_bundle(tmp_path, writes)
    real = txn._write_text

    def boom(path, text):
        if path.name == "sources.json":
            raise RuntimeError("index failed")
        real(path, text)

    monkeypatch.setattr(txn, "_write_text", boom)
    with pytest.raises(RuntimeError, match="index failed"):
        commit_bundle(tmp_path, bundle)

    for name in names:
        assert (index / name).read_text(encoding="utf-8") == f"old:{name}"


def test_recover_pending_removes_half_written_files(tmp_path):
    journal_dir = tmp_path / "_state" / "journal"
    journal_dir.mkdir(parents=True)
    half = tmp_path / "meta" / "half.md"
    half.parent.mkdir()
    half.write_text("half", encoding="utf-8")
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "demo.mp4").write_bytes(b"x")

    journal = {
        "run_id": "dead",
        "status": "committing",
        "raw_dst": str(tmp_path / "raw" / "demo.mp4"),
        "manifest_path": str(tmp_path / "_state" / "manifest.jsonl"),
        "manifest_existed": False,
        "manifest_len": 0,
        "targets": [{"path": str(half), "existed": False, "backup": None}],
    }
    (journal_dir / "dead.json").write_text(json.dumps(journal), encoding="utf-8")

    assert recover_pending(tmp_path) == ["dead"]
    assert not half.exists()
    assert not (tmp_path / "raw" / "demo.mp4").exists()
    assert not list(journal_dir.glob("*.json"))


def test_success_commits_in_order(tmp_path):
    meta = tmp_path / "meta" / "demo_meta.md"
    index = tmp_path / "index" / "sources.json"
    bundle = make_bundle(tmp_path, [(meta, "meta"), (index, "[]")])

    commit_bundle(tmp_path, bundle)

    assert (tmp_path / "raw" / "demo.mp4").read_bytes() == b"video-bytes"
    assert meta.read_text(encoding="utf-8") == "meta"
    assert json.loads((tmp_path / ".vectors.json").read_text())["vec-raw"]["layer"] == "raw"
    assert json.loads((tmp_path / "_state" / "counters.json").read_text()) == {"task": 1}
    assert not list((tmp_path / "_state" / "journal").glob("*.json"))
