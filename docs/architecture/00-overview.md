# 知识库解析架构总览 v1

日期：2026-12-09

状态：v1 冻结；P1/P2 主干已接入，进度见 `02-video-code-map.md` 与 `多模态Wiki-Todo-261209.md`。

本文件是总纲，只回答“系统分几层、每层负责什么、边界在哪”。具体规则见：

| 文档 | 负责 |
|---|---|
| `01-contracts.md` | 命名、frontmatter、schema、向量、索引、事务 |
| `02-video.md` | 视频编排：共享预处理、模型调用、音画对齐（由 11-19 收敛） |
| `03-audio.md` | 音频支线；§13 定义 Video 三类 subtype 的音频链 |
| `04-image.md` | 图像分支 |
| `05-document.md` | 文档分支 |
| `06-task-templates.md` | subtype 流程的输出格式：Guide / Reference / Footage 的 task 正文规范 |

`02`–`06` 已建立 v1 摘要；P0 契约与样本已冻结，P1/P2 代码改造已开始。

历史实现计划见 `docs/superpowers/plans/2026-11-18-wiki-video-pipeline.md`，它不再承担架构总纲。

---

## 0. 一句话

raw 不可变；每条 raw 一份 meta；task 只做整合与关联；向量和索引从 meta / task 派生。

---

## 1. 五层结构

| 层 | 名字 | 负责 | 不负责 |
|---|---|---|---|
| L0 | 总纲 | 分层、术语、数据流、边界 | 具体字段 |
| L1 | 主流水线 | 入口、staging、事务、提交、索引 | 单个模型怎么调 |
| L2 | 视频编排 | 视频 raw 的共享预处理、模型调用顺序、音画对齐 | subtype 内部规则 |
| L3 | subtype 模块 | Guide / Reference / Footage 各自的解析流程与产物 | 通用原语实现 |
| L4 | 分支规格 | Audio / Image / Document 的处理规则 | 视频 subtype |

### 1.1 L3 是 subtype 模块，不是 task 模板

Guide、Reference、Footage 各自是一个**独立模块**：

- 有自己的输入、处理顺序、预算、产物结构和 task 正文规则。
- 可以调用共享原语：音频提取、ASR、图像理解、OCR、向量。
- 通过统一接口接入主流水线；替换模块只影响该 subtype，不改主流水线。
- 模块内部规则变化时，用模块版本号标记，便于重跑和对比。

接口形状：

```python
class ModeModule(Protocol):
    name: str          # guide | reference | footage
    version: str       # guide-v1

    def plan(self, ctx: ModeContext) -> ModePlan: ...
    def run(self, ctx: ModeContext) -> ModeResult: ...
```

`ModeContext` 提供：probe、音频、字幕、镜头、图像、provider、预算。
`ModeResult` 提供：meta 段落、task 段落、子 raw 清单、向量任务。

主流水线只知道“调用哪个模块”，不知道模块内部先 ASR 还是先切镜头。

---

## 2. 术语

| 术语 | 含义 |
|---|---|
| 主 raw | 用户直接导入的文件；没有 `source` 字段；图片主 raw 的 subtype 为空或 `Characters` |
| 子 raw | 从主 raw 解析出来的文件；`subtype` 表示处理类型，`source` 指父 raw；没有 task |
| meta | 与 raw 1:1；frontmatter 承载元信息，正文承载这条 raw 的主体信息 |
| task | 只属于主 raw 的整合层：汇总主 raw + 子 raw，提供全文、证据位置、关联 |
| own task | 主 raw 自己的 task，命名 `<raw>_task.md`；子 raw 没有 |
| project task | 人工创建的项目汇总，`type: Project`，可引用多条主 raw |
| subtype | Guide / Reference / Footage，决定视频怎么解析 |
| 模块 | subtype 的可替换实现，带版本 |
| 流程 | 一条 raw 的一条 subtype 处理链；v1 不在同一 raw 上拼多流程 |
| vector | 1024 维向量，分 raw 层和 task 层 |

