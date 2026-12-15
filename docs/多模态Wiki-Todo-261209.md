# 多模态 Wiki 解析阶段计划（到 task 为止）

日期：2026-12-09
状态：v1 已冻结（2026-12-09）；P0/P1 完成；P2 视频画面/字幕链主干已接入；P2 音频范围、Omni 调用、六种能力、候选闭环、Video 三类音频流程（`03-audio.md` §13）已定稿；P2b 证据点判据未验收，Guide v1 关闭 Screenshot 但保留音频片段；音频实现未完成，P2 整体未完成；P5 Audio 待实现
范围：主 raw（Video / Audio / Image / Document / Subtitle）→ meta / task / 子 raw / 向量
不做：检索、entities、project task

## 0. 已确认的口径

1. **Video 先做，先把 Guide / Reference / Footage 三个 subtype 全部梳理完成。**
   - Document、Image、Audio 后续复用 Video 阶段产出的字幕、音频、图片、任务组装原语。
   - Video 内部按 subtype 决定顺序，不是所有视频都走同一条链。
2. **后续主 raw 的建议顺序：Document → Image → Audio。**
   - 这是 Video 完成后的顺序，不是当前第一批。
3. **向量本期生成并验收；索引仍写，但不做检索验收。**
4. **Image subtype 收敛为五种：空、Characters、KeyFrame、Cover、Screenshot。**
   - 空：无特殊处理。
   - Characters：主图片人物识别支线。
   - KeyFrame：视频派生关键帧。
   - Screenshot：Guide 派生的证据截图，使用内容/文字确认流程。
   - Cover：无帧信息的封面元信息产物，使用独立封面识别流程，重点识别文字与布局。
5. **字幕主 raw 与子 raw 用文件名区分。**
   - `<name>.srt`：主 raw，可有自己的 task；`source` 可关联视频。
   - `<stem>_subtitle.srt`：视频派生子 raw，无 task。
6. **视频 KeyFrame 的选取规则已定：不以场景起点为准，按稳定窗口 + 图像参数 + 2B 确认。** 图像参数选型待测试。

## 1. 为什么 Video 先做

Video 是唯一同时经过字幕、音频、图片、任务组装和两个事务的类别。先把 Guide / Reference / Footage 跑通，等于把后续所有分支要复用的原语和接口都定义出来：

- Guide：ASR + ForcedAligner → 字幕 → 证据画面 → MinerU/OCR。
- Reference / Footage：video-to-prompt → 画面时间线 → KeyFrame → 字幕/音频辅助。
- 后续 Document / Image / Audio 主要变成“一个 handler + 一个 task 模板”，不再重新定义主干。

## 2. 目标结构

```text
raw
 └─ ingest 事务：raw 副本 + probe + 封面 + 主 meta 骨架
      └─ 按 type 分发
           Video    ├─ Guide：音频/字幕优先 → 证据画面 → MinerU/OCR
                    └─ Reference/Footage：画面解析优先 → 时间线 → 字幕/音频辅助
           Document → PDF / Office / CSV / MD → 原文 → meta/task
           Image    → subtype gate（空 / Characters / KeyFrame / Cover / Screenshot）→ 对应 handler
           Audio    → Speech / Song / Music / SFX → 字幕/BGM/音效
      └─ TaskAssembler：frontmatter 与证据链接统一；正文按类型分模板
      └─ analysis 事务：提交 meta、task、子 raw、向量；索引仍写但不做检索验收
```

## 3. 视频内部顺序

| subtype | 第一优先 | 后续 | 说明 |
|---|---|---|---|
| Guide | 音频 + 字幕 | 证据画面、OCR | ASR + ForcedAligner 出字幕；按字幕内容分段（不是 SRT 句级），再找证据句、抽帧确认 |
| Reference | 画面解析 | 字幕、音频辅助 | 用 video-to-prompt 出画面时间线，再补字幕/音频 |
| Footage | 画面变化 | 音频辅助 | 画面变化直接成为章节；字幕通常不作为主路径 |

## 4. 字幕入口规则

