# 视频编排 v1

日期：2026-12-09

状态：v1 冻结（P0）。

上位文档是 `00-overview.md`；字段、命名、向量、事务的硬规则以 `01-contracts.md` 为准，本文不重复定义。

本文只回答一件事：一条视频 raw 从入库到 task，按什么顺序做，以及 Guide / Reference / Footage 三类 subtype 分别产出什么。

---

## 0. 一句话

```
ingest（probe + 封面 + 主 meta 骨架）
→ 共享预处理（音频 / 字幕）
→ 单条 subtype 流程
→ 主 meta 定稿
→ 子 raw + 子 meta
→ own task
→ 向量
→ 索引
→ commit
```

raw 不可变；meta 只写本 raw 的主体信息；task 只做整合与证据关联。

---

## 1. 范围与边界

| 项 | 内容 |
|---|---|
| 输入 | 主 raw，`type: Video` |
| subtype | `Guide` / `Reference` / `Footage` / `other` |
| 输出 | 主 meta、子 raw + 子 meta、own task、向量、索引 |
| 不做 | 检索、entities、project task |
| 不做 | 同一 raw 多 subtype 并行或多流程拼盘 |

`other` 只完成 ingest 与封面；v1 不生成正文 meta 与 task。后续如需分析，必须作为新的 job / 新 raw 处理。

---

## 2. 不可变约束

1. 一条 raw 只有一个 subtype，在 ingest 时写定。
2. subtype 决定走哪条处理链，不在分析中途切换。
3. 同一个文件若需要另一种 subtype，按新 raw 导入；旧 raw 不重跑。
4. 旧 raw 的旧 meta、子 raw、task 不回填，不因模板或模型升级重写。
5. 主 meta 不写子 raw 的双链、截图、音频或附录。
6. task 必须等主 meta 和全部子 raw meta 完成后才能生成；生成后不可变。
7. 全局串行，不并发调模型。

---

## 3. 入口与 subtype 选择

### 3.1 单条视频

```bash
wiki run <video> --subtype Guide
wiki run <video> --subtype Reference
wiki run <video> --subtype Footage
```

不传 `--subtype` 时只允许“建议 subtype”，不能在没有确认的情况下自动进入某条分析链。

### 3.2 顺序

| subtype | 第一优先 | 后续 |
|---|---|---|
| `Guide` | 音频 + 字幕 | 证据句 → Screenshot → OCR |
| `Reference` | 画面解析 | 字幕、音频辅助 |
| `Footage` | 画面解析 | 音频辅助；字幕通常不做 |

Guide 是“讲了什么”；Reference / Footage 是“画面是什么、怎么变化、能怎么用”。

### 3.3 三种 subtype 的共同产物

- 主 raw meta
- 整轨音频子 raw（有音轨时）
- Cover 子 raw（默认）
- subtype 专属子 raw：Guide 的 Screenshot；Reference / Footage 的 KeyFrame
- 主 raw own task

子 raw 都没有 own task。

---

## 4. 共享预处理

### 4.1 probe 与封面

| 步骤 | 规则 |
|---|---|
| probe | `ffprobe` 取时长、宽高、帧率、音轨、字幕流 |
| cover | 优先内嵌 `attached_pic`；否则从 0.5s 起找首个非黑帧；再否则取首帧 |
| cover 身份 | Image 子 raw，`subtype: Cover`，`source` 指视频 |

封面没有帧信息，不写时间码，不生成独立 task。

### 4.2 来源 meta

- 能从文件名和 probe 确定的 `title`、`site`、`creater`、`creater_id` 写主 meta。
- 不确定的字段写空，不做网络反查，不阻塞 ingest。
- 主 raw 不写 `source`。

### 4.3 音频

- Guide：有音轨时落整轨 `<stem>_audio.wav`（16k 单声道供分析；正式片段保留源采样率/声道）；默认跑 Omni ASR 生成整轨转写并交叉校验字幕，不切音频片段；`guide_audio_scan=true` 时按 `03-audio.md` §13.3 切独立 Song / Music / SFX，连续 BGM 床不切。
- Reference / Footage：默认不落整轨；按 `03-audio.md` §13.4 检测 `Speech / Song / Music / SFX`，只切语义段；混合模式、语音主导或整轨音乐时保留整轨。
- 混合模式：整轨 + 检测到的片段都落；片段按 `03-audio.md` §13.5 合并，禁止一窗一个子 raw。
- 音频内容先由 Omni 识别“有什么”；30s 窗、5s overlap 只做路由，波形 / onset / 能量变化负责边界，不用 ASR 切 Song/SFX。
- 无音轨：跳过 ASR；Guide 不可用，Reference / Footage 走无声路径。

