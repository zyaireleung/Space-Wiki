from datetime import datetime
from pathlib import Path

import yaml

from wiki_pipeline.frontmatter import MetaDoc, TaskDoc, read_meta, render_meta, render_task

NOW = datetime(2026, 11, 18, 10, 0)


def test_meta_single_source_empty_related_matches_actual_shape():
    doc = MetaDoc(
        title="demo_meta",
        type="Video",
        subtype=None,
        tags=["tag1"],
        source="[[demo.mp4]]",
        related=None,
        meta=[
            "duration_sec: 27",
            "width: 1920",
            "height: 1080",
            "url: ",
            "site: ",
            "creater: ",
            "creater_id: ",
            "vector_id: vec-raw-demo-abc123",
        ],
        created=NOW,
        updated=NOW,
        body="# demo_meta\n\n原文",
    )
    text = render_meta(doc)
    assert text.startswith('---\ntitle: "demo_meta"\ntype: Video\nsubtype:\n')
    assert 'tags:\n  - "tag1"\n' in text
    assert 'source: "[[demo.mp4]]"\n' in text
    assert "\nrelated:\n" in text
    assert '  - "width: 1920"\n' in text
    assert '  - "height: 1080"\n' in text
    assert "resolution:" not in text
    assert "created: 2026-11-18T10:00\n" in text
    assert "\n---\n# demo_meta\n\n原文\n" in text


def test_related_single_value_is_scalar_and_multi_value_is_list():
    single = MetaDoc(
        title="demo_audio_meta",
        type="Audio",
        subtype="Speech",
        tags=[],
        source="[[demo_audio.mp3]]",
        related="[[demo_subtitle.srt]]",
        meta=[],
        created=NOW,
        updated=NOW,
        body="",
    )
    single_text = render_meta(single)
    assert 'related: "[[demo_subtitle.srt]]"\n' in single_text
    assert "related:\n  -" not in single_text

    multi = MetaDoc(
        title="demo_meta",
        type="Video",
        subtype="Guide",
        tags=[],
        source="[[demo.mp4]]",
        related=["[[demo_audio.mp3]]", "[[demo_subtitle.srt]]"],
        meta=[],
        created=NOW,
        updated=NOW,
        body="",
    )
    multi_text = render_meta(multi)
    assert (
        "related:\n"
        '  - "[[demo_audio.mp3]]"\n'
        '  - "[[demo_subtitle.srt]]"\n'
    ) in multi_text


def test_task_source_follows_single_or_multi_shape():
    single = TaskDoc(
        title="demo_task",
        type="Image",
        subtype="",
        tags=[],
        source="[[demo.png]]",
        related=[],
        meta=["task_id: task-000001", "vector_id: vec-task-task-000001"],
        created=NOW,
        updated=NOW,
        body="# demo_task\n\n单图素材",
    )
    single_text = render_task(single)
    assert 'source: "[[demo.png]]"\n' in single_text

    multi = TaskDoc(
        title="demo_task",
        type="Video",
        subtype="Guide",
        tags=[],
        source=["[[demo.mp4]]", "[[demo_audio.mp3]]"],
        related=[],
        meta=["task_id: task-000001", "vector_id: vec-task-task-000001"],
        created=NOW,
        updated=NOW,
        body="# demo_task\n\n正文",
    )
    multi_text = render_task(multi)
    assert 'source:\n  - "[[demo.mp4]]"\n  - "[[demo_audio.mp3]]"\n' in multi_text
    assert "related:\n" in multi_text


def test_renderer_does_not_normalize_type_or_fill_subtype():
    doc = MetaDoc(
        title="demo_meta",
        type="PDF/CSV/DOCS",
        subtype="",
        tags=[],
        source="[[demo]]",
        related=[],
        meta=[],
        created=NOW,
        updated=NOW,
        body="",
    )
    text = render_meta(doc)
    assert "type: PDF/CSV/DOCS\n" in text
    assert "subtype:\n" in text
    assert "subtype: Original" not in text


def test_special_characters_survive_yaml():
    doc = MetaDoc(
        title="a: b #c",
        type="Video",
        subtype="Guide",
        tags=["x:y", "[z]", 'q"q'],
        source="[[a#b.mp4]]",
        related=None,
        meta=["url: https://example.com/a:b"],
        created=NOW,
        updated=NOW,
    )
    text = render_meta(doc)
    data = yaml.safe_load(text[4 : text.find("\n---\n", 4)])
    assert data["title"] == "a: b #c"
    assert data["tags"] == ["x:y", "[z]", 'q"q']
    assert data["source"] == "[[a#b.mp4]]"


def test_read_meta_round_trip(tmp_path: Path):
    doc = MetaDoc(
        title="demo_meta",
        type="Video",
        subtype="Guide",
        tags=["a:b"],
        source=["[[a.mp4]]", "[[b.mp4]]"],
        related=None,
        meta=["width: 1920", "height: 1080"],
        created=NOW,
        updated=NOW,
        body="# body\n\n原文",
    )
    path = tmp_path / "demo_meta.md"
    path.write_text(render_meta(doc), encoding="utf-8")
    loaded = read_meta(path)
    assert loaded.title == doc.title
    assert loaded.tags == doc.tags
    assert loaded.source == doc.source
    assert loaded.meta == doc.meta
    assert loaded.body == doc.body