| 场景 | 文件名 | 身份 | source | task |
|---|---|---|---|---|
| 视频 + 独立 SRT | `<stem>.srt` | Subtitle 主 raw | 可写 `[[<video>]]` | 有，正文 = 字幕全文 |
| 视频 + 派生字幕 | `<stem>_subtitle.srt` | Subtitle 子 raw | `[[<video>]]` | 无 |
| 单独导入 SRT | `<name>.srt` | Subtitle 主 raw | 不写 | 有，正文 = 字幕全文 |
| 视频无字幕，Guide 跑 ASR | `<stem>_subtitle.srt` | Subtitle 子 raw | `[[<video>]]` | 无 |
| 视频同时有 `<stem>.srt` 和 `_subtitle` | 两者都保留 | 主 raw + 子 raw | 主 raw 可关联视频 | 主 raw 有 task；子 raw 无 |

优先级：`<stem>.srt` 主 raw 优先作为视频字幕源，`_subtitle` 不覆盖主 raw。

Subtitle 主 raw 的 task 固定为 `## 字幕全文` + 完整字幕，不按内容分段、不做摘要；frontmatter 保留语言及可选的 `source`。

## 5. 待定 / 阻塞

- **KeyFrame 选取规则**：候选窗口和两段式候选顺序已定（见 P2b）；纯图像参数组合待验证，暂以 `sharpness / edge_density / contrast / exposure` 四项等权为待测基线。
- **Guide 截图触发判据**：总体方向是用 LLM 从整体字幕中识别“说了但没说清”或“有画面指代”的内容（如“点击这里”“修改**在……处”）；具体 prompt、判据和阈值待整体梳理完成后测试。
- **Cover 识别模型**：2B 作为默认基线；文字密集或布局复杂时是否改用 35B，待 P4 前用样本评测。

## 5.1 Task 与 entities 边界

- task 是 entities 的输入，不是知识库的最终拆分/总结。
- entities 只读 task，不直接读 meta 或子 raw。
- Document 的 task 正文就是原文；不摘要、不分章、不改写。
- task 由主 raw meta + 全部子 raw meta 生成；生成后作为独立 artifact 对待。

## 5.2 Task 不可变

- task 一次性生成后不可变；不因模板、模型或生成逻辑升级回填旧 raw。
- 新模板、新逻辑只作用于新 raw 的新 task。
- 旧 raw 不重跑、不回填、不重新生成 task；旧 raw 与旧 task 永远保持原样。
- 只有内容或身份确实不同的新 raw，才建立新 raw / 新 task；不存在“同一 raw 的新 task 版本”。
- task 生成前必须等主 raw meta + 全部子 raw meta 完成；生成后不再修改。
- entities 只读当前 task，不做 task 重跑。

## 6. TODO

### P0 契约与样本

- [x] 冻结 `RawType` 与 subtype 矩阵：Video `Guide/Reference/Footage/other`；Audio `Speech/Song/Music/SFX`；Image `""/Characters/KeyFrame/Cover/Screenshot`；Document `PDF/Office(DOC/DOCX/PPT/PPTX/XLS/XLSX/RTF/ODT/ODS/ODP)/CSV/TSV/MD`；Subtitle `SRT/ASR`。
- [x] 冻结命名：`_image_NNNN`、`_audio_<kind>_NNNN`、`_subtitle.srt`；Subtitle 主 raw 用原名，不加 `_subtitle`。
- [x] 把字幕主 raw / 子 raw 规则写进 `01-contracts.md` 和 `02-video.md`。
- [x] 梳理 Video 三 subtype 的输入、主路径、产物、预算、失败条件，写成 `02-video.md` 的可执行版本。
- [x] 写 `03-audio.md`、`04-image.md`、`05-document.md`、`06-task-templates.md` 的 v1 摘要。
- [x] 建立 `tests/fixtures/p0-cases.json` 清单与枚举测试，区分 `ready / candidate / pending`。
- [x] 补齐真实样本：Video 3、Document 6、Image 5、Audio 4，统一落在 `tests/fixtures/`，清单全部为 `ready`。
- 验收：契约冲突清零；18 个 fixtures 可被脚本枚举且路径全部存在；代码映射见 `02-video-code-map.md`。

