import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from wiki_pipeline.extract.timeline import TimelineScene


@dataclass(frozen=True)
class SceneFrame:
    index: int
    seconds: float
    path: Path


@dataclass(frozen=True)
class FramePick:
    frame: SceneFrame
    confirmed: bool
    reason: str


def candidate_window(duration: float) -> tuple[float, float]:
    if duration <= 0:
        return 0.0, 0.0
    if duration <= 0.6:
        return duration * 0.25, duration * 0.75
    return 0.4, duration


def first_sentences(text: str, limit: int = 4) -> str:
    sentences = []
    current = []
    for character in text:
        current.append(character)
        if character in "。！？!?":
            sentences.append("".join(current).strip())
            current = []
            if len(sentences) >= limit:
                break
    if current and len(sentences) < limit:
        sentences.append("".join(current).strip())
    return "".join(sentences)


def scan_indices(frame_count: int, divisor: int = 6, min_step: int = 6) -> list[int]:
    if frame_count <= 0:
        return []
    step = max(min_step, round(frame_count / divisor))
    return list(range(0, frame_count, step))


def _metrics(path: Path) -> dict[str, float]:
    with Image.open(path) as opened:
        image = opened.convert("L")
        width, height = image.size
        scale = min(1.0, 720 / max(1, min(width, height)))
        if scale < 1.0:
            image = image.resize(
                (max(1, round(width * scale)), max(1, round(height * scale)))
            )
        values = np.asarray(image, dtype=np.float32)

    laplacian = (
        4 * values[1:-1, 1:-1]
        - values[:-2, 1:-1]
        - values[2:, 1:-1]
        - values[1:-1, :-2]
        - values[1:-1, 2:]
    )
    dx = np.abs(np.diff(values, axis=1))
    dy = np.abs(np.diff(values, axis=0))
    return {
        "sharpness": float(laplacian.var()),
        "edge_density": float(((dx[:-1, :] + dy[:, :-1]) > 30).mean()),
        "contrast": float(values.std()),
        "exposure": float(((values < 5) | (values > 250)).mean()),
    }


def _zscore(values: np.ndarray) -> np.ndarray:
    deviation = values.std()
    if deviation == 0:
        return np.zeros_like(values)
    return (values - values.mean()) / deviation


def rank_frames(frames: list[SceneFrame]) -> list[SceneFrame]:
    if not frames:
        return []
    rows = [_metrics(frame.path) for frame in frames]
    score = (
        _zscore(np.array([row["sharpness"] for row in rows]))
        + _zscore(np.array([row["edge_density"] for row in rows]))
        + _zscore(np.array([row["contrast"] for row in rows]))
        - _zscore(np.array([row["exposure"] for row in rows]))
    )
    order = np.argsort(-score)
    return [frames[index] for index in order]


def choose_keyframe(
    frames: list[SceneFrame],
    query: str,
    confirm,
    divisor: int = 6,
    min_step: int = 6,
) -> FramePick | None:
    if not frames:
        return None
    ranked = rank_frames(frames)
    checked: set[int] = set()

    for frame in ranked[:6]:
        checked.add(frame.index)
        if confirm(frame.path, query):
            return FramePick(frame, True, "image_params")

    for index in scan_indices(len(frames), divisor, min_step):
        frame = frames[index]
        if frame.index in checked:
            continue
        checked.add(frame.index)
        if confirm(frame.path, query):
            return FramePick(frame, True, "scan")

    return None


def extract_scene_frames(
    video: Path, scene: TimelineScene, fps: float, workdir: Path
) -> list[SceneFrame]:
    start, end = candidate_window(scene.duration)
    return extract_window_frames(
        video,
        scene.start_sec + start,
        scene.start_sec + end,
        fps,
        workdir,
    )


def extract_window_frames(
    video: Path, start_sec: float, end_sec: float, fps: float, workdir: Path
) -> list[SceneFrame]:
    fps = fps or 30
    start = max(0.0, start_sec)
    end = max(start, end_sec)
    if end <= start:
        seconds = start
        out = _grab(video, seconds, workdir / "0001.png")
        return [SceneFrame(0, seconds, out)]

    workdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{end - start:.3f}",
            "-i",
            str(video),
            "-vf",
            f"fps={fps:g}",
            str(workdir / "%04d.png"),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    paths = sorted(workdir.glob("*.png"))
    return [
        SceneFrame(index, start + index / fps, path)
        for index, path in enumerate(paths)
    ]


def _grab(video: Path, seconds: float, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{seconds:.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            str(out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out
