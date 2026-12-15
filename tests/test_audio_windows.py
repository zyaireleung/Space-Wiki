import math
import struct
import wave
from pathlib import Path

import pytest

from wiki_pipeline.extract.audio import (
    AudioAsrReport,
    AudioWindow,
    WindowCheck,
    analyze_guide_audio,
    cross_check,
    find_silence_point,
    lcs_dedup,
    normalize_text,
    plan_windows,
    render_asr_body,
    similarity,
    slice_windows,
    stitch_transcripts,
)
from wiki_pipeline.extract.sections import Cue
from wiki_pipeline.providers.omni_asr import OmniAsrError


def write_wav(path: Path, samples: list[float], rate: int = 16000) -> Path:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        data = b"".join(
            struct.pack("<h", max(-32767, min(32767, int(value * 32767))))
            for value in samples
        )
        handle.writeframes(data)
    return path


def tone(seconds: float, rate: int = 16000, amplitude: float = 0.4) -> list[float]:
    count = int(seconds * rate)
    return [amplitude * math.sin(2 * math.pi * 440 * i / rate) for i in range(count)]


def silence(seconds: float, rate: int = 16000) -> list[float]:
    return [0.0] * int(seconds * rate)


def spans(windows):
    return [(window.start, window.end) for window in windows]


def test_plan_windows_contract_examples():
    assert spans(plan_windows(12)) == [(0.0, 12.0)]
    assert spans(plan_windows(30)) == [(0.0, 30.0)]
    assert spans(plan_windows(31)) == [(0.0, 30.0), (1.0, 31.0)]
    assert spans(plan_windows(57.8)) == [(0.0, 30.0), (29.0, 57.8)]
    assert spans(plan_windows(59)) == [(0.0, 30.0), (29.0, 59.0)]
    assert spans(plan_windows(60)) == [(0.0, 30.0), (29.0, 59.0), (30.0, 60.0)]
    assert spans(plan_windows(90)) == [
        (0.0, 30.0),
        (29.0, 59.0),
        (58.0, 88.0),
        (60.0, 90.0),
    ]
    assert [window.index for window in plan_windows(90)] == [0, 1, 2, 3]


def test_plan_windows_zero_negative_and_custom_params():
    assert plan_windows(0) == []
    assert plan_windows(-5) == []
    custom = plan_windows(25, window_sec=10, step_sec=9, min_tail_sec=4)
    assert spans(custom) == [(0.0, 10.0), (9.0, 19.0), (18.0, 25.0)]


def test_slice_windows_creates_16k_mono_files(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(3) + silence(1))
    windows = [AudioWindow(0, 0.0, 2.0), AudioWindow(1, 1.5, 4.0)]
    chunks = slice_windows(audio, windows, tmp_path / "windows")
    assert [chunk.name for chunk in chunks] == ["window_000.wav", "window_001.wav"]
    for chunk in chunks:
        with wave.open(str(chunk), "rb") as handle:
            assert handle.getframerate() == 16000
            assert handle.getnchannels() == 1
            assert handle.getsampwidth() == 2
            assert handle.getnframes() > 0


def test_normalize_and_similarity_boundaries():
    assert normalize_text("ＡＢＣ， 你好！") == "abc你好"
    assert similarity("", "") == 1.0
    assert similarity("你好", "") == 0.0
    assert similarity("", "你好") == 0.0
    assert similarity("abcde", "abcxy") == pytest.approx(0.6)
    assert similarity("abcde", "abxyz") == pytest.approx(0.4)


def test_lcs_dedup_only_removes_boundary_overlap():
    prev = "欢迎来到课程甲后续内容"
    nxt = "新章节欢迎来到课程乙继续"
    assert lcs_dedup(prev, nxt) == (nxt, "", 0)

    removed_text, removed, length = lcs_dedup("前文后续内容", "后续内容新内容")
    assert removed_text == "新内容"
    assert removed == "后续内容"
    assert length == 4

    # less than 4 chars is untouched
    assert lcs_dedup("abc", "abcdef") == ("abcdef", "", 0)

    # punctuation / width differences are not normalized
    assert lcs_dedup("你好世界。", "你好世界") == ("你好世界", "", 0)
    assert lcs_dedup("ＡＢＣＤ", "ABCD后续") == ("ABCD后续", "", 0)


def test_lcs_dedup_large_tail_seal_overlap():
    shared = "重叠" * 14  # 28 chars
    prev = "前段" + shared
    nxt = shared + "后段"
    new_next, removed, length = lcs_dedup(prev, nxt)
    assert length == len(shared)
    assert removed == shared
    assert new_next == "后段"