### P1 主干与事务

- [x] 定义 `RawContext`、`Job`、`AnalysisResult`、`SubRawSpec`、`TaskSection`。
- [x] 把现有 `run_video` 拆成 `ingest` + `analyze`；`commit_bundle` 支持多子 raw + 多向量 + task。
- [x] handler 注册表：`video/document/image/audio`；CLI 增加 `--type`、`--subtype`。
- [x] 加向量写入器（raw / 子 raw / task），显式 1024 维。
- [ ] 加 stage cache：`model + prompt_version + input_hash`；支持断点恢复。
  - 暂缓：当前事务回滚已覆盖失败恢复；等 P2 流程与 prompt 稳定后再做，避免现在为未定形的 stage 建缓存。
- 验收：一条 Guide 视频走通 ingest → meta → task → 向量 → commit；人为中断可回滚。（已完成，`tests/` 77 passed）

### P2 Video（第一条垂直切片）

**主线：Guide / Reference / Footage 三类视频生成 meta 的流程。**
meta 不依赖子 raw 是否已生成、是否已解析；meta 正文不出现双链。task 才是“关联全部子 raw”的层。
**task 生成顺序固定：主 raw meta + 全部子 raw meta 完成后，才能生成 task。**

**P2 完成定义**：P2a + P2b + P2b-2 + P2c 都通过真实模型验收；单测通过只算代码闭环。音频链未完成时，P2 只能算“画面/字幕垂直切片完成”，不能算整体完成。
**P3 启动门槛**：P2 整体（含视频音频链）验收后再进 P3。P2a 只是最低门槛，不是 P2 完成；若要与 P2 并行，必须显式记录风险接受，不能默认推进。

#### P2a 三类视频 meta 生成

- [x] 共享预处理只取 meta 必需项：probe / 整轨音频 / 字幕（sidecar 优先，ASR 兜底）；封面和截图不是 meta 的前置条件。
- [x] Guide 链：字幕 cue → LLM 内容分段（`extract/guide.py:segment_cues`）→ `## NN 标题 [MM:SS–MM:SS] 时长` 正文；分段失败回退到 cue 合并，不中断。
- [x] Reference 链：`video-to-prompt` `7-list.json.timeline` → scene 章节 → `## <场景描述首句> [HH:MM:SS:FF–HH:MM:SS:FF] 1.600s` 正文。
- [x] Footage 链：与 Reference 共用 timeline meta 结构；差异留到 P2b 的 KeyFrame 确认与 prompt。
- [x] 生成 video raw 向量。
- 验收：单测覆盖 Guide 分段、timeline 解析、Reference 全链路；真实 fixture 手动跑通 Guide / Reference。待用真实模型与完整 video-to-prompt 输出复验。

#### P2b 子 raw 及其 meta 物化

- [x] **Guide v1 范围收缩**：`guide_screenshots=false` 默认；Guide 不做 Screenshot，保留字幕分段 + 整轨音频 + Omni ASR；默认不切音频片段，`guide_audio_scan=true` 时切独立 Song / Music / SFX，连续 BGM 床不切。证据点判据未验收前不启用 Screenshot。
- [x] 封面、整轨音频、KeyFrame 按需物化，并生成各自的 meta；全部带 `source`；Guide Screenshot 仅在开关开启时物化。
- [ ] 视频音轨的 Speech / Song / Music / SFX 分段、混合音频处理、歌名/歌词检索、音效识别：未实现，依赖 P5 的共享音频原语；视频侧编排见 P2b-2。
  - 当前只把整轨音频作为 1 个 Audio 子 raw；`Speech/Music` 仅按“是否有字幕 cue”粗分，不能据此宣称音频链完成。
  - 已确认范围（`03-audio.md` §13）：Guide 落整轨 + Omni ASR，默认不切片段；`guide_audio_scan=true` 时切独立 Song/Music/SFX，连续 BGM 床不切；Reference/Footage 默认只落语义片段，混合/语音主导/整轨音乐时保留整轨。
