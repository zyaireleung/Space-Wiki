# 解析契约 v1

日期：2026-12-09

状态：v1 冻结（P0）。

本文件定义所有 raw / meta / task 共用的硬契约。上层模块只能遵守，不能各自发明字段。

---

## 1. 目录与命名

```
wiki/
  raw/<name>.<ext>
  meta/<name>_meta.md
  task/<name>_task.md
  index/{sources_index.md,tasks_index.md,sources.json,tasks.json}
  .vectors.json
  _state/
    counters.json
    manifest.jsonl
    journal/<run_id>.json
    staging/<run_id>/
```

### 1.1 主 raw

- 文件名就是 ID，不另建 ID。
- 入库时重名：`demo.mp4` 已存在 → `demo_2.mp4`，再冲突 → `demo_3.mp4`。
- 后续所有派生名都基于最终 stem（`demo_2`），不基于原始名。

`<stem>` 的定义：主 raw 文件名去掉扩展名后的部分。`demo.mp4` 的 stem 是 `demo`；重名处理后 `demo_2.mp4` 的 stem 是 `demo_2`。

### 1.2 子 raw

| 类型 | 命名 |
|---|---|
| 整体音频 | `<stem>_audio.wav` |
| 音频段 | `<stem>_audio_<kind>_NNNN.<ext>` |
| 主字幕 | `<stem>.srt`，保持原文件名，不加 `_subtitle` |
| 派生子字幕 | `<stem>_subtitle.srt` |
| 图像 | `<stem>_image_NNNN.<ext>` |

`NNNN` 按落盘顺序全局递增，从 `0001` 开始；封面先落盘就是 `0001`。
图像类型只看 meta 的 `subtype`，不看文件名。

音频候选段（未验证）不是子 raw，不分配 `NNNN`；只有通过验证的候选才在晋级时分配正式编号并进入 analysis 事务。失败候选留在 `_state/staging/<run_id>/audio_candidates/`，不写 `raw/`、`meta/`、`index/`。

Subtitle 主 raw 有 own task；`<stem>_subtitle.srt` 是子 raw，没有 task。两者同时存在时，主 raw 是字幕源，子 raw 不覆盖主 raw。

### 1.3 meta / task

- 主 raw meta：`meta/<stem>_meta.md`
- 子 raw meta：`meta/<子 raw 文件名去扩展名>_meta.md`
- own task：`task/<stem>_task.md`，只属于主 raw
- project task：`task/<project>_task.md`

只有主 raw 有 own task；子 raw 没有 task。project task 人工创建，可以引用多个主 raw。

---

## 2. frontmatter 固定键

```yaml
---
title:
type:
subtype:
tags: []
related: []
meta: []
created:
updated:
# source 只在子 raw / task / project task 中出现
---
```

| 键 | 规则 |
|---|---|
| `title` | 文件名去掉扩展名；不手写花名 |
| `type` | 见 §3 |
| `subtype` | 见 §3；允许为空 |
| `tags` | 字符串数组；只用固定词表 |
| `source` | 主 raw 不写这个键；唯一例外是 Subtitle 主 raw 可选关联视频；子 raw 指父 raw；own task 指主 raw；project task 指多条 raw |
| `related` | 兄弟/派生链；task 的 `related` 留给 entities |
| `meta` | 字符串数组，每项 `"key: value"` |
| `created` | ISO 时间，首次落盘 |
| `updated` | ISO 时间，内容变化时更新 |

主 raw 不是写 `source:` 空值，而是完全不写 `source` 键。Subtitle 主 raw 是唯一例外：可用 `source: "[[<video>]]"` 关联同名视频。

格式：

- 单值写 `source: "[[demo.mp4]]"`。
- 多值写 block list。
- 含 `:`、`#`、引号的标题和标签必须能被 `yaml.safe_load` 原样读回。

---

## 3. type 与 subtype

### 3.1 raw / meta

| type | subtype |
|---|---|
| `Video` | `Guide` / `Reference` / `Footage` / `other` |
| `Audio` | `Speech` / `Song` / `Music` / `SFX` |
| `Image` | 主图片：空 / `Characters`；子图片：`Cover` / `Screenshot` / `KeyFrame` |
| `Document` | `PDF` / `DOC` / `DOCX` / `PPT` / `PPTX` / `XLS` / `XLSX` / `RTF` / `ODT` / `ODS` / `ODP` / `CSV` / `TSV` / `MD` |
| `Subtitle` | `SRT` / `ASR` |

### 3.2 task

| type | subtype |
|---|---|
| `Video` | 与源 raw 一致 |
| `Audio` | 与源 raw 一致 |
| `Image` | 与源 raw 一致 |
| `Document` | 与源 raw 一致 |
| `Subtitle` | 与源 raw 一致 |
| `Project` | 空 |

