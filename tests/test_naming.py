from pathlib import Path

from wiki_pipeline.ids import vector_id_raw, vector_id_task
from wiki_pipeline.naming import ensure_unique_raw, meta_name, task_name


def test_duplicate_raw_gets_numeric_suffix(tmp_path: Path):
    (tmp_path / "a.mp4").write_bytes(b"x")
    assert ensure_unique_raw(tmp_path, "a.mp4") == "a_2.mp4"


def test_meta_and_task_names_keep_raw_stem():
    assert meta_name("a.mp4") == "a_meta.md"
    assert task_name("a") == "a_task.md"


def test_vector_ids_are_stable_and_layer_scoped():
    raw_id = vector_id_raw("a.mp4")
    assert raw_id == vector_id_raw("a.mp4")
    assert raw_id.startswith("vec-raw-")
    assert vector_id_task("task-000001") == "vec-task-000001"
