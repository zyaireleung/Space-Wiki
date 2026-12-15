import subprocess
from pathlib import Path

from PIL import Image, ImageStat

from wiki_pipeline.probe import VideoProbe


def _grab(
    video: Path, out: Path, seconds: float | None, video_index: int | None
) -> Path:
    command = ["ffmpeg", "-y", "-v", "error"]
    if seconds is not None:
        command += ["-ss", f"{seconds:.3f}"]
    command += ["-i", str(video)]
    if video_index is not None:
        command += ["-map", f"0:v:{video_index}"]
    command += ["-frames:v", "1", str(out)]
    subprocess.run(
        command,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out


def _blank(path: Path) -> bool:
    with Image.open(path) as image:
        gray = image.convert("L")
        stat = ImageStat.Stat(gray)
        return stat.mean[0] < 8 and stat.stddev[0] < 4


def extract_cover(video: Path, probe: VideoProbe, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    if probe.attached_pic:
        return _grab(video, out, None, video_index=probe.attached_pic_index or 0)
    candidate = _grab(video, out, 0.5, video_index=None)
    if not _blank(candidate):
        return candidate
    return _grab(video, out, 0.0, video_index=None)
