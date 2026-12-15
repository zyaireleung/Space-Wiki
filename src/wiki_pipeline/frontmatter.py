import json
from datetime import datetime
from pathlib import Path
from typing import TypeAlias

import yaml
from pydantic import BaseModel, Field

LinkValue: TypeAlias = str | list[str]


class MetaDoc(BaseModel):
    title: str
    type: str
    subtype: str | None = ""
    tags: list[str] = Field(default_factory=list)
    source: LinkValue | None = None
    related: LinkValue | None = None
    meta: list[str] = Field(default_factory=list)
    created: datetime
    updated: datetime
    body: str = ""


class TaskDoc(BaseModel):
    title: str
    type: str
    subtype: str | None = ""
    tags: list[str] = Field(default_factory=list)
    source: LinkValue
    related: LinkValue | None = None
    meta: list[str] = Field(default_factory=list)
    created: datetime
    updated: datetime
    body: str = ""


def _quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _links(key: str, value: LinkValue | None) -> list[str]:
    if value is None or value == "" or value == []:
        return [f"{key}:"]
    values = [value] if isinstance(value, str) else value
    if len(values) == 1:
        return [f"{key}: {_quoted(values[0])}"]
    return [f"{key}:"] + [f"  - {_quoted(item)}" for item in values]


def _timestamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M")


def _render(doc: MetaDoc | TaskDoc) -> str:
    lines = ["---", f"title: {_quoted(doc.title)}", f"type: {doc.type}"]
    lines.append(f"subtype: {doc.subtype}" if doc.subtype else "subtype:")
    if doc.tags:
        lines.append("tags:")
        lines.extend(f"  - {_quoted(tag)}" for tag in doc.tags)
    else:
        lines.append("tags: []")
    if doc.source is not None:
        lines.extend(_links("source", doc.source))
    lines.extend(_links("related", doc.related))
    if doc.meta:
        lines.append("meta:")
        lines.extend(f"  - {_quoted(item)}" for item in doc.meta)
    else:
        lines.append("meta: []")
    lines.append(f"created: {_timestamp(doc.created)}")
    lines.append(f"updated: {_timestamp(doc.updated)}")
    lines.append("---")
    if doc.body:
        lines.append(doc.body.rstrip("\n"))
    lines.append("")
    return "\n".join(lines)


def render_meta(doc: MetaDoc) -> str:
    return _render(doc)


def render_task(doc: TaskDoc) -> str:
    return _render(doc)


def _as_list(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _as_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def read_meta(path: Path) -> MetaDoc:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"invalid frontmatter: {path}")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError(f"invalid frontmatter: {path}")
    data = yaml.safe_load(text[4:end]) or {}
    return MetaDoc(
        title=data["title"],
        type=data["type"],
        subtype=data.get("subtype") or "",
        tags=_as_list(data.get("tags")),
        source=_as_list(data.get("source")),
        related=_as_list(data.get("related")),
        meta=_as_list(data.get("meta")),
        created=_as_datetime(data["created"]),
        updated=_as_datetime(data["updated"]),
        body=text[end + 5 :].strip("\n"),
    )
