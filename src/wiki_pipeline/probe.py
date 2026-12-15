import json
import subprocess
from pathlib import Path

from pydantic import BaseModel


class VideoProbe(BaseModel):
    path: Path
    duration_sec: float
    width: int
    height: int
    fps: float
    has_audio: bool
    sidecar_srt: Path | None = None
    attached_pic: bool = False
    attached_pic_index: int | None = None


def _fps(value: str) -> float:
    try:
        numerator, denominator = value.split("/")
        if float(denominator) == 0:
            return 0.0
        return round(float(numerator) / float(denominator), 3)
    except (AttributeError, ValueError):
        return 0.0


def probe_from_ffprobe(path: Path, data: dict, sidecar_srt: Path | None) -> VideoProbe:
    videos = [stream for stream in data["streams"] if stream["codec_type"] == "video"]
    attached_index = next(
        (
            index
            for index, stream in enumerate(videos)
            if stream.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    video = next(
        (
            stream
            for stream in videos
            if not stream.get("disposition", {}).get("attached_pic")
        ),
        videos[0],
    )
    duration = data.get("format", {}).get("duration") or video.get("duration") or 0
    return VideoProbe(
        path=path,
        duration_sec=float(duration),
        width=int(video["width"]),
        height=int(video["height"]),
        fps=_fps(video.get("avg_frame_rate", "30/1")),
        has_audio=any(stream.get("codec_type") == "audio" for stream in data["streams"]),
        sidecar_srt=sidecar_srt,
        attached_pic=attached_index is not None,
        attached_pic_index=attached_index,
    )


def probe_video(path: Path) -> VideoProbe:
    output = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    sidecar = path.with_suffix(".srt")
    return probe_from_ffprobe(path, json.loads(output), sidecar if sidecar.exists() else None)