- [ ] Subtitle 子 raw：视频自带 `<stem>.srt` 的主/子 raw 处理仍按待定口径保留，当前只把字幕内容用于 meta/task，不额外归档 SRT 文件。
- [x] **两条 flow 分开实现（Guide 分支默认关闭）**：Guide Screenshot 用“信息点确认”prompt；Reference/Footage KeyFrame 用“场景元素确认”prompt，不共用判定文本。
- [x] **Guide Screenshot 触发实现（保留，默认关闭）**：LLM 从完整字幕中识别“说了但没说清 / 有画面指代”的信息点；没有证据点时不截图，不逐句配图。
- [ ] **need_evidence 定义与人工标注**：对字幕标注 `need_evidence`（是/否）、`evidence_span`、`expected_visual`；至少两人标注，Cohen's kappa ≥0.7。
- [ ] **证据点识别评测**：在标注集上算 precision / recall / F1；误报（不需要却截图）和漏报（需要却没截）分开统计，目标值用首批样本校准。
- [ ] **下游效用对照**：同一 task 做“有 / 无 Screenshot”对照，检查关键操作、界面、参数问题是否可答；不能只看 LLM 自评。
- [ ] **2B 职责边界**：2B 只验证“画面是否包含该信息”，不验证“该信息是否需要截图”；2B 通过不得当作 `need_evidence` 通过。
- [ ] **Guide 截图触发判据测试（启用前必须完成）**：用真实字幕跑上述标注集，收集误报、漏报和典型句式，再定 prompt 与阈值；未通过前不开启 `guide_screenshots`。
- [x] **Guide Screenshot 一信息一帧（保留，默认关闭）**：一个信息点固定 1 张 Screenshot；未确认的候选直接丢弃，不生成第二张。
- [x] **Guide Screenshot 窗口（保留，默认关闭）**：`[cue.start - 0.5s, cue.end + 0.5s]`，裁剪到视频范围。
- [x] **Guide Screenshot 两步确认（保留，默认关闭）**：2B 先回答“是否能确认该信息点”；通过后 caption + 按需 OCR。OCR 暂时走 vision provider，MinerU 接线留给 P3。
- [x] **截图子 raw 的图像 meta**：Screenshot / KeyFrame 均按“空 subtype”处理，即 caption + 有文字才 OCR；不做人物识别支线。
- [x] **Guide Screenshot 与 KeyFrame 只共用底层工具**：ffmpeg 取帧、图像参数、候选排序共用；确认 prompt 各自独立。
- [x] **KeyFrame 候选窗口**：场景时长 `d`，`d <= 0.6s` 时取 `[0.25d, 0.75d]`；`d > 0.6s` 时取 `[0.4s, d]`。例：0.4s → 0.10–0.30；0.6s → 0.15–0.45；2.0s → 0.40–2.00。
- [x] **KeyFrame 图像参数优先候选**：先对候选窗口内帧算图像参数，按分数取前 6 个候选，按分数从高到低逐个送 2B 确认；命中即停。
- [x] **KeyFrame 浮动步长候选**：图像参数候选都不通过后，再按 `step = max(6 帧, round(窗口帧数 / 6))` 扫窗口。
- [x] **KeyFrame 不重复确认**：浮动步长扫到的帧如果已被图像参数候选确认过，直接跳过。
- [x] **KeyFrame 逐帧确认**：每次只取 1 帧，确认文本 = 场景首段或前 4 句；判据是描述中的主要元素/动作/文字是否在画面里。
- [x] **KeyFrame 图像参数**：Laplacian variance / edge density / contrast / exposure 四项窗口内 z-score 等权；仅作候选排序，不替代语义确认。
- [ ] **KeyFrame 数量规则（未确认）**：当前实现 1 scene = 1 张；短转场 0、普通 1、多状态 2 的规则待真实样本验证，不能把当前实现当正式规则。
- [ ] **KeyFrame `no_content` 判定**：转场默认 0 张；普通场景默认尝试；只有候选窗口、参数排序、浮动扫描和 2B 内容确认全部失败后才判 `no_content`。技术指标只用于排序；OCR 或 2B 已确认时不得判 `no_content`；待真实样本校准。
- [x] **Reference/Footage KeyFrame 整链测试**：真实 fixture + timeline → 场景窗口抽帧 → 2B 确认 → KeyFrame meta/OCR → task 挂载；真实模型效果仍待复验。
- [ ] **KeyFrame 图像参数选型测试（等整体流程梳理完成后执行）**：用 `/Users/zyaire/ToDo/.sandbox-run/laya-test/omni-261205-19-5/output/列表7.md` 的场景分段做对照，比较单项/组合参数、权重、是否跳过低于中位数候选的实际效果。
- [x] 窗口走完仍无通过：记 `no_content`，0 张，不落盘，不阻塞 task。
- [x] 生成子 raw 向量。
- 验收：子 raw 可定位到帧/句/区间；子 raw 可以晚于 meta 生成，不要求与 meta 同一次运行完成。

