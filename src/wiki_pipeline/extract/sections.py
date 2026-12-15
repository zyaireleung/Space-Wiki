import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Cue:
    start: float
    end: float
    text: str


@dataclass
class Section:
    heading: str
    start: float
    end: float
    text: str


def parse_srt(path: Path) -> list[Cue]:
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8").strip())
    cues: list[Cue] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 3:
            continue
        start_text, end_text = lines[1].split(" --> ")
        cues.append(Cue(_seconds(start_text), _seconds(end_text), "".join(lines[2:])))
    return cues


def _seconds(value: str) -> float:
    hours, minutes, rest = value.split(":")
    seconds, millis = rest.split(",")
    return int(hours) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def merge_sections(cues: list[Cue], gap_sec: float = 5.0) -> list[Section]:
    if not cues:
        return []
    groups: list[list[Cue]] = [[cues[0]]]
    for cue in cues[1:]:
        if cue.start - groups[-1][-1].end > gap_sec:
            groups.append([cue])
        else:
            groups[-1].append(cue)
    sections = []
    for group in groups:
        text = "".join(cue.text for cue in group)
        heading = group[0].text[:12] or "段落"
        sections.append(
            Section(heading=heading, start=group[0].start, end=group[-1].end, text=text)
        )
    return sections


def block_timestamp(seconds: float, fps: float) -> str:
    total = int(seconds)
    frames = int(round((seconds - total) * fps))
    limit = max(1, int(round(fps)))
    if frames >= limit:
        total += 1
        frames = 0
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}:{frames:02d}"


def clock_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def timecode_timestamp(seconds: float, fps: float) -> str:
    total = max(0, int(seconds))
    frames = int(round((seconds - total) * fps))
    limit = max(1, int(round(fps)))
    if frames >= limit:
        total += 1
        frames = 0
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}:{frames:02d}"


format_timestamp = block_timestamp
