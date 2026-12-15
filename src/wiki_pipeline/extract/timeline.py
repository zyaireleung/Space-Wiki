import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TimelineScene:
    start_sec: float
    end_sec: float
    description: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end_sec - self.start_sec)


def parse_timeline(data: dict | list) -> list[TimelineScene]:
    items = data.get("timeline", []) if isinstance(data, dict) else data
    scenes = []
    for item in items:
        if item.get("kind") != "scene":
            continue
        description = str(item.get("text") or item.get("description") or "").strip()
        if not description:
            continue
        start = float(item["start_s"])
        end = float(item["end_s"])
        if end < start:
            raise ValueError(f"timeline scene ends before it starts: {item}")
        scenes.append(TimelineScene(start, end, description))
    if not scenes:
        raise ValueError("timeline has no scene")
    return scenes


def run_video_to_prompt(
    video: Path,
    python: Path,
    script: Path,
    timeout_sec: int = 3600,
) -> list[TimelineScene]:
    result = subprocess.run(
        [str(python), str(script), str(video)],
        cwd=script.parent,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-2000:]
        raise RuntimeError(f"video-to-prompt failed: {detail}")
    return parse_timeline(json.loads(result.stdout))