---

## 3. 数据流

不同主 raw 走不同流程；只有视频经过 subtype 模块。

| 主 raw | 流程 |
|---|---|
| Video | ingest → probe + 封面 → 主 meta 骨架 → 共享预处理 → subtype 模块（单链）→ 子 raw + 子 meta → 主 meta 定稿 → task → 向量 → 索引 → commit |
| Audio | ingest → probe + 抽双轨 → Mixed 路由 → 按段 ASR / S2TT / Music / Sound / Caption → 主 meta → task → 向量 → 索引 → commit |
| Image | ingest → probe → subtype gate（空 / Characters / Cover / Screenshot / KeyFrame）→ 对应分析 → 主 meta → task → 向量 → 索引 → commit |
| Document | ingest → MinerU 4.x（PDF / Office / CSV / TSV）或 MD 直接读 → 主 meta（原文）→ task → 向量 → 索引 → commit |

视频的共享预处理每条 raw 只做一遍；镜头切分、取帧属于 subtype 模块内部，不是共享阶段：

```
共享预处理（probe / 封面 / 来源 meta / 音频 / 字幕）
  → subtype 模块（Guide / Reference / Footage，一条 raw 只走一条）
  → 模块内解析（镜头切分、取帧、逐帧理解）
  → 子 raw + 子 meta
```

两个事务：

1. **ingest 事务**：raw + probe + 封面（音视频）+ 基础 meta。失败不影响后续重试。
2. **analysis 事务**：分析产物（视频含子 raw / 子 meta）+ 主 meta 定稿 + task + 向量 + 索引。要么全提交，要么全回滚。

---

## 4. 三层职责

| 层 | 写什么 | 不写什么 |
|---|---|---|
| raw | 原始字节；不可变 | 不写摘要、不写结论 |
| meta frontmatter | 这条 raw 的元信息；1:1 | 不写 task_id、不写跨 raw 关联 |
| meta 正文 | 这条 raw 的主体信息 | 不写其他 raw 的内容 |
| task | 主 raw 的汇总、证据索引、关联、字幕全文 | 不重新看视频、不重新归纳 |

meta 正文按 raw 类型分工：

| raw 类型 | 正文写什么 |
|---|---|
| Video / Guide | 字幕分段，以内容为主 |
| Video / Reference / Footage | 画面内容、变化、镜头与转场，以画面为主 |
| Audio | ASR 结果；歌曲、纯音乐、音效的说明 |
| Subtitle | 字幕详情 |
| Image | 普通图 / Characters / Screenshot / KeyFrame：图像描述 + 按需 OCR；Cover：封面文字与布局 |
| Document | 原文 |

视频主 meta 只写视频主体内容：Guide 是字幕分段，Reference / Footage 是画面内容与变化。不写 image、audio 的信息；这些在各自子 raw 的 meta 里，由 task 汇总。

---

## 5. 分支与入口

同一种媒体有两种入口，处理核心共用：

| 分支 | 入口 | 特点 |
|---|---|---|
| 派生 | 从视频切出 audio / subtitle / image | `source` 指父视频；subtype 是处理类型 |
| 独立 raw | 用户直接导入 audio / image / document | 没有 `source`；图片无 subtype；它是主 raw，有自己的 task |

视频音频、图片、文档都必须支持这两种入口，不能只按“派生”设计。

---

## 6. 模块边界

| 模块 | 职责 | 可替换 |
|---|---|---|
| Provider | ASR / 动态视觉 / 静态视觉 / 文本 / 向量 / OCR | 是，配置驱动 |
| 取帧模块 | 输出 `timecode / reason`，不调模型 | 是，按 strategy 版本 |
| subtype 模块 | Guide / Reference / Footage 的解析流程 | 是，按模块版本 |
| 音画对齐 | 纯计算，把 cue / shot / image / audio 挂到时间轴 | 否，属于契约 |
| 事务 | staging、commit、rollback | 否，属于主流水线 |

