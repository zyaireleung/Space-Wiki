from pathlib import Path

from wiki_pipeline.extract.sections import (
    Cue,
    block_timestamp,
    merge_sections,
    parse_srt,
)
from wiki_pipeline.extract.video import keyframe_times
from wiki_pipeline.probe import VideoProbe


def test_merge_sections_splits_on_large_gap():
    cues = [
        Cue(start=0, end=2, text="开场"),
        Cue(start=2, end=4, text="继续"),
        Cue(start=30, end=32, text="案例一"),
    ]
    sections = merge_sections(cues, gap_sec=5)
    assert len(sections) == 2
    assert sections[0].text == "开场继续"
    assert sections[1].start == 30


def test_block_timestamp_uses_minutes_seconds_frames():
    assert block_timestamp(5.1, fps=30) == "00:05:03"
    assert block_timestamp(65.0, fps=30) == "01:05:00"
    assert block_timestamp(59.999, fps=30) == "01:00:00"
    assert block_timestamp(0.999, fps=29.97) == "00:01:00"
    assert block_timestamp(5.0, fps=0) == "00:05:00"


def test_parse_srt_reads_cues(tmp_path: Path):
    path = tmp_path / "demo.srt"
    path.write_text(
        "1\n00:00:00,000 --> 00:00:02,500\n开场\n\n"
        "2\n00:00:02,500 --> 00:00:05,000\n第二句\n",
        encoding="utf-8",
    )
    cues = parse_srt(path)
    assert [(cue.start, cue.end, cue.text) for cue in cues] == [
        (0.0, 2.5, "开场"),
        (2.5, 5.0, "第二句"),
    ]


def test_footage_keyframes_ignore_subtitle_sections():
    probe = VideoProbe(
        path=Path("demo.mp4"),
        duration_sec=30,
        width=1920,
        height=1080,
        fps=30,
        has_audio=True,
    )
    assert len(keyframe_times("Footage", probe, [])) == 6
