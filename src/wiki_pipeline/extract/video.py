import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from wiki_pipeline.extract.sections import (
    Cue,
    Section,
    block_timestamp,
    merge_sections,
    parse_srt,
    timecode_timestamp,
)
from wiki_pipeline.extract.guide import segment_cues
from wiki_pipeline.extract.evidence import detect_evidence
from wiki_pipeline.extract.keyframe import (
    choose_keyframe,
    extract_scene_frames,
    extract_window_frames,
    first_sentences,
)
from wiki_pipeline.extract.timeline import TimelineScene
from wiki_pipeline.probe import VideoProbe


@dataclass
class Keyframe:
    timestamp: str
    image: Path
    caption: str
    ocr: str
    seconds: float = 0.0
    anchor_sec: float | None = None


@dataclass
class AudioSegment:
    start: float
    end: float
    kind: str
    description: str


@dataclass
class VideoExtract:
    summary: str
    sections: list[Section]
    audio: list[AudioSegment]
    keyframes: list[Keyframe] = field(default_factory=list)
    transcript: str = ""
    timeline: list[TimelineScene] = field(default_factory=list)
    cues: list[Cue] = field(default_factory=list)


def _cues(probe: VideoProbe, subtype: str, asr) -> list[Cue]:
    if subtype == "Footage":
        return []
    if probe.sidecar_srt:
        return parse_srt(probe.sidecar_srt)
    if probe.has_audio:
        return asr.transcribe(probe.path)
    return []


def _grab_frame(video: Path, seconds: float, out: Path) -> Path:
    subprocess.run(
        ["ffmpeg", "-y", "-ss", str(seconds), "-i", str(video), "-frames:v", "1", str(out)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out


def _meaningful(text: str) -> str:
    text = text.strip()
    has_content = any(
        character.isalnum() or "\u4e00" <= character <= "\u9fff"
        for character in text
    )
    return text if has_content else ""


def keyframe_times(
    subtype: str, probe: VideoProbe, sections: list[Section], limit: int = 6
) -> list[float]:
    duration = probe.duration_sec
    if duration <= 0:
        return []
    if subtype == "Guide" and sections:
        times = {round(min(section.start, duration - 1e-3), 3) for section in sections}
        return sorted(times)[:limit]
    interval = max(2.0, duration / limit)
    count = min(limit, math.ceil(duration / interval))
    return [
        round(index * interval, 3)
        for index in range(count)
        if index * interval < duration
    ]


def extract_video(
    probe: VideoProbe,
    subtype: str,
    providers,
    workdir: Path,
    timeline_fn=None,
    guide_screenshots: bool = False,
) -> VideoExtract:
    workdir.mkdir(parents=True, exist_ok=True)

    if subtype in {"Reference", "Footage"}:
        if timeline_fn is None:
            raise ValueError(
                f"{subtype} video requires a video-to-prompt timeline runner"
            )
        timeline = timeline_fn(probe.path)
        keyframes = []
        if providers.vision is not None:
            for index, scene in enumerate(timeline, start=1):
                frames = extract_scene_frames(
                    probe.path,
                    scene,
                    probe.fps or 30,
                    workdir / f"scene_{index:04d}",
                )
                query = first_sentences(scene.description, 4)
                pick = choose_keyframe(
                    frames,
                    query,
                    lambda image, text: providers.vision.caption(
                        image,
                        "这张图是否包含以下描述中的主要元素、动作或文字？"
                        "只回答“是”或“否”。\n"
                        + text,
                    )
                    .strip()
                    .startswith("是"),
                )
                if pick is None:
                    continue
                image = pick.frame.path
                keyframes.append(
                    Keyframe(
                        timestamp=timecode_timestamp(
                            pick.frame.seconds, probe.fps or 30
                        ),
                        image=image,
                        caption=providers.vision.caption(image, "描述画面内容"),
                        ocr=_meaningful(providers.vision.ocr(image)),
                        seconds=pick.frame.seconds,
                        anchor_sec=pick.frame.seconds,
                    )
                )
        return VideoExtract("", [], [], keyframes, "", timeline, [])

    cues = _cues(probe, subtype, providers.asr)
    sections = (
        segment_cues(cues, providers.llm)
        if subtype == "Guide"
        else merge_sections(cues)
    )

    keyframes = []
    if (
        subtype == "Guide"
        and guide_screenshots
        and providers.vision is not None
    ):
        for index, item in enumerate(detect_evidence(cues, providers.llm), start=1):
            cue = cues[item.cue_index - 1]
            frames = extract_window_frames(
                probe.path,
                max(0.0, cue.start - 0.5),
                min(probe.duration_sec, cue.end + 0.5),
                probe.fps or 30,
                workdir / f"evidence_{index:04d}",
            )
            def confirm(image, query):
                answer = providers.vision.caption(
                    image,
                    "这张图是否能确认以下信息点？只回答“是”或“否”。\n" + query,
                )
                return answer.strip().startswith("是")
            after = [frame for frame in frames if frame.seconds >= cue.end]
            before = [frame for frame in frames if frame.seconds < cue.end]
            pick = choose_keyframe(after, item.query, confirm)
            if pick is None or not pick.confirmed:
                pick = choose_keyframe(before, item.query, confirm)
            if pick is None or not pick.confirmed:
                continue
            image = pick.frame.path
            keyframes.append(
                Keyframe(
                    timestamp=timecode_timestamp(
                        pick.frame.seconds, probe.fps or 30
                    ),
                    image=image,
                    caption=providers.vision.caption(image, "描述画面内容"),
                    ocr=_meaningful(providers.vision.ocr(image)),
                    seconds=pick.frame.seconds,
                    anchor_sec=(cue.start + cue.end) / 2,
                )
            )
    elif subtype != "Guide":
        for index, seconds in enumerate(
            keyframe_times(subtype, probe, sections), start=1
        ):
            image = _grab_frame(
                probe.path, seconds, workdir / f"keyframe_{index:04d}.png"
            )
            keyframes.append(
                Keyframe(
                    timestamp=block_timestamp(seconds, probe.fps),
                    image=image,
                    caption=providers.vision.caption(image, "描述画面内容"),
                    ocr=_meaningful(providers.vision.ocr(image)),
                    seconds=seconds,
                    anchor_sec=seconds,
                )
            )

    if subtype == "Guide":
        summary = (
            providers.llm.complete("总结以下字幕：" + "".join(cue.text for cue in cues))
            if cues and not sections
            else ""
        )
    elif subtype in {"Reference", "Footage"}:
        summary = (
            providers.llm.complete("概括画面：" + "".join(frame.caption for frame in keyframes))
            if keyframes
            else ""
        )
    else:
        summary = (
            providers.llm.complete("总结内容：" + "".join(cue.text for cue in cues))
            if cues
            else ""
        )

    audio = []
    if probe.has_audio:
        kind = "Speech" if cues else "Music"
        audio.append(AudioSegment(0, probe.duration_sec, kind, "原声"))

    return VideoExtract(
        summary=summary,
        sections=sections,
        audio=audio,
        keyframes=keyframes,
        transcript="".join(cue.text for cue in cues),
        cues=cues,
    )
