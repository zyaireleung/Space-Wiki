from pathlib import Path

from wiki_pipeline.extract.sections import Section
from wiki_pipeline.extract.video import _cues, _meaningful, keyframe_times
from wiki_pipeline.probe import VideoProbe


def probe(duration=30.0, fps=30.0, has_audio=True, srt=None):
    return VideoProbe(
        path=Path("demo.mp4"),
        duration_sec=duration,
        width=1920,
        height=1080,
        fps=fps,
        has_audio=has_audio,
        sidecar_srt=srt,
    )


class FakeASR:
    def __init__(self):
        self.calls = 0

    def transcribe(self, path):
        self.calls += 1
        return []


def test_six_second_footage_has_unique_frames_before_end():
    times = keyframe_times("Footage", probe(duration=6), [])
    assert times == [0, 2, 4]
    assert all(value < 6 for value in times)


def test_thirty_second_footage_has_six_frames():
    assert len(keyframe_times("Footage", probe(duration=30), [])) == 6


def test_guide_dedupes_section_starts_and_keeps_order():
    sections = [Section("a", 5, 6, ""), Section("b", 0, 1, ""), Section("c", 5, 7, "")]
    assert keyframe_times("Guide", probe(), sections) == [0, 5]


def test_zero_duration_has_no_frames():
    assert keyframe_times("Footage", probe(duration=0), []) == []


def test_sidecar_srt_skips_asr(tmp_path: Path):
    srt = tmp_path / "demo.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8"
    )
    asr = FakeASR()
    cues = _cues(probe(srt=srt), "Guide", asr)
    assert len(cues) == 1
    assert asr.calls == 0


def test_guide_without_srt_calls_asr_once():
    asr = FakeASR()
    _cues(probe(has_audio=True), "Guide", asr)
    assert asr.calls == 1


def test_footage_never_calls_asr():
    asr = FakeASR()
    assert _cues(probe(has_audio=True), "Footage", asr) == []
    assert asr.calls == 0


def test_reference_may_use_asr():
    asr = FakeASR()
    _cues(probe(has_audio=True), "Reference", asr)
    assert asr.calls == 1


def test_punctuation_only_ocr_is_empty():
    assert _meaningful("'") == ""
    assert _meaningful('  "  ') == ""
    assert _meaningful("") == ""
    assert _meaningful("曝光 +0.3") == "曝光 +0.3"
