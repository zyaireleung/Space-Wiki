import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

import wiki_pipeline.pipeline as pipeline
from wiki_pipeline.config import Settings
from wiki_pipeline.extract.sections import Section
from wiki_pipeline.extract.timeline import TimelineScene
from wiki_pipeline.extract.video import AudioSegment, Keyframe, VideoExtract
from wiki_pipeline.probe import VideoProbe
from wiki_pipeline.ids import task_id

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lz8cQwAAAABJRU5ErkJggg=="
)


class FakeEmbedding:
    def __init__(self, fail_times: int = 0, events: list[str] | None = None):
        self.texts = []
        self.videos = []
        self.calls = 0
        self.fail_times = fail_times
        self.events = events if events is not None else []

    def embed_video(self, path):
        self.events.append("raw_vector")
        self.videos.append(path)
        return [0.1, 0.2]

    def embed_text(self, text):
        self.events.append("task_vector")
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("embedding down")
        self.texts.append(text)
        return [0.3, 0.4]

    def embed_image(self, path):
        return [0.5, 0.6]

    def embed_audio(self, path):
        return [0.7, 0.8]


def fixture_extract() -> VideoExtract:
    return VideoExtract(
        summary="总结正文",
        sections=[Section("开场", 0, 5, "开场正文"), Section("实操", 5, 12, "第二步")],
        audio=[AudioSegment(0, 12, "Speech", "原声")],
        keyframes=[
            Keyframe("00:00:00", Path("a.png"), "桌面特写", "", 0.0),
            Keyframe("00:05:03", Path("b.png"), "参数面板", "曝光 +0.3", 5.1),
        ],
        transcript="开场正文第二步",
    )


def probe(path: Path) -> VideoProbe:
    return VideoProbe(
        path=path,
        duration_sec=12,
        width=1920,
        height=1080,
        fps=30,
        has_audio=True,
        sidecar_srt=None,
    )


