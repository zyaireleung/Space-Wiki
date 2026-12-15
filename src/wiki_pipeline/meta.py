from datetime import datetime

from wiki_pipeline.frontmatter import MetaDoc
from wiki_pipeline.naming import meta_name
from wiki_pipeline.probe import VideoProbe


def build_meta(
    raw_filename: str,
    probe: VideoProbe,
    subtype: str,
    vector_id: str,
    now: datetime,
    url: str = "",
    site: str = "",
    creater: str = "",
    creater_id: str = "",
) -> MetaDoc:
    return MetaDoc(
        title=meta_name(raw_filename).removesuffix(".md"),
        type="Video",
        subtype=subtype,
        tags=[],
        source=None,
        related=[],
        meta=[
            f"duration_sec: {probe.duration_sec:g}",
            f"width: {probe.width}",
            f"height: {probe.height}",
            f"url: {url}",
            f"site: {site}",
            f"creater: {creater}",
            f"creater_id: {creater_id}",
            f"vector_id: {vector_id}",
        ],
        created=now,
        updated=now,
        body="",
    )
