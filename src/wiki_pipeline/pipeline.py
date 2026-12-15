import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from uuid import uuid4

from wiki_pipeline.config import Settings
from wiki_pipeline.extract.audio import (
    analyze_guide_audio,
    extract_audio,
    render_asr_body,
)
from wiki_pipeline.extract.cover import extract_cover
from wiki_pipeline.extract.sections import (
    clock_timestamp,
    timecode_timestamp,
)
from wiki_pipeline.extract.timeline import TimelineScene
from wiki_pipeline.extract.video import VideoExtract, extract_video
from wiki_pipeline.frontmatter import TaskDoc, render_meta, render_task
from wiki_pipeline.ids import task_id as make_task_id
from wiki_pipeline.ids import vector_id_raw, vector_id_task
from wiki_pipeline.index import render_indexes
from wiki_pipeline.meta import build_meta
from wiki_pipeline.meta_schema import validate_meta
from wiki_pipeline.models import AnalysisResult, RawContext, SubRawSpec
from wiki_pipeline.naming import ensure_unique_raw
from wiki_pipeline.probe import VideoProbe, probe_video
from wiki_pipeline.subraws import audio_meta, image_meta, vector_payload
from wiki_pipeline.subtype import infer_video_subtype
from wiki_pipeline.txn import Bundle, commit_bundle, recover_pending

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}


@dataclass
class RunResult:
    meta_path: Path
    task_path: Path
    task_id: str
    task_vector_id: str


def render_meta_body(subtype: str, extract: VideoExtract, fps: float = 30.0) -> str:
    if subtype == "Guide" and extract.sections:
        blocks = []
        for index, section in enumerate(extract.sections, start=1):
            start = clock_timestamp(section.start)
            end = clock_timestamp(section.end)
            duration = max(0.0, section.end - section.start)
            blocks.append(
                f"## {index:02d} {section.heading} [{start}–{end}] {duration:g}s\n\n{section.text}"
            )
        return "\n\n".join(blocks)
    if subtype in {"Reference", "Footage"} and extract.timeline:
        blocks = []
        for scene in extract.timeline:
            start = timecode_timestamp(scene.start_sec, fps)
            end = timecode_timestamp(scene.end_sec, fps)
            blocks.append(
                f"## {_scene_heading(scene)} [{start}–{end}] {scene.duration:.3f}s\n\n"
                f"{scene.description}"
            )
        return "\n\n".join(blocks)
    if extract.summary:
        return f"## 内容说明\n{extract.summary}"
    return ""


def _scene_heading(scene: TimelineScene) -> str:
    for mark in ("。", "！", "？", ". ", "! ", "? "):
        if mark in scene.description:
            return scene.description.split(mark, 1)[0].strip()
    return scene.description


def render_task_body(
    subtype: str,
    extract: VideoExtract,
    fps: float = 30.0,
    assets: list[SubRawSpec] | None = None,
) -> str:
    assets = list(assets or [])
    used: set[int] = set()
    cover = next(
        (
            asset
            for asset in assets
            if asset.meta is not None and asset.meta.subtype == "Cover"
        ),
        None,
    )
    if cover is not None:
        used.add(id(cover))
    audio = next(
        (
            asset
            for asset in assets
            if asset.meta is not None and asset.meta.type == "Audio"
        ),
        None,
    )

    if subtype == "Guide":
        parts = []
        for index, section in enumerate(extract.sections, start=1):
            duration = max(0.0, section.end - section.start)
            block = (
                f"## {index:02d} {section.heading} "
                f"[{clock_timestamp(section.start)}–{clock_timestamp(section.end)}] "
                f"{duration:g}s\n\n{section.text}"
            )
            links = _image_evidence(
                assets, section.start, section.end, fps, used
            )
            if index == 1 and audio is not None:
                links.append(_audio_link(audio))
                used.add(id(audio))
            if links:
                block += "\n\n" + "\n".join(links)
            parts.append(block)
        if extract.transcript:
            parts.append(f"## 字幕全文\n{extract.transcript}")
    elif subtype == "Reference":
        parts = [_timeline_task(extract.timeline, fps, assets, audio, used)]
        if extract.sections:
            parts.append(f"## 字幕全文\n{extract.transcript}")
    elif subtype == "Footage":
        parts = [_timeline_task(extract.timeline, fps, assets, audio, used)]
    else:
        parts = [f"## 梗概\n{extract.summary}", f"## 原文\n{extract.transcript}"]

    unused = [
        asset
        for asset in assets
        if id(asset) not in used
        and asset.meta is not None
        and asset.meta.subtype != "Cover"
    ]
    if unused:
        parts.append(
            "## 附录\n" + "\n".join(_asset_line(asset, fps) for asset in unused)
        )
    body = "\n\n".join(part for part in parts if part)
    if cover is not None:
        body = f"![[{cover.dst.name}]]\n\n{body}"
    return body


