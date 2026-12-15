import shutil
from pathlib import Path
from types import SimpleNamespace

from wiki_pipeline.config import Settings
from wiki_pipeline.pipeline import run_video
from wiki_pipeline.probe import probe_video

FIXTURES = Path(__file__).parent / "fixtures"


class GuideLLM:
    def complete(self, prompt: str) -> str:
        if "内容分段器" in prompt:
            return (
                '{"sections":['
                '{"title":"开场介绍","start":1,"end":1,"text":"第一步 打开软件。"},'
                '{"title":"参数调整","start":2,"end":2,"text":"第二步 调整参数。"}'
                "]}"
            )
        if "证据点识别器" in prompt:
            return (
                '{"evidence":['
                '{"cue":1,"query":"打开的是哪个软件","note":"第一步 打开软件"},'
                '{"cue":2,"query":"调整了哪些参数","note":"第二步 调整参数"}'
                "]}"
            )
        return ""


class GuideVision:
    def caption(self, image: Path, prompt: str) -> str:
        if "是否能确认" in prompt:
            return "是"
        if "识别封面" in prompt:
            return "封面标题：Guide 教程"
        return "画面显示软件界面"

    def ocr(self, image: Path) -> str:
        if "frames" in str(image):
            return "曝光 +0.3"
        return ""


class Embedding:
    def embed_video(self, path):
        return [0.1]

    def embed_text(self, text):
        return [0.2]

    def embed_image(self, path):
        return [0.3]

    def embed_audio(self, path):
        return [0.4]


def test_guide_p2_screenshot_chain_end_to_end(tmp_path):
    source = tmp_path / "guide.mp4"
    shutil.copy2(FIXTURES / "video_guide.mp4", source)
    shutil.copy2(FIXTURES / "demo.srt", tmp_path / "guide.srt")

    def slow_probe(path):
        return probe_video(path).model_copy(update={"fps": 5.0})

    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki", guide_screenshots=True),
        SimpleNamespace(
            asr=None,
            llm=GuideLLM(),
            vision=GuideVision(),
            embedding=Embedding(),
        ),
        subtype_override="Guide",
        probe_fn=slow_probe,
    )

    root = tmp_path / "wiki"
    meta = result.meta_path.read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")

    assert "## 01 开场介绍 [00:00–00:03] 3s" in meta
    assert "## 02 参数调整 [00:03–00:06] 3s" in meta
    assert "guide_image_" not in meta
    assert "guide_audio" not in meta

    assert "## 字幕全文" in task
    assert "[[guide_audio.wav]]" in task
    assert "![[guide_image_0002.png]]" in task
    assert "![[guide_image_0003.png]]" in task
    assert task.index("![[guide_image_0002.png]]") < task.index("## 02 参数调整")
    assert task.index("![[guide_image_0003.png]]") > task.index("## 02 参数调整")
    assert "## 附录" not in task

    assert (root / "raw" / "guide_image_0001.png").exists()
    assert (root / "raw" / "guide_image_0002.png").exists()
    assert (root / "raw" / "guide_image_0003.png").exists()
    assert (root / "raw" / "guide_audio.wav").exists()

    cover_meta = (root / "meta" / "guide_image_0001_meta.md").read_text(
        encoding="utf-8"
    )
    screenshot_meta = (root / "meta" / "guide_image_0002_meta.md").read_text(
        encoding="utf-8"
    )
    audio_meta = (root / "meta" / "guide_audio_meta.md").read_text(encoding="utf-8")

    assert "subtype: Cover" in cover_meta
    assert "## 封面文字与布局" in cover_meta
    assert "subtype: Screenshot" in screenshot_meta
    assert "## 图像描述" in screenshot_meta
    assert "## OCR" in screenshot_meta
    assert "曝光 +0.3" in screenshot_meta
    assert "subtype: Speech" in audio_meta


def test_guide_default_skips_screenshots(tmp_path):
    source = tmp_path / "guide.mp4"
    shutil.copy2(FIXTURES / "video_guide.mp4", source)
    shutil.copy2(FIXTURES / "demo.srt", tmp_path / "guide.srt")

    def slow_probe(path):
        return probe_video(path).model_copy(update={"fps": 5.0})

    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        SimpleNamespace(
            asr=None,
            llm=GuideLLM(),
            vision=GuideVision(),
            embedding=Embedding(),
        ),
        subtype_override="Guide",
        probe_fn=slow_probe,
    )

    root = tmp_path / "wiki"
    task = result.task_path.read_text(encoding="utf-8")

    assert "## 01 开场介绍 [00:00–00:03] 3s" in task
    assert "## 02 参数调整 [00:03–00:06] 3s" in task
    assert "[[guide_audio.wav]]" in task
    assert "## 字幕全文" in task
    assert "![[guide_image_0001.png]]" in task
    assert "guide_image_0002" not in task
    assert "## 附录" not in task
    assert not (root / "raw" / "guide_image_0002.png").exists()
    assert (root / "raw" / "guide_audio.wav").exists()
