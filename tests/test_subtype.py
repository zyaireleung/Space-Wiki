from pathlib import Path

from wiki_pipeline.probe import VideoProbe
from wiki_pipeline.subtype import infer_video_subtype


def probe(has_audio=True):
    return VideoProbe(
        path=Path("demo.mp4"),
        duration_sec=30,
        width=1920,
        height=1080,
        fps=30,
        has_audio=has_audio,
        sidecar_srt=None,
    )


def test_guide_title_wins():
    assert infer_video_subtype("Codex 零基础终极教程", probe()) == "Guide"


def test_reference_title_beats_missing_audio():
    assert infer_video_subtype("烟花展示 4K", probe(False)) == "Reference"


def test_footage_title_wins():
    assert infer_video_subtype("城市空镜素材 4K", probe(False)) == "Footage"


def test_unknown_title_falls_back_to_other():
    assert infer_video_subtype("今天随便拍拍", probe()) == "other"
