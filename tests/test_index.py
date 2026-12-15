import json
from datetime import datetime
from pathlib import Path

from wiki_pipeline.frontmatter import MetaDoc, TaskDoc, render_meta, render_task
from wiki_pipeline.index import render_indexes

NOW = datetime(2026, 11, 18, 10, 0)


def doc(name: str, subtype: str = "Guide") -> MetaDoc:
    return MetaDoc(
        title=name,
        type="Video",
        subtype=subtype,
        tags=[],
        source=f"[[{name.removesuffix('_meta')}.mp4]]",
        related=[],
        meta=[],
        created=NOW,
        updated=NOW,
    )


def test_render_indexes_merges_existing_and_current(tmp_path):
    (tmp_path / "meta").mkdir()
    (tmp_path / "task").mkdir()
    old = doc("old_meta")
    (tmp_path / "meta" / "old_meta.md").write_text(render_meta(old), encoding="utf-8")

    new = doc("new_meta")
    task = TaskDoc(
        title="new_task",
        type="Video",
        subtype="Guide",
        tags=[],
        source="[[new.mp4]]",
        related=[],
        meta=[],
        created=NOW,
        updated=NOW,
    )
    writes = render_indexes(tmp_path, extra_meta=new, extra_task=task)
    assert [path.name for path, _ in writes] == [
        "sources_index.md",
        "tasks_index.md",
        "sources.json",
        "tasks.json",
    ]

    texts = {path.name: text for path, text in writes}
    assert "new_meta.md" in texts["sources_index.md"]
    assert "old_meta.md" in texts["sources_index.md"]
    assert texts["sources_index.md"].index("new_meta.md") < texts["sources_index.md"].index(
        "old_meta.md"
    )
    rows = json.loads(texts["sources.json"])
    assert [row["file"] for row in rows] == ["new_meta.md", "old_meta.md"]
    assert rows[0]["subtype"] == "Guide"


def test_none_subtype_renders_empty(tmp_path):
    writes = render_indexes(tmp_path, extra_meta=doc("plain_meta", ""), extra_task=None)
    assert "| plain_meta.md | plain_meta | Video |  |" in writes[0][1]


def test_render_indexes_does_not_write(tmp_path):
    render_indexes(tmp_path, extra_meta=doc("x_meta"), extra_task=None)
    assert not (tmp_path / "index").exists()
