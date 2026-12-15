# 视频实现映射 v1

日期：2026-12-10

状态：P1/P2 已接入，作为 P3 前的实现对照。

---

## 1. 已存在

| 目标 | 现有代码 | 结论 |
|---|---|---|
| 视频入口 | `src/wiki_pipeline/pipeline.py:run_video` | 保留入口，内部拆成 ingest / analyze / commit |
| probe | `src/wiki_pipeline/probe.py` | 保留 |
| sidecar 检测 | `pipeline.ingest_video` | 已移入 ingest |
| subtype 推断 | `src/wiki_pipeline/subtype.py` | 只作为建议；显式 subtype 优先 |
| 字幕解析 / 分段 | `extract/sections.py` | 保留；Guide 继续复用 |
| 通用抽帧 | `extract/keyframe.py` + `extract/video.py` | Guide 走证据点 Screenshot；Reference/Footage 走 scene KeyFrame；旧 `keyframe_times` 只给 `other` 兜底 |
| 事务提交 | `txn.py:commit_bundle` | 扩展为多 raw 文件，保留现有单文件兼容 |
| 索引 | `index.py` | 保留 |
| 向量写入 | `commit_bundle.vectors` | 保留；embedding provider 显式传 `dimensions` |

---

## 2. 必须替换

| 目标 | 现有问题 | P1/P2 动作 |
|---|---|---|
| `build_meta` | 给主 raw 写了 `source`，且写 `fps` | P1 删除主 raw `source`，字段按 `01-contracts.md` |
| `meta_schema` | 只支持 Video | P1 扩到 Audio / Image / Document / Subtitle |
| `run_video` | ingest、分析、task、commit 混在一个函数 | P1 拆成 `ingest` + `analyze` + `commit` |
| `extract_video` | Guide / Reference / Footage 共用一个通用抽帧 | P2 已按 subtype 分叉：Guide 走字幕内容分段 + 证据点截图；Reference/Footage 走 timeline + 场景 KeyFrame |
| `render_body` | meta 和 task 共用，且 meta 会带音频/关键帧 | P1 分开 `render_meta_body` / `render_task_body` |
| task ID | 使用 `task-000001` 计数器 | P1 改为文件名哈希 `task-<12位>` |
| 子 raw | 没有统一模型，未提交 | P1 已定义 `SubRawSpec` 并接入 `commit_analysis`（多 raw + 子 meta + 向量 + 索引）；P2 生成 Screenshot / KeyFrame |
| 图片 OCR | `providers.vision.ocr` 与 caption 同一客户端 | 暂保留；P3 接 MinerU，Screenshot / Cover 先走 vision |
| Cover | 仍按普通帧处理 | P2 已使用独立 Cover 流程 |

---

## 3. P1 最小闭环

```
Job(Video, subtype)
→ ingest：复制 raw + sidecar、probe、meta 骨架
→ analyze：extract + meta 正文 + task + 向量
→ commit：raw / meta / task / vectors / index
```

验收：

1. Guide 一条视频能跑通。
2. 主 meta 不出现 `source`，不出现 task_id。
3. task ID 稳定，rerun 同一文件名得到同一 ID。
4. `commit_bundle` 能一次提交主 raw 和后续子 raw。（已完成，见 `tests/test_commit_subraws.py`）
5. `Document` / `Image` / `Audio` handler 已注册但只需给出明确的未实现错误。

---

## 4. P2 再补

1. Guide Screenshot 规则和 2B 确认。
2. Reference / Footage 的 video-to-prompt timeline 与 KeyFrame。（已接入）
3. Cover / Screenshot / KeyFrame 子 raw meta。（已接入；Subtitle 待定）
4. meta 先完成、子 raw 后完成、task 最后生成的三段顺序。（已接入）

---

## 5. Reference / Footage 运行配置

`providers.yaml` 增加可选段；没有这个段时，Guide 不受影响，Reference / Footage 会明确报错要求配置。

```yaml
video_to_prompt:
  python: /Users/zyaire/MediaCrawler/.venv/bin/python
  script: /Users/zyaire/Tools/Skill/video-to-prompt-261209-16/scripts/analyze.py
  timeout_sec: 3600
```

运行时：

```bash
wiki run <video> --type Video --subtype Reference
wiki run <video> --type Video --subtype Footage
```
