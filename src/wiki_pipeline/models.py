from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from wiki_pipeline.frontmatter import MetaDoc, TaskDoc
from wiki_pipeline.probe import VideoProbe


@dataclass(frozen=True)
class Job:
    source: Path
    type: str = "Video"
    subtype: str | None = None


@dataclass
class RawContext:
    root: Path
    run_id: str
    staging: Path
    source: Path
    staged: Path
    raw_name: str
    raw_vector_id: str
    type: str
    subtype: str
    probe: VideoProbe
    now: datetime
    meta: MetaDoc


@dataclass
class SubRawSpec:
    src: Path
    dst: Path
    meta: MetaDoc | None = None
    vector: tuple[str, dict[str, Any]] | None = None
    start_sec: float | None = None
    end_sec: float | None = None
    anchor_sec: float | None = None
    timestamp: str = ""


@dataclass
class TaskSection:
    title: str
    body: str
    start: float | None = None
    end: float | None = None
    evidence: list[str] = field(default_factory=list)


@dataclass
class AnalysisResult:
    meta: MetaDoc
    task: TaskDoc
    sub_raws: list[SubRawSpec] = field(default_factory=list)
    vectors: dict[str, dict[str, Any]] = field(default_factory=dict)
