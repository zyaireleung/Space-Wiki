from datetime import datetime
from pathlib import Path

from PIL import Image

from wiki_pipeline.frontmatter import MetaDoc


def _meta(
    title: str,
    type_name: str,
    subtype: str,
    parent: str,
    fields: list[str],
    now: datetime,
    body: str = "",
) -> MetaDoc:
    return MetaDoc(
        title=title,
        type=type_name,
        subtype=subtype,
        tags=[],
        source=f"[[{parent}]]",
        related=[],
        meta=[
            "url: ",
            "site: ",
            "creater: ",
            "creater_id: ",
            *fields,
        ],
        created=now,
        updated=now,
        body=body,
    )


def image_meta(
    image: Path,
    subtype: str,
    parent: str,
    vector_id: str,
    now: datetime,
    timestamp: str = "",
    body: str = "",
    size_path: Path | None = None,
) -> MetaDoc:
    with Image.open(size_path or image) as opened:
        width, height = opened.size
    return _meta(
        f"{image.stem}_meta",
        "Image",
        subtype,
        parent,
        [
            f"width: {width}",
            f"height: {height}",
            f"timestamp: {timestamp}",
            f"vector_id: {vector_id}",
        ],
        now,
        body,
    )


def audio_meta(
    audio: Path,
    subtype: str,
    parent: str,
    duration_sec: float,
    vector_id: str,
    now: datetime,
    body: str = "",
) -> MetaDoc:
    return _meta(
        f"{audio.stem}_meta",
        "Audio",
        subtype,
        parent,
        [f"duration_sec: {duration_sec:g}", f"vector_id: {vector_id}"],
        now,
        body,
    )


def vector_payload(owner: str, vector: list[float]) -> dict:
    return {
        "layer": "raw",
        "owner": owner,
        "model": "wemm",
        "vector": vector,
        "start": None,
        "end": None,
    }
