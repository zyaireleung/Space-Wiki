import json
from datetime import datetime

from wiki_pipeline.frontmatter import MetaDoc, TaskDoc
from wiki_pipeline.models import AnalysisResult, RawContext, SubRawSpec
from wiki_pipeline.pipeline import commit_analysis

NOW = datetime(2026, 12, 10, 10, 0)


def _meta(title: str, type_name: str, subtype: str, source=None) -> MetaDoc:
    return MetaDoc(
        title=title,
        type=type_name,
        subtype=subtype,
        tags=[],
        source=source,
        related=[],
        meta=["vector_id: vec-placeholder"],
        created=NOW,
        updated=NOW,
        body=f"# {title}",
    )


def test_commit_analysis_writes_main_and_sub_raws_together(tmp_path):
    root = tmp_path / "wiki"
    staging = root / "_state" / "staging" / "run1"
    staging.mkdir(parents=True)
    video = staging / "demo.mp4"
    video.write_bytes(b"video")
    frame = staging / "demo_image_0001.png"
    frame.write_bytes(b"png")

    main_meta = _meta("demo_meta", "Video", "Guide")
    sub_meta = _meta(
        "demo_image_0001_meta", "Image", "Screenshot", source="[[demo.mp4]]"
    )
    task = TaskDoc(
        title="demo_task",
        type="Video",
        subtype="Guide",
        tags=[],
        source="[[demo.mp4]]",
        related=[],
        meta=["task_id: task-abc", "vector_id: vec-task-abc"],
        created=NOW,
        updated=NOW,
        body="# demo_task",
    )
    context = RawContext(
        root=root,
        run_id="run1",
        staging=staging,
        source=tmp_path / "demo.mp4",
        staged=video,
        raw_name="demo.mp4",
        raw_vector_id="vec-raw-demo",
        type="Video",
        subtype="Guide",
        probe=None,
        now=NOW,
        meta=main_meta,
    )
    analysis = AnalysisResult(
        meta=main_meta,
        task=task,
        sub_raws=[
            SubRawSpec(
                src=frame,
                dst=root / "raw" / "demo_image_0001.png",
                meta=sub_meta,
                vector=("vec-raw-demo-image-0001", {"layer": "raw", "vector": [0.5]}),
            )
        ],
        vectors={"vec-task-abc": {"layer": "task", "vector": [0.6]}},
    )

    commit_analysis(context, analysis)

    assert (root / "raw" / "demo.mp4").read_bytes() == b"video"
    assert (root / "raw" / "demo_image_0001.png").read_bytes() == b"png"
    assert (root / "meta" / "demo_image_0001_meta.md").exists()
    vectors = json.loads((root / ".vectors.json").read_text(encoding="utf-8"))
    assert "vec-raw-demo-image-0001" in vectors
    rows = json.loads((root / "index" / "sources.json").read_text(encoding="utf-8"))
    assert "demo_image_0001_meta.md" in [row["file"] for row in rows]
