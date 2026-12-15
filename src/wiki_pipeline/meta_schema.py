from dataclasses import dataclass

from wiki_pipeline.frontmatter import MetaDoc

TYPES = {"Video", "Audio", "Image", "Document", "Subtitle"}
SOURCE_KEYS = ("url", "site", "creater", "creater_id")

SUBTYPES = {
    "Video": {"Guide", "Reference", "Footage", "other"},
    "Audio": {"Speech", "Song", "Music", "SFX"},
    "Image": {"", "Characters", "Cover", "Screenshot", "KeyFrame"},
    "Document": {
        "PDF",
        "DOC",
        "DOCX",
        "PPT",
        "PPTX",
        "XLS",
        "XLSX",
        "RTF",
        "ODT",
        "ODS",
        "ODP",
        "CSV",
        "TSV",
        "MD",
    },
    "Subtitle": {"SRT", "ASR"},
}


@dataclass(frozen=True)
class MetaSpec:
    required: tuple[str, ...] = ()
    present: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()

    @property
    def allowed(self) -> tuple[str, ...]:
        return self.required + self.present + self.optional


VIDEO = MetaSpec(
    required=("duration_sec", "width", "height", "vector_id"),
    present=SOURCE_KEYS,
)
AUDIO = MetaSpec(required=("duration_sec", "vector_id"), present=SOURCE_KEYS)
IMAGE = MetaSpec(
    required=("width", "height", "vector_id"),
    present=SOURCE_KEYS,
    optional=("timestamp",),
)
DOCUMENT = MetaSpec(required=("parser", "chars", "vector_id"), present=SOURCE_KEYS)
SUBTITLE = MetaSpec(required=("duration_sec", "vector_id"), present=SOURCE_KEYS)

SPECS = {
    "Video": VIDEO,
    "Audio": AUDIO,
    "Image": IMAGE,
    "Document": DOCUMENT,
    "Subtitle": SUBTITLE,
}


def parse_meta_items(items: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for item in items:
        key, separator, value = item.partition(":")
        if not separator:
            raise ValueError(f"invalid meta item: {item!r}")
        key = key.strip()
        if not key or key in fields:
            raise ValueError(f"invalid or duplicate meta key: {key!r}")
        fields[key] = value.strip()
    return fields


def _has_source(doc: MetaDoc) -> bool:
    source = doc.source
    return source not in (None, "", [])


def _image_problems(doc: MetaDoc, fields: dict[str, str]) -> list[str]:
    subtype = doc.subtype or ""
    has_source = _has_source(doc)
    problems: list[str] = []
    if has_source:
        if subtype not in {"Cover", "Screenshot", "KeyFrame"}:
            problems.append("child Image requires Cover/Screenshot/KeyFrame subtype")
        if subtype in {"Screenshot", "KeyFrame"} and not fields.get("timestamp"):
            problems.append(f"{subtype} requires timestamp")
        if subtype == "Cover" and fields.get("timestamp"):
            problems.append("Cover must not have timestamp")
    else:
        if subtype not in {"", "Characters"}:
            problems.append("main Image subtype must be empty or Characters")
        if fields.get("timestamp"):
            problems.append("main Image must not have timestamp")
    return problems


def validate_meta(doc: MetaDoc) -> list[str]:
    if doc.type not in TYPES:
        raise ValueError(f"unknown type: {doc.type}")
    if (doc.subtype or "") not in SUBTYPES[doc.type]:
        raise ValueError(f"unknown subtype: {doc.type}/{doc.subtype}")

    fields = parse_meta_items(doc.meta)
    spec = SPECS[doc.type]
    problems: list[str] = []
    if "task_id" in fields:
        problems.append("meta must not contain task_id")
    problems += [
        f"missing meta key: {key}" for key in spec.required if not fields.get(key)
    ]
    problems += [
        f"missing meta key: {key}" for key in spec.present if key not in fields
    ]
    problems += [
        f"unknown meta key: {key}" for key in fields if key not in spec.allowed
    ]

    if doc.type == "Image":
        problems += _image_problems(doc, fields)
    elif doc.type in {"Video", "Document"} and _has_source(doc):
        problems.append(f"{doc.type} must not have source")

    return problems