def _timeline_task(
    timeline: list[TimelineScene],
    fps: float,
    assets: list[SubRawSpec],
    audio: SubRawSpec | None,
    used: set[int],
) -> str:
    blocks = []
    for index, scene in enumerate(timeline, start=1):
        start = timecode_timestamp(scene.start_sec, fps)
        end = timecode_timestamp(scene.end_sec, fps)
        block = (
            f"## {_scene_heading(scene)} [{start}–{end}] {scene.duration:.3f}s\n\n"
            f"{scene.description}"
        )
        links = _image_evidence(
            assets, scene.start_sec, scene.end_sec, fps, used
        )
        if index == 1 and audio is not None:
            links.append(_audio_link(audio))
            used.add(id(audio))
        if links:
            block += "\n\n" + "\n".join(links)
        blocks.append(block)
    return "\n\n".join(blocks)


def _image_evidence(
    assets: list[SubRawSpec],
    start: float,
    end: float,
    fps: float,
    used: set[int],
) -> list[str]:
    links = []
    for asset in assets:
        if id(asset) in used:
            continue
        if asset.meta is None or asset.meta.type != "Image":
            continue
        if asset.meta.subtype not in {"Screenshot", "KeyFrame"}:
            continue
        anchor = asset.anchor_sec if asset.anchor_sec is not None else asset.start_sec
        if anchor is None or not (start - 1e-6 <= anchor <= end + 1e-6):
            continue
        timestamp = asset.timestamp or timecode_timestamp(anchor, fps)
        links.append(f"![[{asset.dst.name}]] `{timestamp}`")
        used.add(id(asset))
    return links


def _audio_link(asset: SubRawSpec) -> str:
    start = clock_timestamp(asset.start_sec or 0.0)
    end = clock_timestamp(asset.end_sec or 0.0)
    return f"[[{asset.dst.name}]] `{start}–{end}`"


def _asset_line(asset: SubRawSpec, fps: float) -> str:
    if asset.meta is not None and asset.meta.type == "Image":
        timestamp = asset.timestamp or (
            timecode_timestamp(asset.start_sec, fps)
            if asset.start_sec is not None
            else ""
        )
        return f"![[{asset.dst.name}]]" + (f" `{timestamp}`" if timestamp else "")
    return f"[[{asset.dst.name}]]"


render_body = render_task_body


def build_video_task(
    bundle_name: str,
    raws: list[str],
    subtype: str,
    extract: VideoExtract,
    raw_meta: list[str],
    task_id: str,
    vector_id: str,
    now: datetime,
    fps: float = 30.0,
    assets: list[SubRawSpec] | None = None,
) -> TaskDoc:
    title = f"{bundle_name}_task"
    meta = [item for item in raw_meta if not item.startswith(("vector_id:", "task_id:"))]
    meta += [f"vector_id: {vector_id}", f"task_id: {task_id}"]
    return TaskDoc(
        title=title,
        type="Video",
        subtype=subtype,
        tags=[],
        source=[f"[[{raw}]]" for raw in raws],
        related=[],
        meta=meta,
        created=now,
        updated=now,
        body=f"# {title}\n\n{render_task_body(subtype, extract, fps, assets)}",
    )


def run_video(
    source: Path,
    settings: Settings,
    providers,
    subtype_override: str | None = None,
    probe_fn: Callable[[Path], VideoProbe] = probe_video,
    timeline_fn=None,
) -> RunResult:
    source = Path(source)
    if source.suffix.lower() not in VIDEO_SUFFIXES:
        raise ValueError(f"not a video file: {source.name}")

    root = settings.wiki_root
    recover_pending(root)
    run_id = uuid4().hex
    staging = root / "_state" / "staging" / run_id
    staging.mkdir(parents=True, exist_ok=True)

    try:
        context = ingest_video(
            source, root, staging, subtype_override, probe_fn
        )
        analysis = analyze_video(
            context,
            providers,
            timeline_fn=timeline_fn,
            guide_screenshots=getattr(settings, "guide_screenshots", False),
        )
        result = commit_analysis(context, analysis)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    shutil.rmtree(staging, ignore_errors=True)
    return result