### 3.3 subtype 语义

- 主 raw：subtype 表示它走哪条处理链。
- 子 raw：subtype 表示它自己的处理类型，不是父 raw 的流程。
- 子 raw 的流程顺着 `source` 回到父 raw，再看父 raw 的 subtype / tags。
- subtype 一次写定，不升级、不因复用改变。
- `Characters` 只用于主图片；`Cover` / `Screenshot` / `KeyFrame` 只用于子图片。
- `Screenshot` 只由 Guide 产生；`KeyFrame` 只由 Reference / Footage 产生。

---

## 4. source / related

| 文档 | `source` |
|---|---|
| 主 raw meta | 不写 `source` 键 |
| Subtitle 主 raw meta | 可选 `[[<同名视频>]]`；单独导入时省略 |
| 子 raw meta | `[[<父 raw 文件名>]]` |
| own task | `[[<主 raw 文件名>]]` |
| project task | 多条 raw，block list |

`related` 只放兄弟关系或派生链补充，不替代 `source`。

- 同一个主 raw 派生出的 audio 和 subtitle 互为兄弟：两边都写对方的 `related`，`source` 都指主 raw。
- task 的 `related` 留给 entities，解析前保持空数组。

---

## 5. meta 字段

### 5.1 四来源键

```text
url / site / creater / creater_id
```

- 所有 meta（主 raw、子 raw、task、project task）都必须有这四个键。主 raw 和 task 填真实值或空；子 raw 本来就没有这些信息，一律为空。
- `creater` 是作者名，`creater_id` 是平台 ID；拼写保留 `creater`，不改。

### 5.1.1 site 映射

`site` 不从文件名猜，按 `url` 的 hostname 生成：

| 域名后缀 | site |
|---|---|
| `douyin.com` | `douyin` |
| `xiaohongshu.com`、`xhslink.com` | `xiaohongshu` |
| `weibo.com`、`weibo.cn` | `weibo` |
| `kuaishou.com` | `kuaishou` |
| `zhihu.com` | `zhihu` |
| `bilibili.com`、`b23.tv` | `bilibili` |
| `youtube.com`、`youtu.be` | `youtube` |
| `x.com`、`twitter.com` | `x` |
| `instagram.com` | `ig` |
| `tiktok.com` | `tiktok` |

规则：

1. 取 URL 的 hostname，按后缀匹配；`www.`、`v.`、`m.` 这类子域不影响。
2. 多个规则同时命中时取最长后缀。
3. 不在表内或 URL 为空 → `site` 写空。
4. 其余站点后续补表，不在代码里散落判断。

### 5.2 通用禁则

- `meta` 里不允许出现 `task_id`；`task_id` 只在 task。
- 文档没有独立 ID；文件名就是 ID。
- 所有向量必须显式 1024 维，不能吃服务端默认值。
- 空值写 `"key: "`，不省略键（四来源键适用）。

---

## 6. 各类型 schema

所有 meta（主 raw、子 raw、task、project task）都带 `url / site / creater / creater_id` 四键，值可为空；下面不再重复列。

这里的“可选”只有一个意思：允许不写这个键，不是留空占位，也不是“以后可能填”。说不清什么时候会填的字段直接删掉，不进 schema。

### 6.1 Video meta

| 类别 | 字段 |
|---|---|
| 必填 | `duration_sec`、`width`、`height`、`vector_id` |

分辨率统一写 `width` / `height`，不写 `resolution`。

### 6.2 Audio meta

| 类别 | 字段 |
|---|---|
| 必填 | `duration_sec`、`vector_id` |

### 6.3 Image meta

| 类别 | 字段 |
|---|---|
| 必填 | `width`、`height`、`vector_id` |

- 主图片：`subtype` 为空或 `Characters`，不写 `source` 键；`timestamp` 写空值。
- 子图片：`subtype` ∈ `Cover / Screenshot / KeyFrame`，`source` 指父 raw。
- `timestamp` 用 `HH:MM:SS:FF`；`Screenshot` / `KeyFrame` 必填，主图片 / `Characters` / `Cover` 写空值。
- 图像描述和 OCR 写在 meta 正文，不放进 frontmatter 的 `meta`。
- 主图片 subtype 为空：caption + 有文字才 OCR；不做人物识别。
- 主图片 subtype `Characters`：caption + 有文字才 OCR + 人物识别支线。
- `Screenshot` / `KeyFrame`：caption + 有文字才 OCR；不做人物识别。
- `Cover`：只产 meta，不生成 task；正文固定为 `## 封面文字与布局` + OCR/版面结果，不写普通 `## 图像描述`。

