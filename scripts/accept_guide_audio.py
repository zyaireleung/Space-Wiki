#!/usr/bin/env python3
"""Run the production Guide pipeline on a real sample for acceptance checks."""

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from wiki_pipeline.config import load_settings
from wiki_pipeline.extract.sections import Cue
from wiki_pipeline.handlers import run_job
from wiki_pipeline.models import Job
from wiki_pipeline.probe import probe_video
from wiki_pipeline.providers.factory import REQUIRED  # noqa: F401
from wiki_pipeline.providers.http import ASRClient, EmbeddingClient, LLMClient, VisionClient
from wiki_pipeline.providers.omni_asr import OmniAsrClient


class ReplayASR:
    def __init__(self, cues: list[Cue]):
        self.cues = list(cues)

    def transcribe(self, path: Path) -> list[Cue]:
        return [Cue(cue.start, cue.end, cue.text) for cue in self.cues]


def load_cues(path: Path) -> list[Cue]:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get("cues", []) if isinstance(data, dict) else data
    return [
        Cue(float(row["start"]), float(row["end"]), str(row["text"]).strip())
        for row in rows
        if str(row.get("text", "")).strip()
    ]


def build_providers(settings, cues, srt, degrade_llm_vision):
    configs = settings.providers
    missing = []
    if "embedding" not in configs:
        missing.append("embedding")
    if cues is None and srt is None and "asr" not in configs:
        missing.append("asr")
    if missing:
        raise SystemExit("missing providers: " + ", ".join(missing))

    asr = None
    if cues is not None:
        asr = ReplayASR(load_cues(Path(cues)))
    elif srt is None:
        asr = ASRClient(configs["asr"])

    llm = None
    if not degrade_llm_vision and "llm" in configs:
        llm = LLMClient(configs["llm"])
    vision = None
    if not degrade_llm_vision and "vision" in configs:
        vision = VisionClient(configs["vision"])

    omni = (
        OmniAsrClient(settings.omni_asr)
        if settings.omni_asr is not None
        else None
    )
    return SimpleNamespace(
        asr=asr,
        vision=vision,
        embedding=EmbeddingClient(configs["embedding"]),
        llm=llm,
        omni_asr=omni,
    )


def parse_field(text: str, label: str) -> str:
    match = re.search(rf"^- {re.escape(label)}: (.+)$", text, flags=re.MULTILINE)
    return match.group(1).strip() if match else ""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--srt", type=Path)
    parser.add_argument("--cues", type=Path)
    parser.add_argument("--providers", required=True, type=Path)
    parser.add_argument("--wiki-root", required=True, type=Path)
    parser.add_argument("--subtype", default="Guide")
    parser.add_argument("--degrade-llm-vision", action="store_true")
    args = parser.parse_args(argv)

    settings = load_settings(args.providers, wiki_root=args.wiki_root)
    providers = build_providers(
        settings, args.cues, args.srt, args.degrade_llm_vision
    )

    input_dir = Path(tempfile.mkdtemp(prefix="accept-guide-audio-"))
    try:
        staged_video = input_dir / args.video.name
        shutil.copy2(args.video, staged_video)
        if args.srt is not None:
            shutil.copy2(args.srt, staged_video.with_suffix(".srt"))
        result = run_job(
            Job(source=staged_video, type="Video", subtype=args.subtype),
            settings,
            providers,
            probe_video,
        )
    finally:
        shutil.rmtree(input_dir, ignore_errors=True)

    meta_dir = args.wiki_root / "meta"
    audio_metas = sorted(
        meta_dir.glob("*_audio_meta.md"), key=lambda p: p.stat().st_mtime
    )
    if not audio_metas:
        print("ERROR: no audio meta found", file=sys.stderr)
        return 2
    audio_meta = audio_metas[-1]
    text = audio_meta.read_text(encoding="utf-8")
    status = parse_field(text, "状态")
    subtitle_source = parse_field(text, "字幕来源")
    cross_check = parse_field(text, "交叉校验")
    stitch = parse_field(text, "拼接")
    windows = len(re.findall(r"^#### 窗口 ", text, flags=re.MULTILINE))

    print(f"video_meta={result.meta_path}")
    print(f"task={result.task_path}")
    print(f"audio_meta={audio_meta}")
    print(f"status={status}")
    print(f"subtitle_source={subtitle_source}")
    print(f"cross_check={cross_check}")
    print(f"stitch={stitch}")
    print(f"windows={windows}")
    if status in {"", "asr_failed", "asr_skipped"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