def ingest_video(
    source: Path,
    root: Path,
    staging: Path,
    subtype_override: str | None,
    probe_fn: Callable[[Path], VideoProbe],
    now: datetime | None = None,
) -> RawContext:
    """Copy the raw, probe it, and build the video meta skeleton."""
    staged_raw = staging / source.name
    shutil.copy2(source, staged_raw)
    sidecar = source.with_suffix(".srt")
    if sidecar.exists():
        shutil.copy2(sidecar, staged_raw.with_suffix(".srt"))

    probe = probe_fn(staged_raw)
    subtype = subtype_override or infer_video_subtype(source.stem, probe)
    now = now or datetime.now()
    raw_name = ensure_unique_raw(root / "raw", source.name)
    raw_vector_id = vector_id_raw(raw_name, staged_raw)
    meta_doc = build_meta(raw_name, probe, subtype, raw_vector_id, now)
    problems = validate_meta(meta_doc)
    if problems:
        raise ValueError("; ".join(problems))

    return RawContext(
        root=root,
        run_id=staging.name,
        staging=staging,
        source=source,
        staged=staged_raw,
        raw_name=raw_name,
        raw_vector_id=raw_vector_id,
        type="Video",
        subtype=subtype,
        probe=probe,
        now=now,
        meta=meta_doc,
    )


def analyze_video(
    context: RawContext,
    providers,
    timeline_fn=None,
    guide_screenshots: bool = False,
) -> AnalysisResult:
    extract = extract_video(
        context.probe,
        context.subtype,
        providers,
        context.staging / "frames",
        timeline_fn=timeline_fn,
        guide_screenshots=guide_screenshots,
    )
    context.meta.body = render_meta_body(
        context.subtype, extract, context.probe.fps
    )
    raw_vector = providers.embedding.embed_video(context.staged)
    sub_raws = _video_subraws(context, extract, providers)

    task_title = f"{Path(context.raw_name).stem}_task"
    task_key = make_task_id(task_title)
    task_vector_id = vector_id_task(task_key)
    task_doc = build_video_task(
        Path(context.raw_name).stem,
        [context.raw_name],
        context.subtype,
        extract,
        context.meta.meta,
        task_key,
        task_vector_id,
        context.now,
        fps=context.probe.fps,
        assets=sub_raws,
    )
    task_vector = providers.embedding.embed_text(task_doc.body)

    vectors = {
        context.raw_vector_id: {
            "layer": "raw",
            "owner": context.meta.title,
            "model": "wemm",
            "vector": raw_vector,
            "start": None,
            "end": None,
        },
        task_vector_id: {
            "layer": "task",
            "owner": task_doc.title,
            "model": "wemm",
            "vector": task_vector,
            "start": None,
            "end": None,
        },
    }
    return AnalysisResult(
        meta=context.meta,
        task=task_doc,
        sub_raws=sub_raws,
        vectors=vectors,
    )


def _embed_image(providers, image: Path, fallback: str) -> list[float]:
    embed_image = getattr(providers.embedding, "embed_image", None)
    if embed_image is not None:
        return embed_image(image)
    return providers.embedding.embed_text(fallback)


def _embed_audio(providers, audio: Path, fallback: str) -> list[float]:
    embed_audio = getattr(providers.embedding, "embed_audio", None)
    if embed_audio is not None:
        return embed_audio(audio)
    return providers.embedding.embed_text(fallback)