### 4.4 字幕入口

| 情况 | 字幕文件 | 身份 | task |
|---|---|---|---|
| 视频旁边有同名 `.srt` | `<stem>.srt` | Subtitle 主 raw，可关联视频 | 有，正文 = 字幕全文 |
| 视频旁边有 `_subtitle.srt` | `<stem>_subtitle.srt` | Subtitle 子 raw | 无 |
| 无字幕，Guide 跑 ASR | `<stem>_subtitle.srt` | Subtitle 子 raw | 无 |
| 单独导入 SRT | `<name>.srt` | Subtitle 主 raw | 有，正文 = 字幕全文 |

优先级：

1. `<stem>.srt` 主 raw 优先作为视频字幕源。
2. `_subtitle.srt` 不覆盖主 raw。
3. 主 raw 字幕有自己的 task；视频 task 只引用它，不复制出第二个字幕主 raw。

### 4.5 字幕生成

Guide 默认链：

```
ASR（Qwen3-ASR）
→ ForcedAligner（Qwen3-ForcedAligner-0.6B-8bit）
→ 文本校正
→ 内容分段
```

硬约束：

1. 时间戳只认 ASR / 对齐结果，不让 LLM 重写 start / end。
2. 校正只改文字、标点和断句，不总结、不增删观点。
3. 内容分段的输入是校正后的 cue 列表；输出覆盖全片、不重叠、不断档。
4. 分段结果只作为中间结构，供 Guide 生成 meta 和识别证据点。

---

## 5. Guide：以字幕为主的视频

### 5.1 主 meta

Guide 主 meta 的正文是**内容分段**，不是 SRT 的句子列表，也不是逐句摘要。

建议形态：

```markdown
## 01 开场与功能介绍 [00:00–00:36] 36s
这一段讲了什么，保留原意。

## 02 案例一 [00:36–02:10] 1m34s
……
```

规则：

1. 章节按主题和内容转折划分，时间范围来自字幕 cue 的首尾。
2. 正文只写内容，不嵌图、不写音频、不写 `[[...]]`。
3. 不把每个 SRT 句子拆成一个章节。
4. 不生成“关键帧章节”“截图章节”“音频章节”。

### 5.2 证据点识别

Guide 不是逐句配图。只有字幕里**提到了，但字幕本身没有说清**的信息点才需要 Screenshot。

典型类型：

- “点击这里”“在这个位置”这类指代
- 界面、按钮、菜单、参数面板
- 具体参数、数值、开关、选项
- 操作前 / 操作后、设置结果、效果对比
- 字幕提到但正文无法完整表达的文字或版式

判断由 LLM 扫描整体字幕完成，输出结构化证据项。规则只做预筛和校验，不替代模型判断。

### 5.2.1 “需要证据”的判定前提

一个字幕片段需要 Screenshot，当且仅当它包含一个**视觉依赖命题**：

- 指代没有在文本中闭合：如“这里”“这个按钮”“上面那个”，不知道具体对象或位置。
- 状态 / 结果只能通过画面确认：如“点完之后变成这样”“参数面板现在是这样”“前后对比很明显”。
- 文本缺少关键对象、数值、开关名或版式，离开画面无法还原。

不需要 Screenshot 的情况：

- 字幕已经完整给出对象、参数、结果，例如“把曝光调到 +0.3”。
- 只有抽象解释、观点或背景，没有视觉指代。
- 同一信息点在相邻字幕中已经由另一条证据覆盖。

2B 确认只回答“这张图是否包含该信息”，**不回答“该信息是否本来就需要截图”**。因此 2B 通过不等于 `need_evidence` 通过。

### 5.2.2 证据点识别怎么验收

1. 人工标注每条字幕的 `need_evidence`（是/否）、`evidence_span`、`expected_visual`；至少两人标注，计算 Cohen's kappa，目标 ≥ 0.7。
2. 在标注集上算 precision / recall / F1；误报（不需要却截图）和漏报（需要却没截）分开统计。
3. 做下游效用对照：同一 task 有 / 无 Screenshot，检查关键操作、界面、参数问题是否可答；不能只看模型自评。
4. 未完成这一步前，Screenshot 只能算候选，不能宣称 P2b 完成。

