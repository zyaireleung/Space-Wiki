from datetime import datetime
from pathlib import Path

from wiki_pipeline.frontmatter import render_meta
from wiki_pipeline.meta import build_meta
from wiki_pipeline.probe import VideoProbe


def test_video_meta_sets_subtype_and_vector_id():
    probe = VideoProbe(
        path=Path("demo.mp4"),
        duration_sec=27,
        width=1920,
        height=1080,
        fps=30,
        has_audio=True,
    )
    doc = build_meta(
        raw_filename="demo.mp4",
        probe=probe,
        subtype="Guide",
        vector_id="vec-raw-demo-abc123",
        now=datetime(2026, 11, 18, 10, 0),
    )
    text = render_meta(doc)
    assert "subtype: Guide" in text
    assert "source:" not in text
    assert '  - "width: 1920"' in text
    assert '  - "height: 1080"' in text
    assert '  - "vector_id: vec-raw-demo-abc123"' in text
    assert "task_id:" not in text
