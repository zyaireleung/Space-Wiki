import array
import difflib
import subprocess
import sys
import unicodedata
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


def extract_audio(video: Path, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-acodec",
            "pcm_s16le",
            str(out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out


@dataclass(frozen=True)
class AudioWindow:
    index: int
    start: float
    end: float


def plan_windows(
    duration_sec: float,
    window_sec: float = 30.0,
    step_sec: float = 29.0,
    min_tail_sec: float = 5.0,
) -> list[AudioWindow]:
    if duration_sec <= 0:
        return []
    if duration_sec <= window_sec:
        return [AudioWindow(0, 0.0, float(duration_sec))]
    windows: list[AudioWindow] = []
    start = 0.0
    while True:
        end = min(start + window_sec, duration_sec)
        if end - start < min_tail_sec and windows:
            seal_start = max(0.0, duration_sec - window_sec)
            previous = windows[-1]
            if previous.start != seal_start or previous.end != duration_sec:
                windows.append(
                    AudioWindow(len(windows), seal_start, float(duration_sec))
                )
            break
        windows.append(AudioWindow(len(windows), float(start), float(end)))
        if end >= duration_sec:
            break
        start += step_sec
    return windows


def slice_windows(
    audio: Path, windows: Sequence[AudioWindow], workdir: Path
) -> list[Path]:
    workdir.mkdir(parents=True, exist_ok=True)
    chunks: list[Path] = []
    for window in windows:
        out = workdir / f"window_{window.index:03d}.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                "-ss",
                f"{window.start:.3f}",
                "-t",
                f"{max(0.0, window.end - window.start):.3f}",
                "-i",
                str(audio),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-acodec",
                "pcm_s16le",
                str(out),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        chunks.append(out)
    return chunks


def normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text or "").casefold()
    return "".join(character for character in normalized if character.isalnum())


def similarity(a: str, b: str) -> float:
    left = normalize_text(a)
    right = normalize_text(b)
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio()


def lcs_dedup(prev: str, nxt: str, min_chars: int = 4) -> tuple[str, str, int]:
    prev_text = (prev or "").rstrip()
    next_text = (nxt or "").lstrip()
    limit = min(len(prev_text), len(next_text))
    for length in range(limit, min_chars - 1, -1):
        prefix = next_text[:length]
        if prev_text.endswith(prefix):
            return next_text[length:], prefix, length
    return nxt, "", 0


def find_silence_point(
    audio: Path,
    boundary: float,
    search_sec: float = 1.0,
    frame_ms: float = 50.0,
) -> float | None:
    with wave.open(str(audio), "rb") as handle:
        sample_rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        total_frames = handle.getnframes()
        if width != 2:
            raise ValueError(f"unsupported sample width: {width}")
        raw = handle.readframes(total_frames)
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    if channels > 1:
        mono = array.array(
            "h",
            (
                int(sum(samples[i : i + channels]) / channels)
                for i in range(0, len(samples) - channels + 1, channels)
            ),
        )
        samples = mono
    total = len(samples)
    if total <= 0 or sample_rate <= 0:
        return None
    region_start = max(0, int((boundary - search_sec) * sample_rate))
    region_end = min(total, int((boundary + search_sec) * sample_rate))
    if region_end <= region_start:
        return None
    frame_size = max(1, int(sample_rate * frame_ms / 1000.0))
    frames: list[tuple[int, int, float]] = []
    cursor = region_start
    while cursor < region_end:
        end = min(cursor + frame_size, region_end)
        segment = samples[cursor:end]
        if len(segment) == 0:
            break
        rms = (sum(value * value for value in segment) / len(segment)) ** 0.5 / 32768.0
        frames.append((cursor, end, rms))
        cursor = end
    if not frames:
        return None
    min_frame = min(frames, key=lambda item: item[2])
    max_rms = max(item[2] for item in frames)
    threshold = max(0.005, 0.1 * max_rms)
    if min_frame[2] <= threshold:
        center = (min_frame[0] + min_frame[1]) / 2.0 / sample_rate
        return float(center)
    return None


@dataclass
class StitchJoin:
    boundary: float
    method: str
    removed: str = ""
    removed_chars: int = 0
    silence_sec: float | None = None


@dataclass
class StitchResult:
    transcript: str
    segments: list[str] = field(default_factory=list)
    joins: list[StitchJoin] = field(default_factory=list)
    uncertain: bool = False


def stitch_transcripts(
    texts: Sequence[str],
    windows: Sequence[AudioWindow],
    audio: Path,
) -> StitchResult:
    segments = [str(text or "") for text in texts]
    joins: list[StitchJoin] = []
    uncertain = False
    for index in range(1, len(segments)):
        prev = segments[index - 1]
        current = segments[index]
        prev_window = windows[index - 1]
        current_window = windows[index]
        boundary = (prev_window.end + current_window.start) / 2.0
        if prev.strip() and current.strip():
            new_next, removed, length = lcs_dedup(prev, current)
            if length > 0:
                segments[index] = new_next
                joins.append(
                    StitchJoin(
                        boundary=boundary,
                        method="lcs_dedup",
                        removed=removed,
                        removed_chars=length,
                    )
                )
                continue
        silence = find_silence_point(audio, boundary)
        if silence is not None:
            joins.append(
                StitchJoin(
                    boundary=boundary,
                    method="silence_split",
                    silence_sec=silence,
                )
            )
        else:
            uncertain = True
            joins.append(StitchJoin(boundary=boundary, method="stitch_uncertain"))

    transcript = ""
    for index, piece in enumerate(segments):
        if not piece.strip():
            continue
        if not transcript:
            transcript = piece
            continue
        join = joins[index - 1] if index - 1 < len(joins) else None
        separator = "" if join is not None and join.method == "lcs_dedup" else "\n"
        transcript += separator + piece
    return StitchResult(
        transcript=transcript,
        segments=segments,
        joins=joins,
        uncertain=uncertain,
    )


@dataclass
class WindowCheck:
    index: int
    start: float
    end: float
    omni_text: str
    cue_text: str
    similarity: float | None
    status: str


def cross_check(
    omni_texts: Sequence[str],
    cues: Sequence,
    windows: Sequence[AudioWindow],
    threshold: float = 0.6,
) -> list[WindowCheck]:
    if not cues:
        return []
    checks: list[WindowCheck] = []
    for position, window in enumerate(windows):
        omni_text = str(omni_texts[position]) if position < len(omni_texts) else ""
        cue_text = "".join(
            cue.text.strip()
            for cue in cues
            if cue.end > window.start and cue.start < window.end
        )
        score = similarity(omni_text, cue_text)
        checks.append(
            WindowCheck(
                index=window.index,
                start=window.start,
                end=window.end,
                omni_text=omni_text,
                cue_text=cue_text,
                similarity=score,
                status="asr_conflict" if score < threshold else "ok",
            )
        )
    return checks


@dataclass
class AudioAsrReport:
    status: str
    subtitle_source: str
    windows: list[AudioWindow] = field(default_factory=list)
    window_texts: list[str] = field(default_factory=list)
    stitch: StitchResult | None = None
    checks: list[WindowCheck] = field(default_factory=list)
    cross_check_status: str = "no_cues"
    conflict: bool = False
    error: str | None = None
    raw_output: str | None = None


_SENSITIVE_MARKERS = (
    "api_key",
    "token",
    "authorization",
    "password",
    "secret",
)


def _clean_error_text(text: str, limit: int = 500) -> str:
    lines = [
        line
        for line in str(text).splitlines()
        if not any(marker in line.lower() for marker in _SENSITIVE_MARKERS)
    ]
    return "\n".join(lines).strip()[:limit]


def _sanitize_raw_output(text: str | None, limit: int = 4000) -> str | None:
    if text is None:
        return None
    lines = [
        line
        for line in str(text).splitlines()
        if not any(marker in line.lower() for marker in _SENSITIVE_MARKERS)
    ]
    cleaned = "\n".join(lines)
    if not cleaned.strip():
        return None
    return cleaned[:limit]


def analyze_guide_audio(
    audio: Path,
    duration_sec: float,
    cues: Sequence,
    subtitle_source: str,
    omni,
    workdir: Path,
) -> AudioAsrReport:
    if omni is None:
        return AudioAsrReport(
            status="asr_skipped",
            subtitle_source=subtitle_source,
        )
    windows: list[AudioWindow] = []
    window_texts: list[str] = []
    try:
        windows = plan_windows(duration_sec)
        if not windows:
            raise ValueError("no audio windows")
        chunks = slice_windows(audio, windows, workdir)
        texts = omni.transcribe_windows(chunks)
        if not isinstance(texts, (list, tuple)):
            raise ValueError("provider returned non-list result")
        if len(texts) != len(windows):
            raise ValueError(
                f"provider returned {len(texts)} windows, expected {len(windows)}"
            )
        window_texts = [str(text if text is not None else "") for text in texts]
        if all(not text.strip() for text in window_texts):
            raise ValueError("all windows empty")
        stitch = stitch_transcripts(window_texts, windows, audio)
        checks = cross_check(window_texts, cues, windows)
        if not cues:
            cross_check_status = "no_cues"
            conflict = False
        else:
            conflict = any(check.status == "asr_conflict" for check in checks)
            cross_check_status = "asr_conflict" if conflict else "ok"
        return AudioAsrReport(
            status="ok",
            subtitle_source=subtitle_source,
            windows=windows,
            window_texts=window_texts,
            stitch=stitch,
            checks=checks,
            cross_check_status=cross_check_status,
            conflict=conflict,
        )
    except Exception as error:  # noqa: BLE001 - failures are reported in meta
        raw_output = _sanitize_raw_output(getattr(error, "raw_output", None))
        message = _clean_error_text(f"{type(error).__name__}: {error}", 500)
        return AudioAsrReport(
            status="asr_failed",
            subtitle_source=subtitle_source,
            windows=windows,
            window_texts=window_texts,
            cross_check_status="no_cues" if not cues else "ok",
            error=message,
            raw_output=raw_output,
        )


def _mmss(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _render_join(join: StitchJoin) -> str:
    prefix = f"- 边界 {_mmss(join.boundary)}: "
    if join.method == "lcs_dedup":
        return prefix + f"lcs_dedup（去重 {join.removed_chars} 字）"
    if join.method == "silence_split":
        silence = join.silence_sec if join.silence_sec is not None else join.boundary
        return prefix + f"silence_split @ {_mmss(silence)}（保留两段）"
    return prefix + "stitch_uncertain（保留两段）"


def render_asr_body(report: AudioAsrReport) -> str:
    lines = ["## Omni ASR", "", f"- 状态: {report.status}"]
    if report.status == "asr_skipped":
        lines.extend(["", "未配置 Omni ASR provider。"])
        return "\n".join(lines)
    if report.status == "asr_failed":
        safe_error = _clean_error_text(report.error or "unknown", 500)
        lines.append(f"- 错误: {safe_error or 'unknown'}")
        raw_output = _sanitize_raw_output(report.raw_output)
        if raw_output:
            lines.extend(["", "### 原始返回", "", raw_output])
        return "\n".join(lines)

    stitch = report.stitch
    stitch_status = "stitch_uncertain" if stitch and stitch.uncertain else "ok"
    lines.append(f"- 字幕来源: {report.subtitle_source}")
    lines.append(f"- 交叉校验: {report.cross_check_status}")
    lines.append(f"- 拼接: {stitch_status}")
    lines.extend(["", "### 窗口转写"])
    for position, window in enumerate(report.windows):
        text = (
            report.window_texts[position]
            if position < len(report.window_texts)
            else ""
        )
        lines.extend(
            [
                "",
                f"#### 窗口 {window.index + 1} "
                f"[{_mmss(window.start)}–{_mmss(window.end)}]",
                "",
                text if text.strip() else "（空）",
            ]
        )
    lines.extend(["", "### 拼接结果"])
    if stitch and stitch.joins:
        lines.extend([""] + [_render_join(join) for join in stitch.joins])
    else:
        lines.extend(["", "- 无"])
    lines.extend(
        ["", "### 整轨转写", "", stitch.transcript if stitch else ""]
    )
    if report.checks:
        lines.extend(
            [
                "",
                "### 字幕交叉校验",
                "",
                "| 窗口 | 时间 | 相似度 | 状态 |",
                "| --- | --- | --- | --- |",
            ]
        )
        for check in report.checks:
            score = check.similarity if check.similarity is not None else 0.0
            lines.append(
                f"| {check.index + 1} | {_mmss(check.start)}–{_mmss(check.end)} "
                f"| {score:.2f} | {check.status} |"
            )
    return "\n".join(lines)