### 5.3 Screenshot 规则

1. 一个信息点固定 1 张 Screenshot。
2. 不按“每句一张”截；一句话包含多个独立信息点时拆成多个信息项，每项仍只 1 张。
3. 时间窗口：`[cue.start - 0.5s, cue.end + 0.5s]`，裁剪到视频范围。
4. 优先从 `cue.end` 往后找“操作结果 / 界面状态”，找不到再回退到窗口前半段。
5. 取帧后逐帧送 2B 确认：
   - 问题只回答“这张图是否包含该信息点所述的操作 / 界面 / 文字？”
   - 通过即停，不继续找同信息点的第二张。
6. 通过后，画面有文字才送 OCR / MinerU；OCR 结果写 Screenshot meta。
7. 确认 prompt 与 Reference / Footage 的 KeyFrame 不共用。
8. 截图归属按证据 cue 的中点，不按截图时间；截图时间码仍显示实际取帧时间。这样“操作结果”帧即使落在 cue.end 之后，也不会挂到下一节或附录。
9. v1 默认 `guide_screenshots=false`：Guide 做字幕分段 + 整轨音频 + Omni ASR，默认不切音频片段；`guide_audio_scan=true` 时切共享音频原语识别出的独立 Song / Music / SFX，连续 BGM 床不切；证据点判据未验收前不生成 Screenshot。代码分支保留，配置开启后才运行。

### 5.4 Guide 子 raw

| 子 raw | subtype | 内容 |
|---|---|---|
| 整轨音频 | `Speech` | 音频 meta；含 Omni ASR 转写与字幕交叉校验结果 |
| 派生子字幕 | `SRT` / `ASR` | 字幕全文，无 task |
| 证据截图 | `Screenshot` | v1 默认关闭；开启后 caption + 按需 OCR，不写人物识别 |
| 封面 | `Cover` | 独立封面文字 / 布局 meta |

子 raw 的 meta 都写 `source: "[[<video>]]"`；主 meta 不复制它们的内容。

### 5.5 Guide task

```markdown
## 01 标题 [00:00–00:36] 36s

这一段讲了什么。

![[demo_image_0002.png]] `00:00:12:08`
[[demo_audio_0001.mp3]] `00:00–00:36`
```

1. 章节来自主 meta 的内容分段。
2. 正文不插子 raw；段尾集中挂本段证据。
3. 一个子 raw 只挂一次；挂不上的进文末附录。
4. 字幕全文必须进入 task 正文，供 entities 读取。
5. v1 默认只有封面、整轨音频（含 Omni ASR）和字幕全文；Screenshot 需显式开启 `guide_screenshots` 才会出现，Song/Music/SFX 片段需显式开启 `guide_audio_scan`。

---

## 6. Reference / Footage：以画面为主的视频

### 6.1 统一结构

Reference 和 Footage 共用 video-to-prompt 的 `7-list.json.timeline`：

- `scene` 与 `transition` 交替；
- scene 是章节边界；
- 章节描述直接来自 timeline 的 scene 描述；
- 不重新用字幕切章节，不把 SRT 句子当章节。

两条链的差异只在解释重点：

- `Reference`：画面概念、镜头、转场、动效、视觉参考。
- `Footage`：场景内容、主体、动作、可用素材与画面变化。

### 6.2 主 meta

主 meta 正文以 scene 为章节，保留画面变化，不写子 raw 链接。

```markdown
## <Omni 场景描述> [00:00:00:00–00:00:01:18] 1.600s

该场景的叙述，直接来自 timeline。
```

规则：

1. 场景时间码使用 `HH:MM:SS:FF`。
2. 时长按帧率计算，显示为秒。
3. 转场作为场景之间的边界信息，不单独生成 task 章节。
4. 不在 meta 里挂 KeyFrame、音频、字幕。

### 6.3 KeyFrame 选取

当前实现每个 scene 取 1 张 KeyFrame。**这是待验证基线，不是已确认规则。**

数量规则待定：

- 短转场 / 无有效视觉内容的 scene 可以为 0。
- 普通 scene 默认 1。
- 明确包含“操作前 / 操作后”或多个独立界面状态的 scene，可以为 2。
- 最终以真实样本评测为准；未确认前不要宣称“一场景一帧”是正式规则。