def test_find_silence_point_and_fallback(tmp_path: Path):
    samples = tone(8.0) + silence(2.0) + tone(10.0)
    audio = write_wav(tmp_path / "audio.wav", samples)
    point = find_silence_point(audio, 9.0)
    assert point is not None
    assert 8.0 <= point <= 10.0

    full_tone = write_wav(tmp_path / "tone.wav", tone(20.0))
    assert find_silence_point(full_tone, 9.5) is None

    windows = plan_windows(20.0, window_sec=12, step_sec=10, min_tail_sec=5)
    windows = [AudioWindow(0, 0.0, 10.0), AudioWindow(1, 9.0, 20.0)]

    found = stitch_transcripts(["第一段内容", "第二段内容"], windows, audio)
    assert found.joins[0].method == "silence_split"
    assert found.joins[0].silence_sec is not None
    assert found.uncertain is False
    assert found.transcript == "第一段内容\n第二段内容"

    uncertain = stitch_transcripts(["第一段内容", "第二段内容"], windows, full_tone)
    assert uncertain.joins[0].method == "stitch_uncertain"
    assert uncertain.uncertain is True
    assert "第一段内容" in uncertain.transcript
    assert "第二段内容" in uncertain.transcript
    assert uncertain.transcript == "第一段内容\n第二段内容"


def test_stitch_lcs_direct_concat_and_empty_window(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(20.0))
    windows = [AudioWindow(0, 0.0, 10.0), AudioWindow(1, 9.0, 20.0)]
    result = stitch_transcripts(["欢迎来到课程后续内容", "后续内容开始"], windows, audio)
    assert result.joins[0].method == "lcs_dedup"
    assert result.joins[0].removed_chars == 4
    assert result.segments == ["欢迎来到课程后续内容", "开始"]
    assert result.transcript == "欢迎来到课程后续内容开始"

    three = [
        AudioWindow(0, 0.0, 10.0),
        AudioWindow(1, 10.0, 20.0),
        AudioWindow(2, 20.0, 30.0),
    ]
    empty_join = stitch_transcripts(["你好", "", "世界"], three, audio)
    assert len(empty_join.joins) == 2
    assert empty_join.segments[1] == ""
    assert "你好" in empty_join.transcript
    assert "世界" in empty_join.transcript
    assert "\n\n" not in empty_join.transcript


def test_cross_check_window_boundaries_and_conflict():
    cues = [
        Cue(0.0, 5.0, "你好世界"),
        Cue(5.0, 10.0, "第二段内容"),
    ]
    windows = [AudioWindow(0, 0.0, 5.0), AudioWindow(1, 5.0, 10.0)]
    checks = cross_check(["你好世界", "完全无关"], cues, windows)
    assert checks[0].cue_text == "你好世界"
    assert checks[0].status == "ok"
    assert checks[1].cue_text == "第二段内容"
    assert checks[1].status == "asr_conflict"
    assert checks[1].similarity is not None and checks[1].similarity < 0.6

    assert cross_check(["你好"], [], windows) == []


class FakeOmni:
    def __init__(self, texts=None, error=None):
        self.texts = texts
        self.error = error
        self.calls = []

    def transcribe_windows(self, windows):
        self.calls.append(list(windows))
        if self.error is not None:
            raise self.error
        return self.texts


def test_analyze_guide_audio_ok_and_conflict(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(12.0))
    cues = [Cue(0.0, 12.0, "这是一段测试音频")]
    omni = FakeOmni(["这是一段测试音频"])
    report = analyze_guide_audio(
        audio, 12.0, cues, "sidecar_srt", omni, tmp_path / "windows"
    )
    assert report.status == "ok"
    assert report.windows[0].end == 12.0
    assert report.cross_check_status == "ok"
    assert report.conflict is False
    assert (tmp_path / "windows" / "window_000.wav").exists()

    conflict = analyze_guide_audio(
        audio, 12.0, cues, "sidecar_srt", FakeOmni(["完全无关"]), tmp_path / "w2"
    )
    assert conflict.status == "ok"
    assert conflict.cross_check_status == "asr_conflict"
    assert conflict.conflict is True
    body = render_asr_body(conflict)
    assert "- 交叉校验: asr_conflict" in body
    assert "| 1 | 00:00–00:12 |" in body
    assert "asr_conflict" in body