#### P2b-2 视频音频链（2026-12-11 细化）

- [ ] **共享原语接线**：视频侧只做 subtype 编排，不重写 Omni/波形；复用 P5 的 `analyze_audio_track`、`AudioCandidate`、边界收紧、三轴验收和晋级事务。
- [ ] **Guide 链（`03-audio.md` §13.3）**：整轨直接落盘；30s/1s Omni ASR + 字符级拼接；与字幕按 30s 窗交叉校验；默认不切片段；`guide_audio_scan=true` 时加 mixed 扫描 + 显著性筛子（Song ≥3s、Music ≥10s 且 Speech <20%、SFX ≥0.2s 且上限 50），连续 BGM 床标 `music_bed`，不晋级。
- [ ] **Reference/Footage 链（§13.4）**：画面时间线后跑 30s/5s mixed 扫描；跨窗合并为语义段；Speech/Song/Music/SFX 分别按 §13.5 的间隔/最小时长合并；整轨只按例外规则保留。
- [ ] **ASR 拼接**：30s 窗、1s overlap、step 29s；最后一窗不足 5s 向前贴齐；字符 LCS ≥4 去重；无重叠时在 ±1s 静音点切开，否则标 `stitch_uncertain`。
- [ ] **窗口边缘**：内部边缘 0.5s 内未被相邻窗确认的段标 `edge_uncertain`，不得晋级；媒体首尾不算内部边缘。
- [ ] **无候选与终态**：Reference/Footage 扫描后没有片段时记 `audio: none`，task 仍生成；所有候选到 `promoted/rejected/unresolved/no_candidate` 后才生成 task。
- [ ] **task 挂载（§13.8）**：Guide 整轨置顶，片段按中点挂章节/附录，`music_bed` 只进父 meta 概览；Reference/Footage 片段按中点挂 scene；未晋级不挂。
- [ ] **验收**：Guide 连续 BGM 不产生 Music 子 raw；Reference 混合样本至少 Speech/Song/Music/SFX 各 1；29/31/60/61s 与 10min 窗口边界不出现一窗一个子 raw；261130-16 promotion precision ≥0.9。

#### P2c 视频 task 收口