#### 6.3.1 什么叫“无有效视觉内容”

转场默认不生成 KeyFrame。普通 scene 默认都要尝试抽帧和内容确认，不能因为图像参数低就直接判 0 张。

`no_content` 不是预分类，而是流程结果：一个 scene 跑完候选窗口、图像参数排序、浮动扫描和 2B 内容确认后，仍然找不到与场景内容一致的帧，才叫“无有效视觉内容”，该 scene 取 0 张。

因此只有两个结果：

- **confirmed**：找到与场景内容一致的帧，生成 1 张 KeyFrame。
- **no_content**：全部候选都未通过内容确认，0 张，不落盘。

不保留“清晰度最高但未确认”的帧，也不写 `unresolved`。技术质量指标只用于候选排序，不能单独定义 `no_content`。

技术指标基线（只用于排序和排除明显坏帧）：

| 类型 | 基线判据 |
|---|---|
| 黑屏 / 纯色 | 灰度均值 `< 8` 或 `> 247`，且标准差 `< 4` |
| 严重模糊 | Laplacian variance 与 edge density 都低于全视频候选帧的 P10 |
| 过曝 / 欠曝 | 超过 95% 像素落在 `[0,5]` 或 `[250,255]` |
| 转场 / 无稳定帧 | scene 本身是 transition，或候选窗口内找不到连续 0.2s 的稳定帧 |
| 重复 | 与相邻已选 KeyFrame 的 pHash 距离 `<= 4`，且没有新增文字/主体/状态 |

例外：如果 OCR 检出文字，或 2B 确认了界面/主体，即使图像参数偏低，也应视为 confirmed，不能判 `no_content`。

候选窗口：

| 场景时长 `d` | 候选窗口 |
|---|---|
| `d <= 0.6s` | `[0.25d, 0.75d]` |
| `d > 0.6s` | `[0.4s, d]` |

示例：

- `d=0.4s` → `0.10–0.30s`
- `d=0.6s` → `0.15–0.45s`
- `d=2.0s` → `0.40–2.00s`

处理顺序：

1. 对窗口内帧计算纯图像参数，不做语义判断。
2. 取分数前 6 个候选，按分数从高到低逐个送 2B。
3. 确认文本使用该 scene 的首段或前 4 句。
4. 2B 只回答“描述中的主要元素 / 动作 / 文字是否在画面里”；命中即停。
5. 参数候选都不通过时，按浮动步长扫窗口：
   - `step = max(6 帧, round(窗口帧数 / 6))`
   - 默认除数 6、最小步长 6 帧，均可配置。
6. 浮动扫描跳过已经确认过的帧，不重复调 2B。
7. 窗口走完仍无通过：记 `no_content`，该 scene 0 张，不落盘、不阻塞 task。

图像参数基线：

- `sharpness`：Laplacian 方差
- `edge_density`：Sobel 边缘密度
- `contrast`：灰度标准差
- `exposure`：过曝 / 欠曝像素占比

四项先在场景窗口内标准化，再等权合成分数；具体权重等测试后调整。

### 6.4 子 raw 与 task

Reference / Footage 的子 raw 至少包括：

- 按需音频片段：`Speech / Song / Music / SFX`；默认不落整轨，整轨例外与语义段合并见 `03-audio.md` §13.4 / §13.5
- 每个 scene 的 `KeyFrame`：Image；当前实现为 1 scene = 1 张，数量规则待验证
- 封面：`Cover`
- 有语音且需要时：`_subtitle.srt`

task 章节不使用 `## NN 标题`，而是：

```markdown
## <Omni 场景描述> [00:00:00:00–00:00:01:18] 1.600s

该场景的叙述，直接来自 meta。

![[demo_image_0002.png]] `00:00:00:12`
[[demo_audio_0001.mp3]] `00:00:00–00:00:01`
```

1. 标题就是 scene 描述 + 时间范围 + 时长。
2. 正文直接来自 meta，不重新写一遍。
3. 子 raw 链接直接挂在正文后，不加“证据：”标签。
4. 一个 scene 只挂属于自己的 KeyFrame / 音频段。

---

## 7. 图像子 raw 的统一规则

| subtype | 来源 | 时间码 | meta |
|---|---|---|---|
| `Cover` | ingest 封面 | 空 | `## 封面文字与布局` + OCR/版面；无 task |
| `Screenshot` | Guide 证据点 | `HH:MM:SS:FF` | caption + 按需 OCR；不做人物识别 |
| `KeyFrame` | Reference / Footage scene | `HH:MM:SS:FF` | caption + 按需 OCR；不做人物识别 |