def test_analyze_guide_audio_skipped_and_failed(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(3.0))
    skipped = analyze_guide_audio(
        audio, 3.0, [], "none", None, tmp_path / "never"
    )
    assert skipped.status == "asr_skipped"
    assert not (tmp_path / "never").exists()
    skipped_body = render_asr_body(skipped)
    assert "状态: asr_skipped" in skipped_body
    assert "未配置 Omni ASR provider" in skipped_body
    assert "### 整轨转写" not in skipped_body

    error = OmniAsrError(
        "OmniAsrError: remote exit 1\napi_key=abc123\nnormal line",
        raw_output="x" * 5000,
    )
    failed = analyze_guide_audio(
        audio, 3.0, [], "none", FakeOmni(error=error), tmp_path / "w3"
    )
    assert failed.status == "asr_failed"
    assert failed.raw_output is not None and len(failed.raw_output) == 4000
    assert "api_key" not in (failed.error or "")
    body = render_asr_body(failed)
    assert "状态: asr_failed" in body
    assert "### 原始返回" in body
    assert "### 整轨转写" not in body

    mismatch = analyze_guide_audio(
        audio, 3.0, [], "none", FakeOmni(["a", "b"]), tmp_path / "w4"
    )
    assert mismatch.status == "asr_failed"
    assert "expected 1" in (mismatch.error or "")

    empty = analyze_guide_audio(
        audio, 3.0, [], "none", FakeOmni(["   "]), tmp_path / "w5"
    )
    assert empty.status == "asr_failed"
    assert "### 整轨转写" not in render_asr_body(empty)


def test_render_asr_body_window_text_empty_and_joins(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(10.0))
    windows = [AudioWindow(0, 0.0, 10.0), AudioWindow(1, 9.0, 20.0)]
    result = stitch_transcripts(["你好世界", "你好世界再见"], windows, audio)
    report = AudioAsrReport(
        status="ok",
        subtitle_source="asr",
        windows=windows,
        window_texts=["你好世界", ""],
        stitch=result,
        checks=[],
        cross_check_status="no_cues",
    )
    body = render_asr_body(report)
    assert "#### 窗口 1 [00:00–00:10]" in body
    assert "#### 窗口 2 [00:09–00:20]" in body
    assert "（空）" in body
    assert "边界 00:09: lcs_dedup（去重 4 字）" in body
    assert "### 字幕交叉校验" not in body
    assert "- 交叉校验: no_cues" in body
    assert "- 拼接: ok" in body


def test_analyze_guide_audio_failure_raw_output_sanitized_for_meta(tmp_path: Path):
    audio = write_wav(tmp_path / "audio.wav", tone(3.0))
    raw = '{"index":0,"text":\n token=FAKE_TEST_SECRET\nnormal diagnostic line'
    error = OmniAsrError("parse failed", raw_output=raw)
    # Exception object keeps the original raw output for diagnostics.
    assert error.raw_output == raw

    report = analyze_guide_audio(
        audio, 3.0, [], "none", FakeOmni(error=error), tmp_path / "w"
    )
    assert report.status == "asr_failed"
    assert report.raw_output is not None
    assert "FAKE_TEST_SECRET" not in report.raw_output
    assert "token=" not in report.raw_output
    assert "normal diagnostic line" in report.raw_output
    assert "parse failed" in (report.error or "")
    assert "FAKE_TEST_SECRET" not in (report.error or "")
    assert "token=" not in (report.error or "").lower()

    body = render_asr_body(report)
    assert "状态: asr_failed" in body
    assert "### 整轨转写" not in body
    assert "FAKE_TEST_SECRET" not in body
    assert "token=" not in body.lower()
    assert "normal diagnostic line" in body
    # Provider exception raw_output itself remains unfiltered.
    assert error.raw_output == raw


def test_render_asr_body_filters_sensitive_raw_output_defensively():
    sensitive = 'line one\nAuthorization: Bearer LEAKED\napi_key=LEAKED\nline two'
    report = AudioAsrReport(
        status="asr_failed",
        subtitle_source="none",
        error="Authorization: Bearer ERROR_LEAK\nboom",
        raw_output=sensitive,
    )
    body = render_asr_body(report)
    assert "Authorization" not in body
    assert "LEAKED" not in body
    assert "ERROR_LEAK" not in body
    assert "line one" in body and "line two" in body
    assert "### 原始返回" in body

    empty_after_filter = AudioAsrReport(
        status="asr_failed",
        subtitle_source="none",
        error="boom",
        raw_output="token=SECRET_ONLY\npassword=SECRET_ONLY",
    )
    filtered_body = render_asr_body(empty_after_filter)
    assert "SECRET_ONLY" not in filtered_body
    assert "### 原始返回" not in filtered_body
