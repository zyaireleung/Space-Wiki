import json
from pathlib import Path

from wiki_pipeline.frontmatter import MetaDoc, TaskDoc, read_meta


def _collect(directory: Path) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    if not directory.exists():
        return rows
    for path in sorted(directory.glob("*.md")):
        doc = read_meta(path)
        rows[path.name] = {
            "file": path.name,
            "title": doc.title,
            "type": doc.type,
            "subtype": doc.subtype or "",
        }
    return rows


def _add(rows: dict[str, dict], doc: MetaDoc | TaskDoc | None) -> None:
    if doc is None:
        return
    name = f"{doc.title}.md"
    rows[name] = {
        "file": name,
        "title": doc.title,
        "type": doc.type,
        "subtype": doc.subtype or "",
    }


def _markdown(heading: str, rows: dict[str, dict]) -> str:
    lines = [f"# {heading}", "", "| file | title | type | subtype |", "|---|---|---|---|"]
    for name in sorted(rows):
        row = rows[name]
        lines.append(
            f"| {row['file']} | {row['title']} | {row['type']} | {row['subtype']} |"
        )
    return "\n".join(lines) + "\n"


def _json(rows: dict[str, dict]) -> str:
    return json.dumps([rows[name] for name in sorted(rows)], ensure_ascii=False, indent=2)


def render_indexes(
    root: Path,
    extra_meta: MetaDoc | None,
    extra_task: TaskDoc | None,
    extra_metas: list[MetaDoc] | None = None,
) -> list[tuple[Path, str]]:
    sources = _collect(root / "meta")
    tasks = _collect(root / "task")
    _add(sources, extra_meta)
    for meta in extra_metas or []:
        _add(sources, meta)
    _add(tasks, extra_task)

    index_dir = root / "index"
    return [
        (index_dir / "sources_index.md", _markdown("Sources", sources)),
        (index_dir / "tasks_index.md", _markdown("Tasks", tasks)),
        (index_dir / "sources.json", _json(sources)),
        (index_dir / "tasks.json", _json(tasks)),
    ]