`Cover` 没有帧信息，不能沿用截图窗口；使用独立封面 prompt，主动查找文字与布局。默认 2B，是否使用 35B 待评测。

Screenshot 与 KeyFrame 只共用底层工具：ffmpeg 精确取帧、图像参数打分、pHash 去重、子 raw meta 写出；确认 prompt 与判定标准各自独立。

---

## 8. task 生成

### 8.1 前置条件

task 只能在一个条件下生成：

```
主 raw meta 完成
+ 全部子 raw 已落盘
+ 全部子 raw meta 完成
```

任何子 raw 的 meta 未完成，task 不生成，也不写入半成品。

### 8.2 不可变

- task 一次性生成后不可变。
- 模板、模型、prompt 升级只影响新 raw 的新 task。
- 旧 raw 不重跑、不回填、不生成“同一 raw 的新 task 版本”。

### 8.3 统一外层

所有 own task 共用 frontmatter 与证据规则：

- 文首封面
- 正文按 subtype 模板生成
- 子 raw 只挂一次
- 图像证据格式 `![[file]] \`HH:MM:SS:FF\``
- 音频证据格式 `[[file]] \`start–end\``

正文模板见 `06-task-templates.md`。

---

## 9. 模型角色

| 角色 | 用途 | 当前实例 |
|---|---|---|
| `asr` | 语音转字幕 | Qwen3-ASR |
| `aligner` | 字幕时间对齐 | Qwen3-ForcedAligner-0.6B-8bit |
| `text` | 字幕校正、分段、meta 归纳、task 拼装 | 主文本模型 |
| `vision` | Screenshot / KeyFrame 画面确认 | 2B / image-to-prompt-lite |
| `vision_static` | 普通图片 / Characters | Qwen3.5-2B |
| `ocr` | 截图、封面、文档文字 | MinerU 4.x |
| `embedding` | raw / 子 raw / task 向量 | 1024 维 |

模型名和地址只来自配置，不写死在代码里。

---

## 10. 缓存与失败

### 10.1 缓存键

| 缓存 | 键 |
|---|---|
| probe | `raw_hash` |
| 取帧 | `raw_hash + timecode + strategy_version` |
| 模型输出 | `sha256(model + prompt_version + input_hash)` |
| 向量 | `sha256(model + dimensions + input_hash)` |

换模型、换 prompt、换取帧策略只让对应缓存失效。

### 10.2 失败边界

- 模型不可达：暂停队列，不跳过、不静默降级。
- OCR 失败：Screenshot / Cover 的 OCR 可留空，但记录错误。
- KeyFrame 全部候选未通过：记 `no_content`，0 张，不保留未确认帧，不阻塞 task。
- 子 raw meta 失败：task 不生成。
- 任一步失败：staging 保留，可恢复；不提交半成品。

---

## 11. 验收

### 11.1 Guide

- 1 条真实教程视频。
- 主 meta 有内容章节，章节时间连续。
- meta 内没有 `[[...]]`。
- Screenshot 只出现在信息点不足处，不逐句配图。
- 每个信息点最多 1 张 Screenshot。
- Screenshot 有 caption、按需 OCR、时间码。
- task 双链可解析，字幕全文存在。

### 11.2 Reference / Footage

- 1 条 Reference、1 条 Footage。
- 主 meta 以 timeline scene 为唯一章节结构。
- 每个 scene 只取 1 张 KeyFrame。
- KeyFrame 可定位到场景和帧时间码。
- task 标题为 scene 描述 + `HH:MM:SS:FF` 范围 + 时长。
- meta 不出现 KeyFrame / 音频链接。

### 11.3 共用

- Cover 只产 meta，不生成 task。
- 旧 raw 的旧 task 不受新模板影响。
- 全部向量显式 1024 维。
- 子 raw 的 `source` 都指父 raw。

---

## 12. 延后验证

以下项目不影响 v1 契约，按顺序在 P2 实装后测试：

1. KeyFrame 四项图像参数的单项 / 组合 / 权重。
2. 2B 对 KeyFrame 候选的通过率与误判。
3. Guide 证据点触发 prompt 的误报与漏报。
4. Cover 默认 2B 与 35B 的文字 / 布局识别对比。
