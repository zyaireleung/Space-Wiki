from wiki_pipeline.probe import VideoProbe

GUIDE_WORDS = (
    "教程",
    "教学",
    "保姆级",
    "入门",
    "手把手",
    "拆解",
    "技巧",
    "评测",
    "指南",
    "零基础",
    "全流程",
    "怎么",
    "如何",
)
REFERENCE_WORDS = ("展示", "案例", "效果", "作品", "仿拍", "参考", "混剪", "合集", "广告")
FOOTAGE_WORDS = ("素材", "空镜", "片段", "纯剪")
OTHER_WORDS = ("观点", "资讯", "新闻", "趋势", "机会")


def infer_video_subtype(title: str, probe: VideoProbe) -> str:
    if any(word in title for word in GUIDE_WORDS):
        return "Guide"
    if any(word in title for word in REFERENCE_WORDS):
        return "Reference"
    if any(word in title for word in FOOTAGE_WORDS):
        return "Footage"
    if any(word in title for word in OTHER_WORDS):
        return "other"
    return "other"
