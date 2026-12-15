import base64
from pathlib import Path
from types import SimpleNamespace

from wiki_pipeline.config import Settings
from wiki_pipeline.extract.evidence import detect_evidence
from wiki_pipeline.extract.guide import segment_cues
from wiki_pipeline.extract.sections import Cue
from wiki_pipeline.extract.timeline import TimelineScene, parse_timeline
from wiki_pipeline.pipeline import render_meta_body, render_task_body, run_video

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lz8cQwAAAABJRU5ErkJggg=="
)


class FakeLLM:
    def __init__(self, response: str):
        self.response = response

    def complete(self, prompt: str) -> str:
        return self.response


class FakeEmbedding:
    def embed_video(self, path):
        return [0.1]

    def embed_text(self, text):
        return [0.2]


def test_guide_segments_follow_cue_indices():
    cues = [Cue(0, 1, "开场"), Cue(1, 2, "介绍"), Cue(6, 8, "案例")]
    llm = FakeLLM(
        '{"sections":['
        '{"title":"开场介绍","start":1,"end":2,"text":"开场并介绍。"},'
        '{"title":"案例","start":3,"end":3,"text":"讲一个案例。"}'
        "]}"
    )
    sections = segment_cues(cues, llm)
    assert [(item.heading, item.start, item.end) for item in sections] == [
        ("开场介绍", 0, 2),
        ("案例", 6, 8),
    ]
    assert sections[1].text == "讲一个案例。"


def test_guide_bad_segmentation_falls_back_to_cues():
    cues = [Cue(0, 1, "开场"), Cue(1, 2, "介绍")]
    sections = segment_cues(
        cues, FakeLLM('{"sections":[{"title":"x","start":2,"end":2,"text":"x"}]}')
    )
    assert len(sections) == 1
    assert sections[0].heading == "开场"


def test_parse_timeline_skips_transitions():
    scenes = parse_timeline(
        {
            "timeline": [
                {"kind": "transition", "type": "virtual", "start_s": 0, "end_s": 0},
                {
                    "kind": "scene",
                    "start_s": 0,
                    "end_s": 1.5,
                    "text": "画面以全黑开始。随后出现光斑。",
                },
                {"kind": "transition", "type": "cut", "start_s": 1.5, "end_s": 1.6},
                {"kind": "scene", "start_s": 1.6, "end_s": 3.0, "text": "镜头推进。"},
            ]
        }
    )
    assert [scene.description for scene in scenes] == [
        "画面以全黑开始。随后出现光斑。",
        "镜头推进。",
    ]
    assert scenes[0].duration == 1.5


def test_detect_evidence_uses_cue_index_and_drops_invalid():
    cues = [Cue(0, 1, "点击这里"), Cue(1, 2, "然后生成")]
    llm = FakeLLM(
        '{"evidence":['
        '{"cue":1,"query":"这里指的是哪个按钮","note":"点击这里"},'
        '{"cue":9,"query":"越界","note":"无效"}'
        "]}"
    )
    evidence = detect_evidence(cues, llm)
    assert len(evidence) == 1
    assert evidence[0].cue_index == 1
    assert evidence[0].query == "这里指的是哪个按钮"


def test_reference_meta_uses_timeline_scene_and_timecode():
    extract = SimpleNamespace(
        sections=[],
        summary="",
        timeline=[TimelineScene(0, 1.5, "画面以全黑开始。随后出现光斑。")],
    )
    body = render_meta_body("Reference", extract, fps=30)
    assert body.startswith("## 画面以全黑开始 [00:00:00:00–00:00:01:15] 1.500s")
    assert "画面以全黑开始。随后出现光斑。" in body
    assert "[[" not in body


def test_reference_run_writes_timeline_without_subtitles(tmp_path, monkeypatch):
    source = tmp_path / "reference.mp4"
    source.write_bytes(b"video")
    seen = {}

    def probe(path):
        seen["path"] = path
        return SimpleNamespace(
            path=path,
            duration_sec=1.5,
            width=1920,
            height=1080,
            fps=30,
            has_audio=True,
            sidecar_srt=None,
            attached_pic=False,
        )

    def fake_cover(video, probe_value, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(PNG)
        return out

    def fake_audio(video, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"wav")
        return out

    monkeypatch.setattr("wiki_pipeline.pipeline.extract_cover", fake_cover)
    monkeypatch.setattr("wiki_pipeline.pipeline.extract_audio", fake_audio)
    providers = SimpleNamespace(
        asr=None, vision=None, llm=None, embedding=FakeEmbedding()
    )
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        providers,
        subtype_override="Reference",
        probe_fn=probe,
        timeline_fn=lambda path: [
            TimelineScene(0, 1.5, "画面以全黑开始。随后出现光斑。")
        ],
    )

    meta = result.meta_path.read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")
    assert "## 画面以全黑开始 [00:00:00:00–00:00:01:15] 1.500s" in meta
    assert "## 字幕全文" not in meta
    assert "## 画面以全黑开始 [00:00:00:00–00:00:01:15] 1.500s" in task
    assert (tmp_path / "wiki" / "raw" / "reference.mp4").exists()
    assert not (tmp_path / "wiki" / "raw" / "reference_audio.wav").exists()
