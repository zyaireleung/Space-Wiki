import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from wiki_pipeline.config import Settings
from wiki_pipeline.extract.timeline import TimelineScene
from wiki_pipeline.pipeline import run_video
from wiki_pipeline.probe import probe_video

FIXTURES = Path(__file__).parent / "fixtures"


class Vision:
    def caption(self, image: Path, prompt: str) -> str:
        if "是否包含" in prompt:
            return "是"
        return "画面显示软件界面"

    def ocr(self, image: Path) -> str:
        return "参数 +0.3"


class NoConfirmVision(Vision):
    def caption(self, image: Path, prompt: str) -> str:
        if "是否包含" in prompt:
            return "否"
        return "画面显示软件界面"


class Embedding:
    def embed_video(self, path):
        return [0.1]

    def embed_text(self, text):
        return [0.2]

    def embed_image(self, path):
        return [0.3]

    def embed_audio(self, path):
        return [0.4]


@pytest.mark.parametrize("subtype", ["Reference", "Footage"])
def test_reference_and_footage_keyframe_chain(tmp_path, subtype):
    source = tmp_path / f"{subtype.lower()}.mp4"
    shutil.copy2(FIXTURES / "video_reference.mp4", source)

    def slow_probe(path):
        return probe_video(path).model_copy(update={"fps": 5.0})

    def timeline(path):
        return [
            TimelineScene(0, 3.0, "画面显示软件界面。随后鼠标移动到按钮。"),
            TimelineScene(3.0, 6.0, "镜头切换到参数面板。"),
        ]

    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        SimpleNamespace(
            asr=None,
            llm=None,
            vision=Vision(),
            embedding=Embedding(),
        ),
        subtype_override=subtype,
        probe_fn=slow_probe,
        timeline_fn=timeline,
    )

    root = tmp_path / "wiki"
    meta = result.meta_path.read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")
    stem = subtype.lower()

    assert "## 画面显示软件界面 [00:00:00:00–00:00:03:00] 3.000s" in meta
    assert "## 镜头切换到参数面板 [00:00:03:00–00:00:06:00] 3.000s" in meta
    assert f"{stem}_image_" not in meta
    assert f"[[{stem}_audio.wav]]" not in task
    assert f"![[{stem}_image_0002.png]]" in task
    assert f"![[{stem}_image_0003.png]]" in task
    assert task.index(f"![[{stem}_image_0002.png]]") < task.index("## 镜头切换到参数面板")
    assert task.index(f"![[{stem}_image_0003.png]]") > task.index("## 镜头切换到参数面板")
    assert "## 附录" not in task

    keyframe_meta = (root / "meta" / f"{stem}_image_0002_meta.md").read_text(
        encoding="utf-8"
    )
    assert "subtype: KeyFrame" in keyframe_meta
    assert "## 图像描述" in keyframe_meta
    assert "## OCR" in keyframe_meta


def test_scene_without_confirmed_frame_produces_no_keyframe(tmp_path):
    source = tmp_path / "reference.mp4"
    shutil.copy2(FIXTURES / "video_reference.mp4", source)

    def slow_probe(path):
        return probe_video(path).model_copy(update={"fps": 5.0})

    def timeline(path):
        return [TimelineScene(0, 3.0, "画面显示软件界面。")]

    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        SimpleNamespace(
            asr=None,
            llm=None,
            vision=NoConfirmVision(),
            embedding=Embedding(),
        ),
        subtype_override="Reference",
        probe_fn=slow_probe,
        timeline_fn=timeline,
    )

    root = tmp_path / "wiki"
    task = result.task_path.read_text(encoding="utf-8")
    assert not (root / "raw" / "reference_image_0002.png").exists()
    assert "reference_image_0002" not in task
    assert "## 附录" not in task