def _video_subraws(
    context: RawContext, extract: VideoExtract, providers
) -> list[SubRawSpec]:
    stem = Path(context.raw_name).stem
    sub_raws = []

    cover_src = extract_cover(
        context.staged, context.probe, context.staging / f"{stem}_cover.png"
    )
    cover_dst = context.root / "raw" / f"{stem}_image_0001{cover_src.suffix}"
    cover_vector_id = vector_id_raw(cover_dst.name, cover_src)
    cover_body = ""
    if providers.vision is not None:
        cover_body = providers.vision.caption(
            cover_src, "识别封面中的文字与版面：列出文字内容、位置和层级。"
        ).strip()
        if not cover_body:
            cover_body = providers.vision.ocr(cover_src)
    cover_meta = image_meta(
        cover_dst,
        "Cover",
        context.raw_name,
        cover_vector_id,
        context.now,
        body=f"## 封面文字与布局\n{cover_body}",
        size_path=cover_src,
    )
    sub_raws.append(
        SubRawSpec(
            src=cover_src,
            dst=cover_dst,
            meta=cover_meta,
            vector=(
                cover_vector_id,
                vector_payload(
                    cover_meta.title, _embed_image(providers, cover_src, cover_body)
                ),
            ),
        )
    )

    if context.probe.has_audio and context.subtype == "Guide":
        audio_src = extract_audio(
            context.staged, context.staging / f"{stem}_audio.wav"
        )
        audio_dst = context.root / "raw" / f"{stem}_audio.wav"
        audio_vector_id = vector_id_raw(audio_dst.name, audio_src)
        audio_kind = extract.audio[0].kind if extract.audio else "Music"
        subtitle_source = (
            "sidecar_srt"
            if context.probe.sidecar_srt
            else ("asr" if extract.cues else "none")
        )
        report = analyze_guide_audio(
            audio_src,
            context.probe.duration_sec,
            extract.cues,
            subtitle_source,
            getattr(providers, "omni_asr", None),
            context.staging / f"{stem}_audio_windows",
        )
        audio_doc = audio_meta(
            audio_dst,
            audio_kind,
            context.raw_name,
            context.probe.duration_sec,
            audio_vector_id,
            context.now,
            body=render_asr_body(report),
        )
        sub_raws.append(
            SubRawSpec(
                src=audio_src,
                dst=audio_dst,
                meta=audio_doc,
                vector=(
                    audio_vector_id,
                    vector_payload(
                        audio_doc.title,
                        _embed_audio(
                            providers, audio_src, f"音频 {context.raw_name}"
                        ),
                    ),
                ),
                start_sec=0.0,
                end_sec=context.probe.duration_sec,
            )
        )

    image_subtype = "Screenshot" if context.subtype == "Guide" else "KeyFrame"
    for index, frame in enumerate(extract.keyframes, start=2):
        if not frame.image.exists():
            continue
        dst = context.root / "raw" / f"{stem}_image_{index:04d}{frame.image.suffix}"
        vector_id = vector_id_raw(dst.name, frame.image)
        body = f"## 图像描述\n{frame.caption}"
        if frame.ocr:
            body += f"\n\n## OCR\n{frame.ocr}"
        meta = image_meta(
            dst,
            image_subtype,
            context.raw_name,
            vector_id,
            context.now,
            timestamp=frame.timestamp,
            body=body,
            size_path=frame.image,
        )
        sub_raws.append(
            SubRawSpec(
                src=frame.image,
                dst=dst,
                meta=meta,
                vector=(
                    vector_id,
                    vector_payload(
                        meta.title,
                        _embed_image(providers, frame.image, frame.caption),
                    ),
                ),
                start_sec=frame.seconds,
                timestamp=frame.timestamp,
                anchor_sec=frame.anchor_sec,
            )
        )

    return sub_raws


def commit_analysis(context: RawContext, analysis: AnalysisResult) -> RunResult:
    meta_path = context.root / "meta" / f"{analysis.meta.title}.md"
    task_path = context.root / "task" / f"{analysis.task.title}.md"
    sub_metas = []
    vectors = dict(analysis.vectors)
    raw_writes = [(context.staged, context.root / "raw" / context.raw_name)]
    for spec in analysis.sub_raws:
        dst = spec.dst if spec.dst.is_absolute() else context.root / "raw" / spec.dst
        raw_writes.append((spec.src, dst))
        if spec.meta is not None:
            sub_metas.append(spec.meta)
        if spec.vector is not None:
            vector_id, payload = spec.vector
            vectors[vector_id] = payload

    sub_meta_writes = [
        (context.root / "meta" / f"{meta.title}.md", render_meta(meta))
        for meta in sub_metas
    ]
    index_writes = render_indexes(
        context.root,
        extra_meta=analysis.meta,
        extra_task=analysis.task,
        extra_metas=sub_metas,
    )
    task_id = next(
        item.removeprefix("task_id: ")
        for item in analysis.task.meta
        if item.startswith("task_id:")
    )
    commit_bundle(
        context.root,
        Bundle(
            run_id=context.run_id,
            staging=context.staging,
            raw_src=context.staged,
            raw_dst=context.root / "raw" / context.raw_name,
            raw_writes=raw_writes,
            text_writes=[
                (meta_path, render_meta(analysis.meta)),
                *sub_meta_writes,
                (task_path, render_task(analysis.task)),
                *index_writes,
            ],
            vectors=vectors,
            manifest_entry={
                "kind": "task",
                "bundle_key": context.raw_name,
                "task_id": task_id,
            },
            counter_value=None,
        ),
    )
    return RunResult(
        meta_path=meta_path,
        task_path=task_path,
        task_id=task_id,
        task_vector_id=vector_id_task(task_id),
    )