模型名、地址、密钥全部来自配置，代码不写死。

---

## 7. 当前能力与未定项

### 已确定

- 视频：Guide / Reference / Footage 三条流程已定，代码链路已接入；Guide v1 做字幕内容分段 + 整轨音频，并保留共享音频原语识别出的 Song / Music / SFX 片段，Screenshot 默认关闭（`guide_screenshots=false`）；Reference / Footage 以 video-to-prompt timeline 为唯一结构。真实模型效果与 Guide 证据点判据尚未验收。
- 音频：六种 Omni 能力的用途与路由已定（ASR / S2TT / Music Analysis / Sound Analysis / Audio Caption / Mixed Audio Analysis）；Song 身份与歌词来源链已定；Speech 仍以 ASR + ForcedAligner 的时间戳为准；音频段采用“候选 → 验证 → 晋级”闭环，验证通过才成为正式子 raw。2026-12-11 实测 Omni 单次有效音频约 30s，长音频必须显式切窗；严格 prompt 才能稳定区分 Song 与 Speech。
- 图像：主图 subtype 为空 / `Characters`；子图 subtype 为 `Cover` / `Screenshot` / `KeyFrame`。
- 文档：MinerU 4.x 原生解析 PDF、Office、CSV / TSV；MD 直接读；v1 不依赖 LibreOffice。
- 向量：raw 层与 task 层，显式 1024 维。
- 事务、命名、索引、失败重试。
- task 在主 raw meta + 全部子 raw meta 完成后一次性生成，之后不可变，不回填旧 raw。

### 未定

- 音频非语音段：Omni 侧的 30s / 40s–结尾 / 62s 探针已完成；波形 / onset 收紧边界尚未验收，`Ambient` 不是 v1 subtype。
- 转场音效与歌曲识别：先由 Mixed 标出候选，再由波形 / onset 收紧；验证前不承诺稳定边界。
- 视频向量：8810 服务目前只支持文本与图像，原生 video 输入未实现，暂用 3 帧平均近似。
- Omni / 原生视频理解。
- entities 解析。

音频相关结论必须按这个边界写，不能把“以后可能做”写成“现在有规则”。

---

## 8. 关键决策

1. raw 不可变；所有分析进 staging。
2. subtype 表示处理类型；子 raw 的流程由 `source` 指向的主 raw 决定。
3. 子 raw 不写 flow tag；v1 一条 raw 只有一个 subtype，不记录多流程历史。
4. subtype 一次写定，不升级、不因复用改变。
5. 主图片 subtype 为空或 `Characters`；图片子 raw 只有 `Cover` / `Screenshot` / `KeyFrame`。
6. 封面是 Image 子 raw，走独立 Cover 流程：文字与布局识别，不写普通图像描述，不生成独立 task。
7. 视频 meta 是 V4 综合；task 是整合层。
8. task 正文按 subtype 模板生成；视频统一“正文段 + 段尾证据块”，不单开关键帧/音频章节。
9. 所有向量显式 1024 维；模型名参与缓存键。
10. 全局串行，不并发。
11. 主 raw 不写 `source` 字段；唯一例外是 Subtitle 主 raw 可关联同名视频。
12. 旧 raw 与旧 task 不回填、不重跑；新模板只作用于新 raw。

---

## 9. 文档地图

| 问题 | 看哪份 |
|---|---|
| 字段怎么填、文件怎么命名 | `01-contracts.md` |
| 视频先做什么、后做什么 | `02-video.md` |
| 音频怎么切、怎么分类 | `03-audio.md` |
| 封面/截图/关键帧怎么处理 | `04-image.md` |
| PDF/CSV/DOCX 怎么解析 | `05-document.md` |
| task 正文长什么样 | `06-task-templates.md` |
