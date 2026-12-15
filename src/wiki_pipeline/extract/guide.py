import json

from wiki_pipeline.extract.sections import Cue, Section, merge_sections

PROMPT = """你是视频教程的内容分段器。下面是带编号的字幕。

要求：
1. 按主题和内容转折分段，不要按字幕句子分段。
2. 每段写一个短标题，并把该段字幕整理成一段通顺正文；保留原意，不增删事实。
3. 时间范围只能用给定的字幕编号，不能编造。
4. 分段必须从第 1 条到最后一条，连续、不重叠、不断档。
5. 只输出 JSON，不要解释：{{"sections":[{{"title":"...","start":1,"end":4,"text":"..."}}]}}

字幕：
{cues}
"""


def _parse(text: str) -> list[dict]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        stripped = stripped.removeprefix("json").strip()
    data = json.loads(stripped)
    sections = data["sections"]
    if not isinstance(sections, list) or not sections:
        raise ValueError("no sections")
    return sections


def segment_cues(cues: list[Cue], llm) -> list[Section]:
    if not cues:
        return []
    fallback = merge_sections(cues)
    if llm is None:
        return fallback

    payload = "\n".join(
        f"[{index}] {cue.start:.3f}-{cue.end:.3f} {cue.text}"
        for index, cue in enumerate(cues, start=1)
    )
    try:
        rows = _parse(llm.complete(PROMPT.format(cues=payload)))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return fallback

    sections = []
    expected = 1
    for row in rows:
        start = int(row["start"])
        end = int(row["end"])
        title = str(row.get("title") or "").strip()
        text = str(row.get("text") or "").strip()
        if not title or not text or start != expected or end < start or end > len(cues):
            return fallback
        sections.append(
            Section(
                heading=title,
                start=cues[start - 1].start,
                end=cues[end - 1].end,
                text=text,
            )
        )
        expected = end + 1
    if expected != len(cues) + 1:
        return fallback
    return sections