- [x] 视频 TaskAssembler：主 raw meta + 全部子 raw meta 完成后生成；封面置顶，章节/场景内挂证据，未挂上的进附录。
- [x] **音频证据范围已定（§13）**：Guide 挂整轨音频 + Omni ASR；`guide_audio_scan=true` 时再挂独立 Song / Music / SFX 片段；Reference / Footage 挂检测到的 Speech / Song / Music / SFX 片段；混合模式整轨 + 片段都挂。
- [ ] **task 生成门槛**：Guide 在整轨 + ASR（`guide_audio_scan=true` 时再加 mixed 扫描）终态后生成；Reference / Footage 在音频扫描终态后生成；不要求必须有 promoted 片段（`audio: none` 也可生成）。task 不可变，不能先挂空再回填。
- [x] **Guide task 正文**：`## NN 标题 [MM:SS–MM:SS] 时长` + 内容叙述 + 段末证据；v1 默认只有整轨音频证据，Screenshot 关闭。
- [x] **Guide Screenshot 归属**：按证据 cue 中点挂章节，不按截图时间；操作结果帧落在 `cue.end` 之后也不会挂到下一节或附录。
- [x] **Guide Screenshot 整链测试（开关开启时）**：sidecar SRT → 分段/证据点 → ffmpeg 抽帧 → 2B 确认 → Screenshot meta/OCR → task 挂载。
- [x] **Guide 默认链路测试**：sidecar SRT → 分段 → 整轨音频 → task；不生成 Screenshot。
- [x] **Reference / Footage task 正文**：以 Omni 场景描述为结构、场景为分段；标题格式 `## <场景描述> [HH:MM:SS:FF–HH:MM:SS:FF] 1.600s`；证据直接挂，不加“证据：”标签。
- [x] 生成 task 向量。
- 验收：task 双链全可解析；每个叙述段都能对应到一个 meta 章节。

### P3 Document

- [ ] `DocumentHandler`：PDF、DOC/DOCX、PPT/PPTX、XLS/XLSX、RTF、ODT/ODS/ODP、CSV/TSV 统一走 MinerU 4.x；MD 直接读。
- [ ] MinerU 4.x 的 Office / CSV / TSV 等非 PDF 文档使用 Flash 原生解析档位；PDF 和图片再按 `flash/basic/standard/advanced` 选择。
- [ ] MinerU 4.x 使用 DocVortex 原生 Office 解析，v1 不安装、不调用、不验收 LibreOffice。
- [ ] meta 正文 = 原文；task = 原文；写 `parser` / `chars`。
- [ ] PDF 解析失败回退纯文本，记录实际 parser。
- [ ] 生成 document raw 向量 + task 向量。
- 验收：PDF / DOCX / PPTX / XLSX / CSV / MD 各 1；字符数一致；不改写、不摘要。

### P4 Image

- [ ] `ImageHandler`：probe + subtype gate；普通图 / Characters / KeyFrame / Screenshot 走 caption + OCR，Cover 走封面文字与布局识别。
- [ ] **主图 subtype 空**：caption + 有文字才 OCR；不做人物识别。
- [ ] **主图 subtype Characters**：caption + 有文字才 OCR + 人物识别支线。
- [ ] **子 raw subtype KeyFrame**：caption + 有文字才 OCR；不做人物识别；物化由 P2 Video 负责。
- [ ] **子 raw subtype Screenshot**：使用 Guide 的内容/文字确认流程；通过后再做 caption + 按需 OCR；不做人物识别；物化由 P2 Video 负责。
- [ ] **子 raw subtype Cover**：没有帧信息；只产 meta，不生成独立 task；正文固定为 `## 封面文字与布局` + OCR/版面结果，不写普通 `## 图像描述`；主动查找文字与布局；不做人物识别；默认 2B，35B 是否适用待评测。
- [ ] 生成 image raw 向量 + task 向量。
- 验收：普通图 / 文字图 / 人物图 / KeyFrame / Screenshot / Cover 各 1；OCR 为空不写占位。

### P5 Audio

- [ ] **先定共享音频原语边界**：`analyze_audio_track` 同时供 Video 音轨和 Audio 主 raw 使用；视频侧 subtype 编排按 `03-audio.md` §13 / P2b-2 实现，P5 只补 Audio 主 raw 差异，不另写一套。
- [ ] **P5 与 P2b-2 的边界**：P2b-2 负责 Guide / Reference / Footage 的音轨编排、整轨例外、片段合并与父 task 挂载；P5 负责 Audio 主 raw 的 subtype gate、文件名/ID3、整轨 task 与四类正文模板。
- [ ] **Omni 音频传输层**：优先实现 112 上的 `mlx_vlm` 进程内调用；`apply_chat_template(..., num_audios=1)` + `generate(..., audio=[path])` 已实测可用。
  - 8901 的 vLLM OpenAI 兼容接口只作备选，当前未启动、未实测。
  - 112:18088 是 2B 帧确认，不是 Omni 音频端点。
