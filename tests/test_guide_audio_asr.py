import shutil
from pathlib import Path
from types import SimpleNamespace

from wiki_pipeline.config import Settings
from wiki_pipeline.extract.sections import Cue, parse_srt
from wiki_pipeline.pipeline import run_video
from wiki_pipeline.probe import probe_video
from wiki_pipeline.providers.omni_asr import OmniAsrError

FIXTURES = Path(__file__).parent / "fixtures"


class Embedding:
    def embed_video(self, path):
        return [0.1]

    def embed_text(self, text):
        return [0.2]

    def embed_image(self, path):
        return [0.3]

    def embed_audio(self, path):
        return [0.4]


class FakeASR:
    def __init__(self, cues):
        self.cues = cues

    def transcribe(self, path):
        return [Cue(cue.start, cue.end, cue.text) for cue in self.cues]


class FakeOmni:
    def __init__(self, texts=None, error=None):
        self.texts = texts if texts is not None else []
        self.error = error
        self.calls = []

    def transcribe_windows(self, windows):
        self.calls.append(list(windows))
        if self.error is not None:
            raise self.error
        return list(self.texts)


def make_providers(omni=None, cues=None, include_omni=True):
    values = dict(
        asr=FakeASR(cues or []),
        llm=None,
        vision=None,
        embedding=Embedding(),
    )
    if include_omni:
        values["omni_asr"] = omni
    return SimpleNamespace(**values)


def prepare(tmp_path: Path, with_srt: bool):
    source = tmp_path / "guide.mp4"
    shutil.copy2(FIXTURES / "video_guide.mp4", source)
    if with_srt:
        shutil.copy2(FIXTURES / "demo.srt", tmp_path / "guide.srt")
    return source


def test_guide_audio_with_srt_writes_omni_body(tmp_path: Path):
    source = prepare(tmp_path, with_srt=True)
    omni = FakeOmni(["第一步 打开软件第二步 调整参数", ""])
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(omni=omni),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    audio_meta = (tmp_path / "wiki" / "meta" / "guide_audio_meta.md").read_text(
        encoding="utf-8"
    )
    task = result.task_path.read_text(encoding="utf-8")
    assert "## Omni ASR" in audio_meta
    assert "- 状态: ok" in audio_meta
    assert "- 字幕来源: sidecar_srt" in audio_meta
    assert "- 交叉校验: ok" in audio_meta
    assert "#### 窗口 1 [00:00–00:30]" in audio_meta
    assert "#### 窗口 2 [00:29–00:57]" in audio_meta
    assert "第一步 打开软件第二步 调整参数" in audio_meta
    assert "（空）" in audio_meta
    assert "### 整轨转写" in audio_meta
    assert "### 字幕交叉校验" in audio_meta
    assert "| 1 | 00:00–00:30 | 1.00 | ok |" in audio_meta
    assert len(omni.calls) == 1 and len(omni.calls[0]) == 2
    assert "## 音频转写" not in task
    assert "## 字幕全文" in task
    assert "[[guide_audio.wav]]" in task


def test_guide_audio_conflict_keeps_srt_and_task(tmp_path: Path):
    source = prepare(tmp_path, with_srt=True)
    omni = FakeOmni(["完全无关的乱码内容", ""])
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(omni=omni),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    root = tmp_path / "wiki"
    audio_meta = (root / "meta" / "guide_audio_meta.md").read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")
    assert "- 状态: ok" in audio_meta
    assert "- 交叉校验: asr_conflict" in audio_meta
    assert "asr_conflict" in audio_meta
    assert "### 整轨转写" in audio_meta
    assert source.with_suffix(".srt").read_bytes() == (
        FIXTURES / "demo.srt"
    ).read_bytes()
    assert "## 01 第一步 打开软件 [00:00–00:06] 6s" in task or "## 01" in task
    assert "第一步 打开软件" in task
    assert "第二步 调整参数" in task
    assert "## 字幕全文" in task
    assert "## 音频转写" not in task


def test_guide_audio_without_srt_uses_asr_cues_and_omni(tmp_path: Path):
    source = prepare(tmp_path, with_srt=False)
    cues = parse_srt(FIXTURES / "demo.srt")
    omni = FakeOmni(["第一步 打开软件第二步 调整参数", ""])
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(omni=omni, cues=cues),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    root = tmp_path / "wiki"
    audio_meta = (root / "meta" / "guide_audio_meta.md").read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")
    assert "- 状态: ok" in audio_meta
    assert "- 字幕来源: asr" in audio_meta
    assert "- 交叉校验: ok" in audio_meta
    assert "## 字幕全文" in task
    assert "第一步 打开软件" in task
    assert "## 音频转写" not in task


def test_guide_audio_failure_does_not_block_guide(tmp_path: Path):
    source = prepare(tmp_path, with_srt=True)
    omni = FakeOmni(
        error=OmniAsrError("OmniAsrError: remote exit 1\npassword=hunter2\nboom")
    )
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(omni=omni),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    root = tmp_path / "wiki"
    audio_meta = (root / "meta" / "guide_audio_meta.md").read_text(encoding="utf-8")
    task = result.task_path.read_text(encoding="utf-8")
    assert "- 状态: asr_failed" in audio_meta
    assert "password" not in audio_meta
    assert "### 整轨转写" not in audio_meta
    assert (root / "raw" / "guide_audio.wav").exists()
    assert "## 字幕全文" in task
    assert "## 音频转写" not in task


def test_guide_audio_skipped_when_provider_missing(tmp_path: Path):
    source = prepare(tmp_path, with_srt=True)
    result = run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(include_omni=False),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    audio_meta = (tmp_path / "wiki" / "meta" / "guide_audio_meta.md").read_text(
        encoding="utf-8"
    )
    assert "- 状态: asr_skipped" in audio_meta
    assert "未配置 Omni ASR provider" in audio_meta
    assert "### 整轨转写" not in audio_meta
    assert "## 字幕全文" in result.task_path.read_text(encoding="utf-8")


def test_guide_audio_srt_bytes_unchanged_before_and_after(tmp_path: Path):
    source = prepare(tmp_path, with_srt=True)
    srt_before = source.with_suffix(".srt").read_bytes()
    run_video(
        source,
        Settings(wiki_root=tmp_path / "wiki"),
        make_providers(
            omni=FakeOmni(["第一步 打开软件第二步 调整参数", ""])
        ),
        subtype_override="Guide",
        probe_fn=probe_video,
    )
    assert source.with_suffix(".srt").read_bytes() == srt_before