### 6.4 Document meta

| 类别 | 字段 |
|---|---|
| 必填 | `parser`、`chars`、`vector_id` |

### 6.5 Subtitle meta

| 类别 | 字段 |
|---|---|
| 必填 | `duration_sec`、`vector_id` |

### 6.6 Task meta

只用于主 raw 的 own task；子 raw 没有 task。

| 类别 | 字段 |
|---|---|
| 必填 | `task_id`、`vector_id` |

ID 规则：

- `task_id` 不等于 `title`，也不截取文件名：文件名可能很长，不能拿来做向量映射的键。
- `task_id`：`task-` + `sha256(task 文件名去掉扩展名)` 前 12 位，例如 `demo_task` → `task-ec533be6e786`。固定 17 个字符，与文件名长度无关。
- `vector_id`：`vec-` + `task_id`，例如 `vec-task-ec533be6e786`。
- 不设序号，不依赖创建顺序，不需要计数器状态；失败重试不会换号。
- task 不重跑：旧 raw 的 task 生成后不可变，不因模板、模型或 prompt 升级回填。
- 碰撞处理：落盘前查索引，若 ID 已存在，说明文件名重复，按既有重名规则先改名，不静默覆盖。
- raw 的 `vector_id` 是 `vec-raw-` + raw 内容 sha256 前 12 位，不随流程变化。
- 检索时用 `vector_id` 反查 `.vectors.json` 的 `owner` 字段拿到文件，不靠文件名反推。

### 6.7 Project task meta

| 类别 | 字段 |
|---|---|
| 必填 | `task_id`、`vector_id` |

`subtype` 必须为空；project 不是处理流程。

### 6.8 meta 正文

frontmatter 只放元信息；这条 raw 的主体信息写在正文。

| raw 类型 | 正文写什么 |
|---|---|
| Video / Guide | 字幕分段，以内容为主 |
| Video / Reference / Footage | 以 video-to-prompt 的 timeline 为唯一结构，写画面内容与场景变化 |
| Audio | ASR 结果；歌曲、纯音乐、音效的说明 |
| Subtitle | 字幕全文 |
| Image | 普通图 / Characters / Screenshot / KeyFrame：图像描述 + 按需 OCR；Cover：封面文字与布局 |
| Document | 原文 |

子 raw 的正文写它自己的内容，不复述父 raw。
视频主 meta 不写 image、audio 的信息；截图、关键帧、封面、音频都在各自子 raw 的 meta 里。

---

## 7. task 正文契约

task 只属于主 raw；子 raw 不生成 task。

详细模板见 `06-task-templates.md`，这里只定不变量：

1. task 在主 raw meta + 全部子 raw meta 完成后一次性生成；生成后不可变，不回填旧 raw。
2. 视频 task 文首是封面：`![[<stem>_image_0001.<ext>]]`。
3. Guide 章节标题：`## NN 标题 [MM:SS–MM:SS] 时长`。
4. Reference / Footage 章节标题：`## <Omni 场景描述> [HH:MM:SS:FF–HH:MM:SS:FF] 1.600s`，正文直接来自 meta。
5. 正文段落不插子 raw；一段写完，空行，再列本段证据。
6. 图像证据：`![[<file>]] \`HH:MM:SS:FF\``；音频证据：`[[<file>]] \`start–end\``。
7. 一个子 raw 只挂一次；挂不上的进文末附录。
8. Subtitle task 正文固定为 `## 字幕全文` + 完整字幕，不按内容分段、不摘要。
9. Document task 正文就是原文，不套视频模板。
10. Audio task：Speech 用内容章节；Song 用歌词正文且不写时间戳；Music / SFX 用 Omni 描述平铺。
11. Image task：`## 图像描述`；`Characters` 增加 `## 人物识别`；有文字才增加 `## OCR`；Cover 用 `## 封面文字与布局`。
12. task 向量基于整篇 task 正文生成。

---

## 8. 向量与索引

### 8.1 `.vectors.json`

```json
{
  "version": 1,
  "records": [
    {
      "vector_id": "vec-raw-ab12cd34ef56",
      "layer": "raw",
      "owner": "demo.mp4",
      "model": "WeMM-Embedding-2B-MLX-4bit",
      "dim": 1024,
      "source_hash": "sha256:...",
      "created": "2026-11-20T10:00:00"
    }
  ]
}
```

| 字段 | 规则 |
|---|---|
| `vector_id` | raw：`vec-raw-<12 位哈希>`；task：`vec-task-<task_id 哈希>` |
| `layer` | `raw` 或 `task` |
| `owner` | raw 文件名或 task 文件名 |
| `model` | 生成该向量的模型名 |
| `dim` | 固定 `1024` |
| `source_hash` | 输入内容哈希；换模型或换内容时失效 |

