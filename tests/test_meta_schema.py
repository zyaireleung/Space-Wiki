from datetime import datetime

import pytest

from wiki_pipeline.frontmatter import MetaDoc
from wiki_pipeline.meta_schema import parse_meta_items, validate_meta

NOW = datetime(2026, 11, 18, 10, 0)
BASE = [
    "duration_sec: 27",
    "width: 1920",
    "height: 1080",
    "vector_id: vec-raw-demo",
    "url: ",
    "site: ",
    "creater: ",
    "creater_id: ",
]


def make_doc(type_name: str, subtype: str, meta: list[str], source=None) -> MetaDoc:
    return MetaDoc(
        title="demo_meta",
        type=type_name,
        subtype=subtype,
        tags=[],
        source=source,
        related=[],
        meta=meta,
        created=NOW,
        updated=NOW,
    )


def test_complete_video_meta_passes():
    assert validate_meta(make_doc("Video", "Guide", BASE)) == []


def test_missing_required_field_fails():
    meta = [item for item in BASE if not item.startswith("width:")]
    problems = validate_meta(make_doc("Video", "Guide", meta))
    assert "missing meta key: width" in problems


def test_source_keys_must_exist_but_may_be_empty():
    missing = [item for item in BASE if not item.startswith("url:")]
    assert "missing meta key: url" in validate_meta(make_doc("Video", "Guide", missing))

    empty = [item for item in BASE if not item.startswith("url:")]
    empty.append("url: ")
    assert validate_meta(make_doc("Video", "Guide", empty)) == []


def test_unknown_type_and_subtype_raise():
    with pytest.raises(ValueError, match="unknown type"):
        validate_meta(make_doc("video", "", BASE))
    with pytest.raises(ValueError, match="unknown subtype"):
        validate_meta(make_doc("Video", "Tutorial", BASE))


def test_task_id_and_unknown_keys_are_rejected():
    problems = validate_meta(
        make_doc("Video", "Guide", BASE + ["task_id: task-000001", "resolution: 1920x1080"])
    )
    assert "meta must not contain task_id" in problems
    assert "unknown meta key: resolution" in problems


def test_parse_meta_items_keeps_colons_in_values():
    fields = parse_meta_items(["url: https://example.com/a", "start: 00:05:03"])
    assert fields["url"] == "https://example.com/a"
    assert fields["start"] == "00:05:03"


def test_image_main_and_child_subtypes_are_distinct():
    meta = [
        "width: 100",
        "height: 100",
        "vector_id: vec-raw-x",
        "url: ",
        "site: ",
        "creater: ",
        "creater_id: ",
    ]
    assert validate_meta(make_doc("Image", "Characters", meta)) == []
    assert "main Image subtype must be empty or Characters" in validate_meta(
        make_doc("Image", "Screenshot", meta)
    )

    child = meta + ["timestamp: "]
    assert "child Image requires Cover/Screenshot/KeyFrame subtype" in validate_meta(
        make_doc("Image", "Characters", child, source="[[demo.mp4]]")
    )
    assert "Cover must not have timestamp" in validate_meta(
        make_doc("Image", "Cover", meta + ["timestamp: 00:00:01:00"], source="[[demo.mp4]]")
    )


def test_cover_requires_empty_timestamp():
    meta = [
        "width: 100",
        "height: 100",
        "vector_id: vec-raw-x",
        "timestamp: ",
        "url: ",
        "site: ",
        "creater: ",
        "creater_id: ",
    ]
    assert validate_meta(
        make_doc("Image", "Cover", meta, source="[[demo.mp4]]")
    ) == []
