from pathlib import Path

from wiki_pipeline.probe import probe_from_ffprobe


def test_probe_parses_video_and_audio_streams():
    data = {
        "format": {"duration": "27.5"},
        "streams": [
            {"codec_type": "video", "width": 1920, "height": 1080, "avg_frame_rate": "30/1"},
            {"codec_type": "audio", "codec_name": "aac"},
        ],
    }
    result = probe_from_ffprobe(Path("demo.mp4"), data, sidecar_srt=None)
    assert result.width == 1920
    assert result.height == 1080
    assert result.fps == 30.0
    assert result.has_audio is True


def test_probe_handles_zero_fps_and_missing_format_duration():
    data = {
        "format": {},
        "streams": [
            {
                "codec_type": "video",
                "width": 1280,
                "height": 720,
                "avg_frame_rate": "0/0",
                "duration": "12.5",
            }
        ],
    }
    result = probe_from_ffprobe(Path("demo.mp4"), data, sidecar_srt=None)
    assert result.fps == 0.0
    assert result.duration_sec == 12.5
    assert result.has_audio is False


def test_probe_keeps_sidecar_srt():
    data = {
        "format": {"duration": "5"},
        "streams": [
            {"codec_type": "video", "width": 1, "height": 1, "avg_frame_rate": "30/1"}
        ],
    }
    sidecar = Path("demo.srt")
    assert probe_from_ffprobe(Path("demo.mp4"), data, sidecar).sidecar_srt == sidecar