def run(
    tmp_path,
    embedding,
    monkeypatch,
    subtype=None,
    extract=None,
    events=None,
    sidecar=False,
):
    source = tmp_path / "demo.mp4"
    source.write_bytes(b"original-video")
    if sidecar:
        (tmp_path / "demo.srt").write_text(
            "1\n00:00:00,000 --> 00:00:02,000\n开场\n", encoding="utf-8"
        )
    settings = Settings(wiki_root=tmp_path / "wiki")
    providers = SimpleNamespace(
        asr=None, vision=None, embedding=embedding, llm=None
    )

    def fake_extract(
        probe_value,
        subtype_value,
        providers_value,
        workdir,
        timeline_fn=None,
        guide_screenshots=False,
    ):
        if events is not None:
            events.append("extract")
        if callable(extract):
            result = extract(probe_value, subtype_value, providers_value, workdir)
        else:
            result = extract or fixture_extract()
        for frame in result.keyframes:
            if not frame.image.is_absolute():
                frame.image = tmp_path / frame.image
            frame.image.parent.mkdir(parents=True, exist_ok=True)
            frame.image.write_bytes(PNG)
        return result

    def fake_cover(video, probe_value, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(PNG)
        return out

    def fake_audio(video, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"wav")
        return out

    monkeypatch.setattr(pipeline, "extract_video", fake_extract)
    monkeypatch.setattr(pipeline, "extract_cover", fake_cover)
    monkeypatch.setattr(pipeline, "extract_audio", fake_audio)
    result = pipeline.run_video(
        source,
        settings,
        providers,
        subtype_override=subtype,
        probe_fn=lambda path: (events.append("probe") if events is not None else None)
        or probe(path).model_copy(
            update={"sidecar_srt": path.with_suffix(".srt") if sidecar else None}
        ),
    )
    return source, settings.wiki_root, result


def test_run_writes_full_bundle(tmp_path, monkeypatch):
    source, root, result = run(tmp_path, FakeEmbedding(), monkeypatch, subtype="Guide")

    assert (root / "raw" / "demo.mp4").read_bytes() == source.read_bytes()
    assert result.task_id == task_id("demo_task")

    text = result.task_path.read_text(encoding="utf-8")
    data = yaml.safe_load(text[4 : text.find("\n---\n", 4)])
    assert set(data) == {
        "title",
        "type",
        "subtype",
        "tags",
        "source",
        "related",
        "meta",
        "created",
        "updated",
    }
    assert data["source"] == "[[demo.mp4]]"
    assert f"task_id: {result.task_id}" in data["meta"]
    assert not any(item.startswith("task_id") for item in yaml.safe_load(
        (root / "meta" / "demo_meta.md").read_text().split("---")[1]
    )["meta"])

    body = text[text.find("\n---\n", 4) + 5 :]
    assert "![[demo_image_0001.png]]" in body
    assert "![[demo_image_0002.png]] `00:00:00`" in body
    assert "![[demo_image_0003.png]] `00:05:03`" in body
    assert "[[demo_audio.wav]] `00:00–00:12`" in body
    assert body.index("开场正文") < body.index("第二步")

    for name in ("sources_index.md", "tasks_index.md", "sources.json", "tasks.json"):
        assert (root / "index" / name).exists()

    vectors = json.loads((root / ".vectors.json").read_text(encoding="utf-8"))
    assert vectors[result.task_vector_id]["layer"] == "task"
    assert vectors[result.task_vector_id]["owner"] == "demo_task"
    assert any(item["layer"] == "raw" for item in vectors.values())
    assert (root / "raw" / "demo_image_0001.png").exists()
    assert (root / "raw" / "demo_audio.wav").exists()
    assert (root / "meta" / "demo_image_0001_meta.md").exists()
    assert (root / "meta" / "demo_audio_meta.md").exists()


def test_task_vector_uses_task_body(tmp_path, monkeypatch):
    embedding = FakeEmbedding()
    _, root, result = run(tmp_path, embedding, monkeypatch, subtype="Guide")
    text = result.task_path.read_text(encoding="utf-8")
    body = text[text.find("\n---\n", 4) + 5 :].lstrip("\n")
    assert embedding.texts[-1] == body.rstrip("\n")


def test_failure_then_retry_keeps_original_name(tmp_path, monkeypatch):
    embedding = FakeEmbedding(fail_times=1)
    with pytest.raises(RuntimeError, match="embedding down"):
        run(tmp_path, embedding, monkeypatch, subtype="Guide")

    root = tmp_path / "wiki"
    assert not list((root / "raw").glob("*.mp4")) if (root / "raw").exists() else True
    assert not list((root / "meta").glob("*.md")) if (root / "meta").exists() else True

    _, _, result = run(tmp_path, embedding, monkeypatch, subtype="Guide")
    assert (root / "raw" / "demo.mp4").exists()
    assert not (root / "raw" / "demo_2.mp4").exists()
    assert result.task_id == task_id("demo_task")


def test_second_successful_run_gets_suffix(tmp_path, monkeypatch):
    _, root, _ = run(tmp_path, FakeEmbedding(), monkeypatch, subtype="Guide")
    _, _, second = run(tmp_path, FakeEmbedding(), monkeypatch, subtype="Guide")
    assert (root / "raw" / "demo_2.mp4").exists()
    assert second.task_id == task_id("demo_2_task")


def test_order_is_meta_extract_task_vector_commit(tmp_path, monkeypatch):
    events = []
    embedding = FakeEmbedding(events=events)
    real_build_meta = pipeline.build_meta
    real_build_task = pipeline.build_video_task
    real_commit = pipeline.commit_bundle

    monkeypatch.setattr(
        pipeline, "build_meta", lambda *a, **k: (events.append("meta"), real_build_meta(*a, **k))[1]
    )
    monkeypatch.setattr(
        pipeline,
        "build_video_task",
        lambda *a, **k: (events.append("task"), real_build_task(*a, **k))[1],
    )
    monkeypatch.setattr(
        pipeline, "commit_bundle", lambda *a, **k: (events.append("commit"), real_commit(*a, **k))[1]
    )

    run(tmp_path, embedding, monkeypatch, subtype="Guide", events=events)
    assert events == [
        "probe",
        "meta",
        "extract",
        "raw_vector",
        "task",
        "task_vector",
        "commit",
    ]
    assert embedding.texts[-1].startswith("# demo_task")


def test_invalid_subtype_and_non_video_are_rejected(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="unknown subtype"):
        run(tmp_path, FakeEmbedding(), monkeypatch, subtype="Tutorial")
    assert not (tmp_path / "wiki" / "raw").exists()

    text = tmp_path / "note.txt"
    text.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="not a video"):
        pipeline.run_video(
            text,
            Settings(wiki_root=tmp_path / "wiki"),
            SimpleNamespace(embedding=FakeEmbedding()),
        )


def test_render_body_branches():
    extract = fixture_extract()
    timeline_extract = VideoExtract(
        "",
        [],
        [],
        [],
        "",
        [TimelineScene(0, 1.5, "画面以全黑开始。随后出现模糊光斑。")],
    )
    reference = pipeline.render_body("Reference", timeline_extract)
    assert "画面以全黑开始" in reference
    assert "[00:00:00:00–00:00:01:15] 1.500s" in reference
    assert "## 梗概" not in reference

    silent = VideoExtract("", [], [], [], "")
    assert "## 字幕全文" not in pipeline.render_body("Reference", silent)
    footage = pipeline.render_body("Footage", timeline_extract)
    assert "画面以全黑开始" in footage
    assert "## 镜头说明" not in footage
    other = pipeline.render_body("other", extract)
    assert "## 梗概" in other and "## 原文" in other


def test_sidecar_srt_is_copied_to_staging(tmp_path, monkeypatch):
    seen = {}

    def fake_extract(
        probe_value,
        subtype_value,
        providers_value,
        workdir,
        timeline_fn=None,
        guide_screenshots=False,
    ):
        seen["srt_exists"] = probe_value.path.with_suffix(".srt").exists()
        return fixture_extract()

    run(
        tmp_path,
        FakeEmbedding(),
        monkeypatch,
        subtype="Guide",
        extract=fake_extract,
        sidecar=True,
    )
    assert seen["srt_exists"] is True