- [x] **Omni 音频实测（2026-12-11）**：30s 片段可用；60s/146s/189s 输入只返回前 30s，长音频必须显式切窗；默认 mixed prompt 会把 Song 误标为 Speech，严格 prompt 可修正；歌词后段可能重复，需检索/ASR 校验。
- [ ] **Omni 音频请求契约**：混合音频先输出 `Speech / Song / Music / SFX / Ambient` 的粗时间线 + 描述 + 置信度；歌词由 Song 专项 pass 产出；解析失败保留原文并标 `unparsed`，不静默丢弃。
- [ ] **Omni 音频粗定位窗口**：短音频（`<=30s`）整轨一次；长音频必须显式 30s 窗、5s overlap 滑窗；30s 是实测有效上限，只做路由粒度，不作为最终切点；5s overlap 待波形侧校准。
- [ ] **六模式路由**：`analyze_mixed_audio` 先出粗时间线，再按 `kind` 调用 `transcribe_speech` / `translate_speech` / `analyze_music` / `analyze_sound` / `caption_audio`；不对整轨同时跑六种 prompt。
- [ ] **ASR 原语**：中文用 `请将这段中文语音转换为纯文本。`，其他语言用 `Transcribe the <language> audio into text.`；Guide 整轨转写用 Omni ASR（30s 窗级，不伪造句级时间）；需要句级时间戳的 Speech 仍走 ASR + ForcedAligner，Omni ASR 在 Speech 子 raw 中作交叉校验。
- [ ] **S2TT 原语**：`Listen to the provided <source_language> speech and produce a translation in <target_language> text.`；仅源语言 != 目标语言时执行；翻译块附在原文后，不覆盖原文、不改 cue 时间。
- [ ] **Music Analysis 原语**：输出 `genre/mood/tempo_bpm/meter/instruments/structure/energy/description`；BPM 只作参考，不用于切段。
- [ ] **Sound Analysis 原语**：输出 `events[]`（`label/description/material/action/scene`）；不用 ASR，边界由 onset/瞬态给出，无法精确时标 `approximate`。
- [ ] **Audio Caption 原语**：用于未知段、Ambient 和整轨摘要；优先 `Qwen3-Omni-30B-A3B-Captioner`，只部署 Instruct 时标 `caption_model=instruct`，不宣称等同 Captioner；Ambient 归入 SFX 子 raw 并标 `ambient`。
- [ ] **统一音频 schema**：Speech / Song / Music / SFX / Mixed 各自有独立字段，但共用 `kind`、`confidence`、`source`、`approximate`；解析失败保留原文并标 `unparsed`。
- [ ] **六模式验收**：Speech ASR、Speech S2TT、Music、SFX、Caption、Mixed 各 1 条；Mixed 只产出路由，不直接当最终 meta。
- [ ] **AudioCandidate 候选层**：实现 `routed / refined / parsed / verified / promoted / rejected / unresolved` 状态机；候选存 `_state/staging/<run_id>/audio_candidates/`，不占正式 `NNNN`。
- [ ] **边界收紧原语**：用已安装的 librosa（ISC）生成 RMS / spectral flux / onset / HPSS / beat 特征时间线，VAD 复用 ASR 或 Silero；不引入 aubio，不做第三方 onset 交叉验证；按 Speech / Song / Music / SFX 分别吸附，记录 `boundary_confidence` 与 `snap_reason`。
- [ ] **候选独立解析**：解析窗口比最终切点前后各宽 0.3–0.5s；Speech 需要句级时用 ASR + ForcedAligner、只需整段文本时用 Omni ASR；Song 用歌词 + wigolo，Music 用 Music Analysis，SFX 用 Sound Analysis，Ambient 用 Caption。
- [ ] **三轴验收**：`label_match`、`content_complete`、`boundary_tight` 全部通过才晋级；Speech 对齐覆盖率 <90% 或首尾半词直接拒绝；SFX 内有明显语音不晋级为 SFX。
- [ ] **晋级事务**：只有 verified 候选才分配 `NNNN`，ffmpeg 重新编码切出（不用 `-c copy`），子 raw + meta + 向量 + source 链接同一事务提交；失败候选留在 staging。
- [ ] **重试策略**：最多 3 次，Speech/SFX 扩窗 ±1s，Music/Song 扩窗 ±1 小节或 ±1s；耗尽后标 `rejected` 或 `unresolved`，不进 `raw/`。
- [ ] **候选闭环验收**：261130-16 人工标 8–12 段；promotion precision ≥0.9，Speech/SFX boundary IoU ≥0.7，Music/Song ≥0.6，unresolved ≤20%。
- [x] **Song 身份识别与验证口径**：Audio 主 raw 用文件名 + ID3；Video 片段用 Omni 歌词 → wigolo（lyrics-net-cn / flac-music / so360）→ Tavily 兜底；候选用时長/歌手/专辑/歌词交叉验证，低置信标“未知”。
- [x] **歌词来源链口径**：内嵌 USLT/SYLT / LRC → 用户提供 → Omni 转写 → ASR 兜底；ASR 结果标“可能不准”，不编造。
- [x] **混合音频分段口径**：Omni 先识别内容，波形/onset/能量变化定边界；Speech 为主结构，Song 作歌词段，Music 作 BGM 段，SFX 作清单；v1 不默认源分离。
- [x] **SFX 识别口径**：不用 ASR；Omni 描述 + 波形/onset 时间戳；无精准边界标 `approximate`。
- [ ] **混合样本测试**：Omni 侧已完成 261130-16 的 30s / 40s–结尾 / 62s 整轨探针；还需接 librosa 波形边界，产出最终 Speech/Song/Music/SFX 时间线并人工评估。
- [ ] `AudioHandler`：probe + subtype gate。
- [ ] **Speech 与 Guide 共用内容章节流程**：ASR + ForcedAligner + Omni 校正 → 字幕内容分段 → 章节正文；Speech 只是没有 Screenshot 子 raw，证据换成 Subtitle/Audio。Guide 相当于 Speech 流程 + Screenshot 支线。
- [ ] Speech：srt + 全文 + 音效清单。
- [ ] Song：文件名解析 → 歌词三级链；不查画面、不枚举音效；ASR 只作兜底。
- [ ] Music：Music Analysis 结构化字段 + 整轨 BGM；SFX：≤10s，Sound Analysis + onset 边界。
- [ ] 子 raw：Speech/Song 出 `_subtitle.srt`；音频片段按需切 `_audio_<kind>_NNNN`。
- [ ] **Speech task**：要有内容章节（沿用 Guide 式章节 + 时间戳），正文为口播分段，挂 sub/audio 链接。
- [ ] **Song task**：歌词正文，不写时间戳；写歌名/歌手，挂字幕链接；不列音效。
- [ ] **Music / SFX task**：以 Omni 描述为主，平铺，不做章节。
- [ ] **混合 audio task**：Speech + Song + Music 同时存在时，优先用 Speech 格式；Song 作为歌词段、Music 作为 BGM 段并入，不另起一套主结构。
- [ ] 生成 audio / subtitle / task 向量。
- 验收：四 subtype 各 1；Song 不产生截图；对齐零时长 >30% 判失败。

### P6 Task 收口与全量验收

- [ ] `06-task-templates.md` 定稿：frontmatter 统一；Video（Guide / Reference / Footage 三套正文）、Audio、Image、Document、Subtitle（`## 字幕全文` + 原文）分别定义正文结构。
- [ ] `TaskAssembler` 只统一 frontmatter、证据链接、子 raw 引用校验；正文按类型模板生成，不强行统一外层。
- [ ] 全链路自检：schema、`source`、命名、时间码、链接完整性、task-meta 对应、向量存在。
- [ ] 回归现有 tests + 新 fixtures；更新 `00-overview` 的“已确定 / 未定”。
- 验收：五类各 1 条端到端；无需手工改产物；失败可回滚。

### P7 下一期

- [ ] 索引检索、entities、project task、召回评估。
