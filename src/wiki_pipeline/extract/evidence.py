import json
from dataclasses import dataclass

from wiki_pipeline.extract.sections import Cue

PROMPT = """你是视频教程的证据点识别器。下面是一条教程视频的完整字幕。

只找出“字幕提到了，但字幕本身没有说清”的信息点，例如：
- “点击这里”“在这个位置”等指代
- 界面、按钮、菜单、参数面板
- 具体参数、数值、开关、选项
- 操作前 / 操作后、设置结果、效果对比
- 字幕提到但需要看画面才能确认的文字或版式

不要给每句话配图；字幕已经说清楚的内容不要输出。
每行字幕只能用它的编号定位。最多输出 8 条。
只输出 JSON，不要解释：
{{"evidence":[{{"cue":12,"query":"需要从画面确认什么","note":"证据句原文"}}]}}

字幕：
{cues}
"""


@dataclass(frozen=True)
class Evidence:
    cue_index: int
    query: str
    note: str


def _parse(text: str) -> list[dict]:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        stripped = stripped.removeprefix("json").strip()
    return json.loads(stripped)["evidence"]


def detect_evidence(cues: list[Cue], llm, limit: int = 8) -> list[Evidence]:
    if not cues or llm is None:
        return []
    payload = "\n".join(
        f"[{index}] {cue.text}" for index, cue in enumerate(cues, start=1)
    )
    try:
        rows = _parse(llm.complete(PROMPT.format(cues=payload)))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return []

    evidence = []
    seen = set()
    for row in rows:
        try:
            cue_index = int(row["cue"])
        except (KeyError, TypeError, ValueError):
            continue
        query = str(row.get("query") or "").strip()
        note = str(row.get("note") or "").strip()
        if not query or cue_index < 1 or cue_index > len(cues):
            continue
        key = (cue_index, query)
        if key in seen:
            continue
        seen.add(key)
        evidence.append(Evidence(cue_index, query, note))
        if len(evidence) >= limit:
            break
    return sorted(evidence, key=lambda item: item.cue_index)
