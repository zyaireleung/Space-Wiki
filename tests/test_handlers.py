from pathlib import Path

import pytest

from wiki_pipeline.handlers import run_job
from wiki_pipeline.models import Job, SubRawSpec, TaskSection


def test_registry_has_all_v1_raw_types():
    from wiki_pipeline.handlers import registry

    assert registry.types() == ("Audio", "Document", "Image", "Subtitle", "Video")


def test_unsupported_handler_is_explicit(monkeypatch, tmp_path: Path):
    job = Job(source=tmp_path / "demo.pdf", type="Document", subtype="PDF")
    with pytest.raises(NotImplementedError, match="Document handler"):
        run_job(job, object(), object(), None)


def test_subraw_and_task_section_models():
    section = TaskSection("01", "正文", 0, 2, ["![[a.png]]"])
    sub = SubRawSpec(Path("a.png"), Path("wiki/raw/a.png"))
    assert section.evidence == ["![[a.png]]"]
    assert sub.meta is None