### 8.2 索引

四个文件必须同时生成：

- `index/sources_index.md`
- `index/tasks_index.md`
- `index/sources.json`
- `index/tasks.json`

索引只记录指针，不复制正文。

---

## 9. 事务与 ID

### 9.1 事务

| 事务 | 内容 | 失败处理 |
|---|---|---|
| ingest | raw、probe、封面、基础 meta | 回滚 staging，不产生半成品 |
| analysis | 子 raw、子 meta、主 meta 定稿、task、向量、索引 | 整体回滚，不提交 |

音频候选的 `routed / refined / parsed / verified` 都在 staging 内完成；只有 `promoted` 候选才并入 analysis 事务。候选失败不产生正式子 raw，也不占用编号。

### 9.2 提交顺序

```
raw 文件
→ 子 raw
→ meta
→ task
→ .vectors.json
→ index
→ manifest / journal
```

### 9.3 ID

- `task_id` 是短哈希，与 `title`、文件名长度、创建顺序都无关，见 6.6；没有计数器。
- `vector_id` 由 `task_id` 派生：`vec-` + `task_id`；raw 则是 `vec-raw-` + 内容哈希。
- raw 的 `vector_id` 是 `vec-raw-` + 内容 sha256 前 12 位。
- 索引失败也走同一事务，不允许只提交一半。

---

## 10. 校验

以下任一失败即拒绝落盘：

1. type / subtype 不在枚举内。
2. meta 缺少必填字段。
3. 主 raw 或 task 缺少四来源键。
4. `meta` 出现 `task_id`。
5. 向量维度不是 1024。
6. 文件名冲突且未按 `_2` 规则处理。
7. YAML 渲染后无法被 `yaml.safe_load` 原样读回。
8. 主 raw 出现 `source` 键，且不是 Subtitle 主 raw。
9. 子 raw 没有 `source`，或 own task 的 `source` 不指向主 raw。
10. 主图片 subtype 不在 `"" / Characters`，或子图片 subtype 不在 `Cover / Screenshot / KeyFrame`。
11. `Screenshot` / `KeyFrame` 缺 `timestamp`；`Cover` 填写了非空 `timestamp`。
12. Subtitle 子 raw 生成 own task，或 task 在子 raw meta 未完成前生成。

---

## 11. 示例

### 11.1 主视频 meta

```yaml
---
title: demo
type: Video
subtype: Guide
tags: []
related: []
meta:
  - "duration_sec: 327"
  - "width: 1920"
  - "height: 1080"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
  - "vector_id: vec-raw-ab12cd34ef56"
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.2 子图片 meta

```yaml
---
title: demo_image_0002
type: Image
subtype: Screenshot
tags: []
source: "[[demo.mp4]]"
related: []
meta:
  - "width: 1920"
  - "height: 1080"
  - "timestamp: 00:00:14:12"
  - "vector_id: vec-raw-9f8e7d6c5b4a"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.3 视频 task

```yaml
---
title: demo_task
type: Video
subtype: Guide
tags: []
source: "[[demo.mp4]]"
related: []
meta:
  - "task_id: task-ec533be6e786"
  - "vector_id: vec-task-ec533be6e786"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.4 project task

```yaml
---
title: my_project_task
type: Project
subtype:
tags: []
source:
  - "[[demo.mp4]]"
  - "[[demo2.mp4]]"
related: []
meta:
  - "task_id: task-8d5b071af287"
  - "vector_id: vec-task-8d5b071af287"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.5 主图片 meta

```yaml
---
title: poster
type: Image
subtype:
tags: []
related: []
meta:
  - "timestamp: "
  - "width: 1440"
  - "height: 2560"
  - "vector_id: vec-raw-7c6d5e4f3a2b"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.6 子音频 meta

```yaml
---
title: demo_audio
type: Audio
subtype: Speech
tags: []
source: "[[demo.mp4]]"
related:
  - "[[demo_subtitle.srt]]"
meta:
  - "duration_sec: 327"
  - "vector_id: vec-raw-1a2b3c4d5e6f"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```

### 11.7 子字幕 meta

```yaml
---
title: demo_subtitle
type: Subtitle
subtype: SRT
tags: []
source: "[[demo.mp4]]"
related:
  - "[[demo_audio.wav]]"
meta:
  - "duration_sec: 327"
  - "vector_id: vec-raw-8b7a6c5d4e3f"
  - "url: "
  - "site: "
  - "creater: "
  - "creater_id: "
created: 2026-11-20T10:00
updated: 2026-11-20T10:00
---
```
