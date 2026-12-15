# 音频分支 v1

日期：2026-12-09

状态：v1 摘要；2026-12-10 补充混合音频 / Song / 歌词 / SFX 口径；2026-12-11 补充 §13 Video 三类 subtype 音频流程。

字段、命名、向量和事务以 `01-contracts.md` 为准。本文定义音频主 raw 的 subtype 处理差异，以及视频派生音频子 raw 的边界。

---

## 1. subtype

| subtype | 典型内容 | 主任务结构 |
|---|---|---|
| `Speech` | 口播、访谈、课程、会议 | 内容章节 + 时间戳 |
| `Song` | 歌曲、带歌词的音乐 | 歌词正文，不写时间戳 |
| `Music` | 纯音乐、BGM、配乐 | Omni 描述平铺 |
| `SFX` | 音效、环境声、短音频 | Omni 描述平铺 |

v1 的 subtype 必须在 ingest 时确定；自动分类只能作为建议，不能静默改写已写定的 subtype。

混合音频按内容拆段，不拆成多个主 raw；task 以 `Speech` 为主结构，`Song` 和 `Music` 作为段并入。

---

## 2. 共享处理

1. `ffprobe` 取时长、采样率、声道、编码。
2. 先跑 Omni 音频识别，回答“这段里有什么”：Speech / Song / Music / SFX / Ambient 及内容描述。
3. 波形、RMS、spectral flux、HPSS、onset 只负责候选边界；Omni 没有精准时间戳，不能单独用它切段。
4. 需要字幕的 subtype 走 ASR + ForcedAligner；时间戳只认 ASR / 对齐结果。
5. 文本校正不改时间戳、不合并 cue、不总结。
6. 整轨向量使用音频向量模型，显式 1024 维。
7. 所有模型请求串行。

---

## 3. Speech

### 3.1 处理链

```
ASR
→ ForcedAligner
→ 文本校正
→ 内容分段
→ 主 meta
→ 子字幕 + 音频段
→ task
```

Speech 与 Guide 共用“字幕内容分段”原语；Speech 没有 Screenshot 支线。

### 3.2 产物

- 主 meta：按内容分段的口播正文。
- 子 raw：`<stem>_subtitle.srt`，无 task。
- 子 raw：整轨音频 `<stem>_audio.wav`。
- 按需音频段：`<stem>_audio_<kind>_NNNN.<ext>`。
- own task：内容章节 + 时间戳。

### 3.3 task

```markdown
## 01 标题 [MM:SS–MM:SS] 时长

这一段口播的内容。

[[demo_subtitle.srt]]
[[demo_audio.wav]]
```

字幕全文必须进入 task 正文；音频链接只挂一次。

---

## 4. Song

### 4.1 处理链

1. **Audio 主 raw、subtype=Song**：优先从文件名和 ID3 读歌名 / 歌手 / 专辑。
2. **Video 里提取的 Song 片段**：先用 Omni 转写歌词（比 ASR 更准，自动校正），再用歌词去 wigolo 检索歌曲信息。
3. 检索顺序：`lyrics-net-cn`（按歌词反查）→ `flac-music`（酷我曲库，歌名/歌词片段）→ `so360`（中文兜底）→ Tavily API（最后兜底）。
4. 候选必须用时長、歌手、专辑、歌词重合度交叉验证；低置信标“未知”，不猜。
5. 歌词优先使用已有字幕或歌词文件；没有时 Omni 转写优先，ASR 只作兜底。
6. 不查画面，不做 Screenshot / KeyFrame。
7. 不枚举音效，不把 BGM 当成独立主结构。

### 4.2 task

```markdown
## 歌词

第一段歌词……

第二段歌词……

[[demo_subtitle.srt]]
```

- 歌词正文不写时间戳。
- 歌名 / 歌手写 frontmatter 或正文开头，不猜测。
- 没有可靠歌词时保留 ASR 结果并标注来源，不编造歌词。

---

## 5. Music / SFX

### 5.1 Music

- 以 Omni 描述为主：风格、情绪、节奏、乐器、用途。
- 可附整轨 BGM 与音效清单。
- 不做歌词正文，不生成截图。

### 5.2 SFX

- 默认时长 `<= 10s`。
- 不用 ASR。
- Omni 负责“这是什么声音”；波形 / onset / 瞬态检测负责起止时间。
- 一轮 Omni 描述即可，不做章节。
- 描述声音本身、质感、动作关联和可用场景。

### 5.3 task

Music / SFX 平铺，不写 `## NN 标题`：

```markdown
## 音频描述

一段低频铺底、节奏稳定的电影感 BGM……

[[demo_audio.wav]]
```

---

## 6. 混合音频

同一音频同时包含 Speech / Song / Music：

1. 先按 30s 窗、5s overlap 跑 Omni 滑窗识别，得到“有什么”的粗时间线；长音频不要整轨直接送入。
2. 再用波形 / onset / 能量变化把边界收紧；切点优先落在起音、拍点或静音边界。
3. 主结构优先 Speech。
4. Song 作为歌词段并入。
5. Music 作为 BGM 段并入。
6. SFX 作为清单/片段并入。
7. 不新建第二个 own task。
8. 子 raw 仍可分别存在，但 task 只有一个。
9. 源分离（Demucs / UVR）只在“人声/伴奏分离确实影响识别”时启用；v1 先不默认跑。

### 6.1 粗定位窗口

音频不使用视频的 4s 场景窗。4s 对音频语义来说过碎，容易把一句话或一个音乐段切成多个候选。

v1 粗定位规则：

- 短音频（`<= 30s`）：整轨一次送入 Omni。
- 长音频：必须显式切成 **30s 窗、5s overlap** 的滑窗，再逐窗送入 Omni。
- 30s 不只是配置值：2026-12-11 实测 60s、146s、189s 输入都只返回前 30s 内容；显式切窗后，后段窗口才能正常返回不同内容。它只是“路由粒度”，不是最终切点。
- SFX 在 Omni 标出候选后，再按 onset / 瞬态检测缩到短窗。
- `start/end` 先由 librosa 的 RMS / spectral flux / onset / HPSS 给出候选，并吸附到起音、拍点或静音边界；再由 Omni 复核这个区间是否语义连贯、是否夹杂其他内容。不合格就把复核原因带回 librosa，在候选区间内继续收窄或拆分。

README 只承诺“超长音频会自动分块”，但当前 `mlx_vlm` 路径没有把后续分块的结果聚合进输出；因此必须由上层显式切窗。窗口长度和重叠都应配置化；5s overlap 仍是工程初值，需继续校准。

---

## 7. 验收

- Speech / Song / Music / SFX 各 1 条。
- Song 不产生截图。
- Speech task 有时间章节；Song task 不写时间戳。
- 音频、字幕、task 向量均为 1024 维。
- 混合音频只产生 1 个 own task。

---

## 8. 已确认口径（2026-12-10）

1. **视频音轨范围**
   - Guide：完整音频必落；Omni ASR 生成整轨转写；默认不切片段；`guide_audio_scan=true` 时切独立 Song / Music / SFX，连续 BGM 床不切（§13.3）。
   - Reference / Footage：默认不落整轨；按 §13.4 检测 Speech / Song / Music / SFX，只落语义片段；混合模式、语音主导或整轨音乐时保留整轨。
   - 混合模式：完整音频 + 片段都落。
2. **Song 身份**
   - Audio 主 raw：文件名 + ID3。
   - Video 片段：Omni 歌词 → wigolo 歌词检索 → 歌名/歌手；Tavily 兜底。
3. **歌词**
   - Omni 转写优先；ASR + LLM 校正只作兜底。
4. **混合音频**
   - Omni 先识别内容，波形/onset 定边界；v1 不默认源分离。
5. **SFX**
   - 不用 ASR；Omni 描述 + 波形/onset 时间戳；无精准边界时标 `approximate`。

## 9. 混合样本测试方案（261130-16）

样本：`/Users/zyaire/Daily/sandbox/laya-test/261130-16/input/AILi小劼哥_桂香满山城...mp4`

已观测：

- 62.6s，AAC 44.1k 立体声，全程有音乐床；`silencedetect -35dB` 无切点。
- base ASR 转写明显不可靠，只在 1.5–4.5、8.5–11.5、16.5–28.5s 给出疑似唱段。
- 频谱在 16s、25s、40s、54s、60s 附近有明显变化，但不能直接当语义边界。

测试步骤：

1. 抽 44.1k 立体声整轨 + 16k 单声道 ASR 轨。
2. 按 30s 窗、5s 重叠跑 Omni 滑窗，得到每窗的 `kind + 描述 + 歌词候选`。
3. 波形侧算 RMS、spectral flux、HPSS、onset；把 Omni 标签映射到波形候选段。
4. 合并：Omni 定 `kind`，波形定 `start/end`；切点吸附到 onset/拍点/静音边界。
5. Song 段：Omni 歌词 → wigolo（lyrics-net-cn / flac-music / so360）→ Tavily 兜底；候选做时长/歌手/歌词交叉验证。
6. Speech 段：ASR + ForcedAligner；SFX 段：只用 Omni + onset，不跑 ASR。
7. 人工标一份真值，评估 boundary IoU、kind accuracy、Song top-1 命中率。

### 9.1 2026-12-11 实测结果

环境：112 上的 `Qwen3-Omni-30B-A3B-Instruct-4bit` + `mlx_vlm`；输入统一为 16k 单声道；模型加载后峰值约 `20.75GB`。

| 样本 | 输入 | 结果 |
|---|---|---|
| `song_a` 前 30s | 30s | 默认 mixed prompt 把歌唱标成 `Music + Speech`；严格 prompt 改为 `Music`（0–11.31s）+ `Song`（11.31–28.04s） |
| `mixed` 前 30s | 30s | 严格 prompt：`Music + Speech`（0–20.1s）、`SFX`（20.1–21.1s）、`Music + Speech`（21.1–29.9s）；ASR 能转出对白 |
| `mixed` 40s–结尾 | 22.6s | 严格 prompt：`Music + Song`、`Speech`（16.41–18.39s）、`SFX`（18.39–19.39s）；ASR 转出的是歌曲歌词 |
| `song_a` 整首 | 146.8s | 输出与 30s 开头几乎相同；120–150s 单独切窗后才返回另一段内容 |
| `song_b` 整首 | 189.8s | 输出仍只有前 30s 的 4 句歌词 |
| `song_a` 120–150s | 26.8s | 音乐分析正常；歌词出现重复句，可靠性低，需 ASR/歌词检索校验 |

结论：

- 单次有效音频长度约 **30s**；更长输入会被接受，但当前 MLX 路径只利用首个 30s。长音频必须显式切窗。
- 默认 mixed prompt 容易把 `Song` 误判为 `Speech`；必须使用严格定义，并要求结构化输出。
- Omni 能给出粗时间点，但这些时间点不是可靠切点；边界候选由 librosa / VAD / onset 给出，最终是否采用由 Omni 的语义复核和迭代收缩共同决定。
- 歌词 prompt 在纯 Song 上可用，但后段可能出现重复或幻觉；不能直接作为最终歌词，必须走歌词检索/ASR 校验。

已核对的检索入口：

- `/Users/zyaire/.wigolo/plugins/lyrics-net-cn`
- `/Users/zyaire/.wigolo/plugins/flac-music`
- `/Users/zyaire/.wigolo/plugins/so360`
- `wigolo search <lyric> --json`；当前沙盒里因 `~/.wigolo/wigolo.db` 权限无法启动，需在正常环境跑。

## 10. Omni 音频调用（2026-12-11 实测）

音频与视频使用**同一个模型** `Qwen3-Omni-30B-A3B-Instruct`（112 上加载的是 4bit MLX 量化）。当前可用的音频入口不是 8901，而是 112 上已有的 `mlx_vlm` 进程内调用；8901 的 vLLM 只是 README 备选方案，本机未启动。

### 10.1 MLX 音频调用

```python
from mlx_vlm import generate, load
from mlx_vlm.prompt_utils import apply_chat_template

model, processor = load("/Users/zyaire/.omlx/models/Qwen3-Omni-30B-A3B-Instruct-4bit")
prompt = apply_chat_template(
    processor, model.config, prompt_text, num_audios=1
)
out = generate(
    model,
    processor,
    prompt,
    audio=[audio_path],
    max_tokens=1024,
    temperature=0.0,
    top_k=1,
    top_p=0.1,
    verbose=False,
)
```

- 输入统一转成 16k 单声道；`audio=[path]` 接受本地路径。
- 112 上模型加载后峰值约 `20.75GB`；实测 30s 片段推理约 1.1–7.2s。
- **单次有效长度约 30s**：60s、146s、189s 输入都只返回前 30s 内容；必须显式切窗。
- Omni 不提供可靠时间戳；它给出的秒数只能当粗位置，不能直接当切点。

### 10.2 vLLM 备选（未实测）

README 的单卡 vLLM 命令仍可作为未来独立服务方案：

```bash
vllm serve Qwen/Qwen3-Omni-30B-A3B-Instruct \
  --port 8901 \
  --host 127.0.0.1 \
  --dtype bfloat16 \
  --max-model-len 32768 \
  --allowed-local-media-path / \
  -tp 1
```

- `vllm serve` 当前只支持 thinker，不返回语音；本流水线只需要文本。
- `use_audio_in_video` 在 `vllm serve` 不可用；视频与音频必须分开传。
- `--allowed-local-media-path /` 允许 `audio_url` 直接传服务器本地绝对路径。
- 在 8901 启动并通过 `/v1/models` 与真实音频请求验证前，不得把它写成现有入口。

### 10.3 与现有三个端点的关系

| 端点 | 用途 | 是否 Omni 音频入口 |
|---|---|---|
| `192.168.1.112` + SSH `mlx_vlm` | 视频语义与音频理解，权重 `Qwen3-Omni-30B-A3B-Instruct-4bit` | **是，已实测** |
| `192.168.1.112:18088` | `Qwen3.5-2B-4bit` 单帧确认 | 否 |
| `127.0.0.1:8901`（README） | vLLM OpenAI 兼容接口，`audio_url` 输入 | 备选，未启动、未实测 |

### 10.4 音频 prompt 约束

- 混合音频先问“有什么”，要求按 `Speech / Song / Music / SFX / Ambient` 输出，并给出每类的描述与歌词候选；时间戳只作粗参考。
- 歌词使用 README 的专用 prompt：只输出歌词，不加标点、不加解释、按行分隔。
- 片段复核使用 §11.5 的独立 `Segment Verification` prompt；默认 mixed prompt 只做路由，不做“同一首歌/是否夹杂”判断。
- 模型返回必须是可容错解析的 JSON；解析失败时保留原文并标 `unparsed`，不能静默丢弃。
- 精确边界仍由波形 / onset / 能量变化决定，Omni 不承担切点精度。

## 11. 六种 Omni 音频能力与流水线映射

README 的六个 cookbook 不是六个独立模型，也不是每条音频都跑六遍。它们是同一条时间轴上的六种分析视角：先用混合分析路由，再按 segment 的 `kind` 调用对应能力。

| 能力 | 输入 | 输出 | 流水线落点 | 时间戳来源 |
|---|---|---|---|---|
| 语音识别 ASR | Speech / Guide 人声段 | 原文、语言 | Speech meta；Guide 字幕 | ASR + ForcedAligner；Omni ASR 只做文本交叉校验 |
| 语音翻译 S2TT | Speech 段 | 目标语言文本 | 非中文内容的翻译块 | 继承源 cue，不重新对齐 |
| 音乐分析 Music Analysis | Music / BGM 段 | 风格、类型、情绪、节奏、乐器、结构、能量 | Music meta / task；Song 的伴奏描述 | 无精确时间戳；边界由波形 / 场景给出 |
| 声音分析 Sound Analysis | SFX / Ambient 段 | 事件、材质、动作、场景 | SFX meta / task | 无精确时间戳；边界由 onset / 瞬态检测 |
| 音频描述 Audio Caption | 任意段、未知段、整轨 | 详细自然语言描述 | 未知段兜底、整轨摘要、视频环境声 | 无时间戳 |
| 混合音频分析 Mixed Audio Analysis | 30s 滑窗 | `kind + 描述 + 置信度` | 路由第一遍 | 粗时间线只作提示，不作切点 |

### 11.1 执行顺序

```text
probe / 抽双轨
  → 混合音频分析：30s 窗、5s 重叠
  → 波形 / RMS / spectral flux / HPSS / onset 收紧边界
  → 按 kind 路由
       Speech  → ASR + ForcedAligner → Omni ASR 交叉校验 → 可选 S2TT
       Song    → Omni 歌词 → wigolo 检索 → 可选音乐分析
       Music   → Music Analysis
       SFX     → Sound Analysis
       Ambient → Sound Analysis；无法归类时 Audio Caption
  → 合并为一条时间线，只生成 1 个 own task
  → 音频 / 字幕 / task 向量
```

### 11.2 各能力的约束

**ASR**

- 中文默认 prompt：`请将这段中文语音转换为纯文本。`
- 其他语言：`Transcribe the <language> audio into text.`
- 时间戳仍以 ASR + ForcedAligner 为准；Omni 的长音频 ASR 用于交叉校验和文本校正，不单独承担切句。
- 混合音频里只对 `Speech` 段跑 ASR，不对 `Song` / `SFX` 整段跑。

**S2TT**

- 默认 prompt：`Listen to the provided <source_language> speech and produce a translation in <target_language> text.`
- 只在源语言不是目标语言时执行；中文内容默认不翻译，外语内容默认翻译为中文。
- 翻译结果放在原文之后，标 `source_language` / `target_language`；不覆盖原文，不改变 cue 时间。
- 只取 S2TT 的文本输出，不生成目标语言语音；语音输出不属于 wiki 产物。
- Song 歌词翻译不属于 v1；需要时另立任务，不混进 Speech 翻译。

**Music Analysis**

- 输出结构：`genre[]`、`mood[]`、`tempo_bpm`、`meter`、`instruments[]`、`structure[]`、`energy`、`description`。
- `tempo_bpm` 只作参考，不用来切段；需要精确 BPM 时用波形 / librosa 另算。
- 适用于 Music 主 raw、视频 BGM 段、Song 的伴奏描述；不生成歌词。

**Sound Analysis**

- 官方示例 prompt：`What happened in the audio?`
- 输出结构：`events[]`，每项含 `label`、`description`、`material`、`action`、`scene`。
- 不用 ASR；起止时间由 onset / 瞬态 / 能量变化给出，无法精确时标 `approximate`。

**Audio Caption**

- 用于“知道有声音，但归不进 Speech / Song / Music / SFX”的段，或整轨摘要。
- 官方另有 `Qwen3-Omni-30B-A3B-Captioner` 微调 checkpoint，专门做低幻觉详细描述；它不是新的基础模型，但与 Instruct 不是同一份权重。
- 只部署 Instruct 时，用 Instruct + caption prompt 兜底，并在结果里标 `caption_model=instruct`，不能宣称等同 Captioner。
- `Ambient` 不新增 subtype；需要落子 raw 时归入 `SFX`，在 meta 标 `ambient`。

**Mixed Audio Analysis**

- 官方示例 prompt：`判断说话人的国籍和性别，并告诉我音频里出现的音效是什么？`
- 只负责“有什么、大致先后”，不负责精确切点；返回的 segment 时间只作提示。
- 结果是路由表，不是最终 meta；每个 segment 还要走对应的专项能力。
- 混合 pass 不要求歌词；识别到 `Song` 后再单独跑歌词 prompt，避免一个请求同时做路由和转写。

### 11.3 返回结构

```json
{
  "segments": [
    {
      "kind": "Speech",
      "description": "男声中文口播",
      "confidence": 0.92
    },
    {
      "kind": "Song",
      "description": "女声流行歌曲片段",
      "confidence": 0.78
    }
  ]
}
```

```json
{
  "genre": ["pop", "cinematic"],
  "mood": ["warm", "nostalgic"],
  "tempo_bpm": 92,
  "meter": "4/4",
  "instruments": ["piano", "strings", "soft percussion"],
  "structure": ["intro", "verse", "chorus"],
  "energy": "medium",
  "description": "……"
}
```

```json
{
  "events": [
    {
      "label": "door_close",
      "description": "短促的关门声",
      "material": "wood",
      "action": "close",
      "scene": "indoor"
    }
  ]
}
```

### 11.4 不要做的事

- 不要对整轨同时跑六种 prompt；成本高，且 Speech / Song / Music 的输出会互相污染。
- 不要用 Omni 的时间戳切段；切点只认波形 / onset / 对齐结果。
- 不要用 S2TT 覆盖原文；原文永远是 canonical。
- 不要把 Captioner 和 Instruct 当成同一份权重；只部署 Instruct 时必须标注降级。
- 不要在 Song 段用 ASR 作为主歌词来源；ASR 只作兜底。
- 不要在 SFX 段跑 ASR；声音事件用 Sound Analysis + 波形。

### 11.5 片段复核（Segment Verification）

这不是 README 六种 cookbook 之外的第七种模型能力，而是同一份 Omni 上的一个**独立请求任务**：在 librosa 给出候选边界后，判断这个候选是否真的可以晋级。默认 mixed prompt 只做路由，不会自动回答“这段是否连续、是否切换至另一段音乐/歌曲”，必须显式指定复核 prompt。

**输入**

- 候选音频段；单次 `<= 30s`，超过时按 `30s 窗 / 5s overlap` 切窗。
- `expected_kind`：`Song / Music / SFX / Speech`。
- 可选上下文：该段歌词 / ASR 文本、父 raw 的 subtype、相邻候选的 kind。

**官方 prompt 规范**

先按官方 10 个 cookbook 的写法约束，不把规则书写进 prompt（依据：`/Users/zyaire/ToDo/docs/2026-12-10-qwen3-omni-10tasks-implementation-and-prompts.md` §0.3、§6、§12）：

- 媒体项在前、`text` 在后，不写 system prompt。
- 一句祈使句，任务即全部声明；阈值、重试和验收放到下游，不塞进 prompt。
- 结构化输出用“枚举式问法 + 显式字段 + 只输出 JSON”。
- prompt 语言决定输出语言；中文任务用中文 prompt。
- 官方 vLLM 的 `limit_mm_per_prompt={'image':1,'video':3,'audio':3}` 支持最多 3 路 audio，A/B 双音频可行；当前 `mlx_vlm` 端点仍需实测。

**消息载荷**

```python
messages = [{
    "role": "user",
    "content": [
        {"type": "audio", "audio": audio_path},
        {"type": "text", "text": prompt},
    ],
}]
```

**Song 复核 prompt（单窗）**

```text
这段音频是否始终连续，且没有过渡或者切换至另一段不同的音乐或歌曲？只输出 JSON：{"ok": true}
```

Omni 只回答 yes/no。不要让它输出时间戳、`confidence` 或 `evidence`；边界由下一步的 librosa 候选切点试探。也不要把“允许纯音乐间奏”“允许叠加音效”写进这句，这些是下游分类规则，会干扰“是否切换”的判断。

非 Song/Music 候选把“音乐或歌曲”换成对应类型（SFX：声音事件；Speech：说话段），仍然只问连续/切换；kind 由上游路由结果提供，不要让这个 prompt 判断 kind。

**librosa 二分切分（Omni 只做 yes/no）**

```text
verify(interval <= 30s):
  1. Omni(interval) → ok?
       true  → 这段通过
       false → 2
  2. librosa plain 在 interval 内给出候选切点 t1..tn（按 rank_score 排序）
  3. 对 t1：
       left = [start, t1]
       right = [t1, end]
       Omni(left) → left_ok?
       Omni(right) → right_ok?
         - 都 true：再问 A/B(left, right) 是否同一首歌
             - false：t1 是边界，左右分别通过
             - true：再问一次整段 ok?
                 - true：整段通过，t1 只是段落变化
                 - false：换 t2
         - 左 false / 右 true：递归 verify(left)
         - 左 true / 右 false：递归 verify(right)
         - 都 false：换 t2
  4. 深度最多 3 层；仍无解则 unresolved
```

所有切点都来自 librosa；Omni 不提供任何时间。`ok=false` 只说明“这个区间不能整体通过”，不说明换歌在第几秒。二分切分是用 librosa 的候选 t 去试探，直到左右两侧都能被 Omni 判为 yes。

A/B 只用 left 尾部 10s + right 头部 10s，既压住单次 30s 上限，也避免把同一首歌的副歌/间奏变化误切成两首。

**多窗规则**

- `<= 30s`：一个 verify interval。
- `> 30s`：先按 `30s 窗 / 5s overlap` 切窗；每个窗内独立跑上面的二分切分。跨窗边界由 5s overlap 覆盖。
- 某窗 `ok=false` 时，只在该窗内用 librosa 候选切；不要向 Omni 要时间。
- 所有窗都 `ok=true` 只说明窗内通过；跨窗同一性再用 A/B yes/no 或歌词/wigolo 补证。

**判定使用**

- `ok=true`：该区间通过；不因边界宽而拒绝。
- `ok=false`：在该区间内用 librosa 候选切点做二分；直到左右两侧都 `ok=true`。
- 同一区间两次请求结果不一致：标 `unresolved`，或再问一次；不能猜。
- `content_complete` 和 `boundary_valid` 仍由专项解析与 §12.5 判断，不由这个复核 prompt 一次承担。

**跨窗 A/B 复核**

当两窗都像 Song、但没有歌词可做身份确认时，取 A 窗尾部 10s 与 B 窗头部 10s，发一次双音频请求：

```text
你会听到 A、B 两段音频，A 在前，B 在后。A 和 B 是否来自同一首歌？
只输出 JSON：
{"same_song": true}
```

官方 vLLM 的 `limit_mm_per_prompt` 允许最多 3 路 audio，A/B 在官方路径可行；当前 `mlx_vlm` 端点仍需实测。如果只接受单 audio，就退化为逐窗复核 + 歌词连续性 + Music Analysis 描述 + chroma/MFCC 相似度，并把 `identity_confidence` 标低，不能假装已经确认同一首。

## 12. 候选段闭环与正式子 raw 晋级

音频切分采用“先候选、后晋级”，不把第一次切出来的文件直接写进 `raw/`。只有通过验收的候选才分配正式子 raw 编号并进入 analysis 事务。

例外：Guide 的整轨音频、Audio 主 raw 的整轨音频可以直接作为整轨对象落盘，不需要为了“证明整轨是整轨”走候选；但如果同一轨是混合内容，仍要跑候选切分，产生 Song / Music / SFX / Speech 片段。候选闭环只约束这些片段，不约束整轨对象本身。

### 12.1 状态机

```text
routed → refined → parsed → verified → promoted
                    ↘ rejected
                    ↘ unresolved
```

| 状态 | 含义 | 是否进 wiki |
|---|---|---|
| `routed` | Mixed 给出 `kind`、粗区间、置信度 | 否 |
| `refined` | 波形 / onset / VAD / 节拍收紧边界 | 否 |
| `parsed` | 独立解析完成，得到内容 | 否 |
| `verified` | 类型、内容、边界三轴通过 | 否 |
| `promoted` | 已落正式子 raw、meta、向量 | 是 |
| `rejected` | 内容或类型不符 | 否 |
| `unresolved` | 重试耗尽，边界或内容仍不确定 | 否 |

失败候选保留在 `_state/staging/<run_id>/audio_candidates/`，记录失败原因；不写 `raw/`、`meta/`、`index/`。

### 12.2 候选对象

```text
candidate_id       cand_<sha1(parent + kind + rough_start + rough_end)[:12]>
parent_raw         父 raw 文件名
primary_kind       Speech / Song / Music / SFX
overlap_kinds[]    同一区间内的共存类型，如 Speech + Music
rough_start/end    Mixed 给出的粗区间
refined_start/end  波形收紧后的区间
boundary_confidence
parse_window       解析时实际送入的窗口，可略宽于 refined 区间
parse_result
verification       label_match / content_complete / boundary_tight / reasons
attempts
status
subraw_name        promoted 后才有
```

候选阶段**不分配** `<stem>_audio_<kind>_NNNN` 编号；正式编号在晋级时按提交顺序分配，避免失败候选留下空洞。

`Ambient` 不作为 `primary_kind`；需要落子 raw 时用 `primary_kind=SFX`，并在 tags 里标 `ambient`。

### 12.3 边界收紧

特征时间线至少包含：RMS、spectral flux、onset envelope、HPSS（harmonic / percussive）、VAD；有节拍需求时再加 beat / downbeat。

工具选择：

- **librosa（ISC）是唯一的音频特征工具**：已安装，负责 RMS、spectral flux、onset strength、HPSS、beat / tempo 和整段特征曲线；适合离线批处理，和 NumPy / 现有 Python 流水线直接对接。
- **不引入 aubio**：不做第三方 onset 交叉验证；候选段的类型和内容由 Omni 专项解析确认，波形只负责边界。
- **VAD 不由 librosa 提供**：优先复用 ASR 侧 VAD；没有则用 Silero VAD。librosa 的 `effects.split` 只能做能量静音切分，不能替代语音 VAD。
- **ffmpeg 负责最终切音频**：librosa 只算特征和时间点，不用它写切片；正式切片用重新编码，避免 `-c copy` 的关键帧漂移。

这条链路里的“波形收紧边界”就是 librosa：Mixed 只给 `kind + 描述 + 粗位置`，librosa 给 RMS / onset / HPSS / beat 和精确候选边界，Omni 专项解析再确认内容。

长音频不要直接 `librosa.load` 整轨进内存；用 `librosa.stream` 分块，或先用 ffmpeg 按 10 分钟切块、块间留 2s 重叠，再逐块算特征。

| kind | 起点 | 终点 | 吸附与留白 |
|---|---|---|---|
| Speech | VAD 语音起点 | VAD 语音终点 | 向最近停顿扩展，前后各留 150ms；用 ForcedAligner 检查首尾词未被切掉 |
| Song | 起音 / 拍点 / 能量上升 | 衰减 / 拍点 / 能量下降 | 前后各留 0.5–1.0s，保留淡入淡出 |
| Music | 节拍 / 小节 / 能量变化 | 节拍 / 小节 / 能量下降 | 前后各留 1–2s；优先落在小节线 |
| SFX | 瞬态起音 | 衰减结束 | 前后各留 50–100ms |
| Ambient | 场景能量变化 | 场景能量变化 | 不做硬切；边界不确定时标 `low` |

吸附优先级：`VAD > onset > beat/downbeat > 静音边界`。冲突时取最近稳定边界，并记录 `snap_reason`。

### 12.4 独立解析

- 解析窗口 `parse_window` 比最终切点前后各宽 0.3–0.5s，用来避免首尾被切；最终正式切点仍用 `refined_start/end`。
- Speech：ASR + ForcedAligner；Omni ASR 只做交叉校验。
- Song：歌词 prompt；必要时补 Music Analysis；再用 wigolo 检索歌名 / 歌手。
- Music：Music Analysis。
- SFX：Sound Analysis。
- Ambient / 未知：Audio Caption。

解析只针对候选窗口，不重新跑整轨。

### 12.5 三轴验收

“正确”必须同时满足三项：类型、内容、边界有效性。`boundary_tight` 是边界轴内的质量分，不是第四道硬门槛，也不能用来否决一个已经通过 `boundary_valid` 的宽区间。

| 轴 | 检查 | 不通过的处理 |
|---|---|---|
| 类型 `label_match` | 解析出的 kind 与候选 kind 一致；允许 `Speech + Music` 这类共存 | 改标签或扩大窗口重试 |
| 内容 `content_complete` | Speech 文本非空且对齐覆盖足够；Song 有歌词或强音乐特征；Music 有结构化描述；SFX 有事件描述；Ambient 有 caption | 扩窗重试，仍失败则 `rejected` |
| 边界 `boundary_valid` | 起止点不切断词/拍；Song 内没有另一首歌或独立口播；SFX、同一首歌内的纯音乐段允许共存；宽边界只要 Omni 确认同一内容、无致命夹杂，即可通过 | 按失败原因收窄或拆分；无法确认则 `unresolved` |
| 边界 `boundary_tight` | 质量分：Speech ±150ms、Song ±300ms 或 1 拍、Music ±500ms 或 1 小节、SFX ±100ms | 只影响引用精度和排序；不单独拒绝，不覆盖 `boundary_valid` |

Song 的夹杂判定必须区分“允许重叠”和“致命夹杂”：

| 情况 | 判定 | 处理 |
|---|---|---|
| SFX 叠在歌曲上 | 允许 | 记入 `allowed_overlap`，不拆 Song |
| 同一首歌内的纯音乐前奏/间奏/尾奏 | 允许 | 仍属于该 Song |
| 与歌曲一体的说唱/念白 | 允许 | 仍属于该 Song |
| 歌词、旋律、演唱者或编曲明确切换到另一首歌，且持续 >3s | 致命 | Omni 对整段返回 `ok=false`；用 librosa 候选切点二分，左右都 `ok=true` 时才定边界 |
| 与歌曲无关的旁白、广告、对白插入，持续 >0.8s | 致命，但不由连续性问题判断 | 另发一个 `Speech Insert` yes/no；不要塞进“是否切换至另一段音乐/歌曲”的 prompt |

换歌点不是“直接拒绝”的理由。Omni 只回答整段 yes/no，不输出秒数；librosa 给候选切点 t，切成左右两段后分别问 Omni，直到两侧都 `ok=true`。否则两首歌会被混成一个 Song 子 raw，歌词也会串。

补充硬门槛：

- Speech：对齐 cue 覆盖率低于 90%，或首尾出现半词，直接不晋级。
- Song：歌词为空且 Music Analysis 也没有足够特征，不晋级。
- SFX：区间内检测到明显语音，不晋级为 SFX；转 Speech 或标 overlap。
- Music：语音能量占主导时，不晋级为纯 Music。

验收分数只用于排序和排查，不能替代硬门槛：

```text
verification_score = 0.3 * label_match + 0.4 * content_complete + 0.3 * boundary_tight
```

### 12.6 验证职责边界

- 路由用 Mixed prompt，解析用专项 prompt，两者不是同一个请求。
- 片段复核也不是 Mixed prompt：必须用 §11.5 的独立 `Segment Verification` prompt；Mixed 只回答“有什么”，不回答“是不是同一首歌、是否夹杂”。
- 边界候选由 librosa / VAD 给出；语义连贯性、内容完整性和是否夹杂由 Omni 复核。复核不合格时，把原因反馈给 librosa 继续收缩，不把 librosa 的第一次输出当最终边界。
- Omni 专项解析负责类型和内容确认；Speech 的 ForcedAligner、Song 的 wigolo、SFX 的 onset / 衰减只作为边界或身份证据。
- 不引入 aubio 等第三方 onset 工具；Omni 就是验证层，波形只做切点。

### 12.7 重试与晋级

- 最多 3 次；每次按 Omni 的复核失败原因调整：内容不完整则向缺失方向扩窗，区间过宽或夹杂其他内容则收窄或拆分；Speech / SFX 默认 ±1s，Music / Song 默认 ±1 小节或 ±1s。
- 仍失败：内容错标 `rejected`，边界不确定标 `unresolved`；两者都不进 `raw/`。
- 晋级时按顺序分配 `NNNN`，用 ffmpeg 重新编码切出音频，不用 `-c copy`（避免关键帧导致切点漂移）。
- 正式子 raw 的文件、meta、向量、`source` 链接在同一个 analysis 事务里提交；失败整体回滚。
- 父 task 等所有候选到达终态后再生成；只挂 `promoted` 的子 raw，`unresolved` 数量写进父 meta，不写进正文双链。
- `promoted` 后不回填、不降级；发现切错按新 raw 处理，旧子 raw 与旧 task 保持原样。

### 12.8 重叠音频

- 同一区间可以同时有 Speech + BGM，v1 不默认做源分离。
- 候选保留 `primary_kind` 与 `overlap_kinds[]`；验收按 primary kind 做。
- 如果 Speech 和 Music 都需要正式子 raw，允许两个子 raw 使用同一时间区间；两者都写 `source`，并在 `related` 互指。

### 12.9 261130-16 验收

人工标 8–12 个真值段，至少覆盖 Speech、Song、Music、SFX 和重叠段。指标：

- `kind accuracy`：候选类型正确率。
- `boundary IoU`：Speech / SFX ≥ 0.7，Music / Song ≥ 0.6。
- `promotion precision`：晋级为正式子 raw 的段中，人工判定正确的比例 ≥ 0.9。
- `unresolved rate`：≤ 20%；超过则先调特征和阈值，不放松验收。

---

## 13. Video 三类 subtype 的音频流程（2026-12-11 定稿）

本节把 §6 的混合音频规则、§11 的六种能力和 §12 的候选闭环，落到 Video 的三类 subtype。Audio 主 raw 复用同一组原语，差异在 §1–§5。

### 13.1 两条音频链

| 维度 | Guide | Reference / Footage |
|---|---|---|
| 主目的 | 语音转写，校验字幕 | 找出可独立成子 raw 的音频片段 |
| 整轨 | 必落 `<stem>_audio.wav` | 默认不落；命中例外才落 |
| 第一遍 | Omni ASR（30s 窗）；`guide_audio_scan=true` 时加 mixed 扫描 | Omni mixed 扫描（30s 窗） |
| Speech | 不额外切 Speech 片段；整轨就是 Speech 载体 | 离散段切；连续主导时整轨或单段就是载体 |
| Song | `scan=true` 时命中才切 | 命中才切 |
| Music | `scan=true` 时只切独立音乐段；连续 BGM 床不切 | 按内容切；整段音乐合并为 1 个 |
| SFX | `scan=true` 时离散事件才切，有上限 | 离散事件切，有上限 |
| task | 整轨置顶；片段按中点挂章节/附录 | 片段按中点挂 scene/附录；整轨例外时置顶 |

Guide 默认主链路只有整轨 + Omni ASR，不额外切 Speech / Song / Music / SFX 片段。此前“Guide 也切 BGM/SFX”的能力保留为显式开关 `guide_audio_scan=true`：开启后加一次 mixed 扫描，只切独立段，连续 BGM 床不切。

### 13.2 共同前提

1. **双轨用途**：`<stem>_audio.wav` 是 16k 单声道分析轨；正式切片从源视频音轨用 ffmpeg 重新编码，不从分析轨二次转码。
2. **两个窗口**：路由用 30s 窗、5s overlap；ASR 用 30s 窗、1s overlap。30s 是实测单次有效上限，窗只是分析单位，不是最终切点。
3. **窗口不是子 raw**：路由会把一首歌或一段演讲切成多个 30s 候选；必须先按 kind 合并成语义段，再晋级。一个语义段 = 一个子 raw，不是一窗一个子 raw。
4. **全局时间**：窗口内时间统一换算为 `global = window_start + local`；跨窗结果按 §13.5 合并。
5. **边缘**：贴着窗口内部边缘 0.5s 内、且没有被相邻窗确认的段，标 `edge_uncertain`，不得直接晋级；媒体首尾不算内部边缘。
6. **请求分离**：路由用 mixed prompt，专项解析用 ASR / 歌词 / 音乐 / 声音 prompt；不指望一次请求同时完成路由、转写和验证。
7. **一个主 raw 一个 own task**：音频片段都是子 raw，只有 meta，没有 task；片段按时间挂父 task。
8. **顺序**：Guide 音频/字幕先于画面；Reference/Footage 画面时间线先于音频。两者都串行调用 Omni，避免同一 GPU 并发。
9. **不做源分离**：v1 不默认跑 Demucs/UVR；Speech + Music 共存时保留 `overlap_kinds`，允许同区间多个子 raw。
10. **不用 ASR 切 Song/SFX**：ASR 只用于 Speech；Song 用歌词 prompt + wigolo；SFX 用 Sound Analysis + onset。

### 13.3 Guide 音频链

目标：默认得到一份可校验字幕的整轨转写；开启 `guide_audio_scan=true` 时，再把明显的独立 Song / Music / SFX 切出来，不把连续 BGM 床切成一堆碎片。

1. **落整轨**：抽 16k 单声道 `<stem>_audio.wav`，直接作为子 raw 落盘，不走候选；原始采样率/声道由源视频保留，正式片段从源音轨切。
2. **字幕链优先**：已有 sidecar SRT 时以 SRT 为 canonical；没有字幕时，Guide 的音频转写用 Omni ASR（30s 窗级）；只有 task 需要句级时间戳时才补 ASR + ForcedAligner 出 cue。
3. **Omni ASR**：按 30s 窗、1s overlap、step 29s 切窗；最后一窗不足 5s 时向前贴齐到 30s，避免碎窗；`<=30s` 整轨一次。
4. **ASR 拼接**：相邻窗做字符级最长公共子串去重（最小 4 字）；重复段只保留一份；找不到重叠时，在边界 ±1s 内找静音点切开；仍找不到则标 `stitch_uncertain`，保留两段不硬删。
5. **ASR 输出**：`{language, transcript, translation?}`；非中文时附中文翻译，原文仍是 canonical。Guide 的音频转写只到 30s 窗级，不伪造句级时间戳；句级时间以字幕 cue 为准。整段 ASR 失败记 `asr_failed`，不写空转写，也不阻塞 task。
6. **字幕交叉校验**：有 SRT 时，每个 30s 窗把 Omni 转写与同窗字幕文本做归一化相似度；低于 0.6 标 `asr_conflict`，字幕仍为 canonical，冲突写进音频 meta，不覆盖字幕。
7. **可选：mixed 扫描**（仅 `guide_audio_scan=true`）：按 30s/5s 路由窗跑严格 mixed prompt（§10.4），得到 `kind + 粗区间 + description + confidence`；局部时间换算为全局时间，按 §13.5 合并。

**实现注记（2026-12-15，Guide 默认链）**：

- 配置：`providers.yaml` 顶层可选 `omni_asr:`，字段 `ssh_target`、`python`（按 `shlex.split` 解析的命令前缀）、`model_path`、`prompt`、`timeout_sec`、`remote_dir`；未配置时音频子 raw 记 `asr_skipped`，不切窗、不阻塞 Guide。
- 调用：SSH 批量调用 112 的 `mlx_vlm`，一视频只加载一次模型、窗口串行、JSONL 回传；`finally` 清理远端与本地临时目录；错误信息脱敏截断，`raw_output` 仅保留 `results.jsonl` 解析失败原文（≤4000 字符）。
- 拼接：边界去重只处理前窗结尾与后窗开头的后缀-前缀重叠（原始文本、≥4 字），不删窗内重复，不做 NFKC/标点映射；无重叠时在边界 ±1s 找静音点，静音点只作波形参考与边界证据，不据此裁掉任何文字；找不到静音点标 `stitch_uncertain` 并保留两段。
- 音频子 raw meta 正文：`<stem>_audio_meta.md` 的正文由固定 Markdown 段落承载，字段 `状态`（`ok` / `asr_failed` / `asr_skipped`）、`字幕来源`（`sidecar_srt` / `asr` / `none`）、`交叉校验`（`ok` / `asr_conflict` / `no_cues`）、`拼接`（`ok` / `stitch_uncertain`），并附窗口转写、拼接结果、整轨转写与字幕交叉校验表；不新增 frontmatter/meta schema 字段。
- `asr_failed` 只写状态与脱敏错误（及可得的原始返回），不写 `### 整轨转写`；`asr_skipped` 只写状态与未配置说明。
8. **可选：显著性筛子**（仅 `guide_audio_scan=true`）：Guide 只切“独立事件”，不切“背景床”：
   - Song：持续 ≥3s，或整窗只有 Song；切。
   - SFX：单次 ≥0.2s，间隔 <0.3s 的爆发合并；每条视频上限 50；切。
   - Music：只有连续 ≥10s 且该区间 Speech 占比 <20%（片头/片尾/独立配乐）才切；与 Speech 大面积重叠的连续 BGM 标 `music_bed`，不切子 raw。
   - Speech：不切；整轨就是 Speech 载体，字幕/转写已经覆盖。
9. **可选：边界与解析**（仅 `guide_audio_scan=true`）：通过筛子的候选走 §12：librosa 收紧边界 → 专项解析（Song 歌词 + wigolo；Music Analysis；SFX Sound Analysis）→ 三轴验收 → 晋级。
10. **task 挂载**：整轨音频置顶；开启 scan 时，Song/Music/SFX 片段按中点挂到对应内容章节，挂不上的进附录；`music_bed` 只写父 meta 的音频概览，不挂双链。

成本：默认 10 分钟视频约 21 个 ASR 窗；开启 `guide_audio_scan=true` 再加 24 个 mixed 路由窗，约 45 次调用。

### 13.4 Reference / Footage 音频链

目标：从音轨里找出 Speech / Song / Music / SFX，切成可独立引用的语义段；默认不复制整轨。

1. **先画面后音频**：先跑 video-to-prompt 的 timeline 与 KeyFrame；音频扫描排在其后，避免与视频 Omni 抢 GPU。
2. **抽分析轨**：16k 单声道 `<stem>_audio.wav` 仅作分析，不默认作为正式子 raw。
3. **mixed 扫描**：30s 窗、5s overlap；严格 prompt 输出 JSON 数组，字段 `start/end/kinds/description/confidence/approximate`；局部时间换算为全局。
4. **跨窗合并**：同 kind 且 IoU ≥0.5，或间隔 ≤合并阈值，合并为一段；不同 kind 重叠则保留多标签。合并阈值见 §13.5。
5. **整轨例外**：默认不落整轨；满足任一条件才落 `<stem>_audio.wav`（比例为初始值，按 261130-16 校准）：
   - Speech 总时长 ≥10%，且同时存在 Song，或 Music 连续覆盖 ≥30%（Speech+Song / Speech+Music 混合）；
   - Speech 占比 ≥50%（语音为主）；
   - 单一 Music 覆盖 ≥95%（整条就是音乐）。
   整轨例外时，离散 Song/Music/SFX 片段仍切；Speech 只在“离散成段”时切，连续语音不重复切。
6. **Speech**：合并间隔 ≤0.8s，最小时长 2s；连续语音 ≥80% 时不再切，整轨或单个 Speech 段作为载体。离散 Speech 段切子 raw；需要句级时间戳时走 ASR + ForcedAligner，只需要整段文本时用 Omni ASR。
7. **Song**：合并间隔 ≤1.5s，最小时长 3s；一首歌 = 一个子 raw，不按 30s 窗拆成多个子 raw；歌词用 30s 窗解析后合并。相邻 Song 段若间隔 >1.5s，视为两首/两段。
8. **Music**：合并间隔 ≤2.0s，最小时长 5s；连续 Music ≥80% 时合并为一个 Music 子 raw（覆盖整段音乐），不按窗切碎。Music 与 Speech 大面积重叠且不是独立曲目时，作为 Speech 的 `overlap_kinds`，不单独晋级。
9. **SFX**：合并间隔 ≤0.3s，最小时长 0.1s，单条视频上限 100；一个事件 = 一个子 raw；与 Speech/Music 重叠时保留 `overlap_kinds`，起音/衰减清晰才独立晋级。
10. **无候选与失败**：扫描到达终态但没有可晋级片段时，父 meta 记 `audio: none`；无音轨记 `audio: absent`；扫描整体失败记 `audio: scan_failed`，不能伪装成 `none`。三种情况都按失败策略处理，不能因为“没有音频片段”永远阻塞 task。
11. **边界与解析**：全部候选走 §12；Speech → ASR（需要句级时加 ForcedAligner）；Song → 歌词 + wigolo；Music → Music Analysis；SFX → Sound Analysis；Ambient → SFX + `ambient` 标签或 Caption 兜底。
12. **task 挂载**：整轨例外时置顶；片段按中点挂到 scene，挂不上的进附录；未晋级候选不挂。

### 13.5 合并、粒度与去重

| kind | 跨窗合并 | 最小正式段 | 单条上限 | 子 raw 单位 |
|---|---:|---:|---:|---|
| Speech | IoU ≥0.5 或间隔 ≤0.8s | 2s | 200 | 一个连续语音块 |
| Song | IoU ≥0.5 或间隔 ≤1.5s | 3s | 50 | 一首歌/一个歌曲段 |
| Music | IoU ≥0.5 或间隔 ≤2.0s | 5s | 50 | 一个连续音乐段 |
| SFX | IoU ≥0.5 或间隔 ≤0.3s | 0.1s | 100 | 一个声音事件 |

补充规则：

- 路由返回的 30s 片段先合并，再晋级；禁止一窗一个子 raw。
- 同段同时出现 Speech/Song：先跑歌词 prompt；有 ≥2 行歌词或 ≥20 字歌词 → primary Song；否则 primary Speech，Song 作为 `overlap_kinds`。
- 同段同时出现 Music/Speech：Speech 可懂时 primary Speech；Music 只在独立曲目或 ≥10s 纯器乐段时单独晋级。
- 同段同时出现 SFX/任何：SFX 起音和衰减清晰才单独晋级；否则并入 `overlap_kinds`。
- 同一首歌跨多个 30s 窗：歌词按窗解析后按重复句去重；身份只查一次，不每窗查一次。
- 覆盖整轨 ≥95% 的片段：复用 `<stem>_audio.wav`，meta 标 `storage: shared_full_track`，不重复落盘。

### 13.6 边界收紧与三轴验收

通用规则见 §12.3 / §12.5；Video 音频只补以下约束：

| kind | 起点 | 终点 | 容差 | 硬门槛 |
|---|---|---|---|---|
| Speech | VAD/能量起点 | VAD/能量终点 | ±150ms | 转写为空或与字幕严重冲突 → 不晋级；有 ForcedAligner 时覆盖率 <90% 或首尾半词 → 不晋级 |
| Song | 起音/拍点/能量上升 | 衰减/拍点/能量下降 | ±300ms 或 1 拍 | 歌词为空 → 不晋级为 Song；有强音乐特征但无歌词 → 改判 Music |
| Music | 小节/能量变化 | 小节/能量下降 | ±500ms 或 1 小节 | 歌词 prompt 返回 ≥2 行或 ≥20 字 → 改判 Song；语音能量主导且非独立曲目 → 不晋级为纯 Music |
| SFX | 瞬态起音 | 衰减结束 | ±100ms | 区间内明显语音且无清晰瞬态 → 不晋级为 SFX |

- 解析窗口比正式切点前后各宽 0.3–0.5s；正式切点仍用 `refined_start/end`。
- Speech 行的“对齐覆盖率”只适用于需要 ForcedAligner 的 Speech 子 raw；Guide 的整轨 Omni ASR 不适用这一条。
- 边缘未确认、边界容差不过、专项解析与 kind 不符：按 §12.7 最多重试 3 次；仍失败标 `rejected` 或 `unresolved`。
- 只有 `label_match + content_complete + boundary_tight` 全过才 `promoted`；promoted 才分配 `NNNN` 并进入 analysis 事务。
- 失败候选留在 `_state/staging/<run_id>/audio_candidates/`，父 task 不挂；父 meta 记数量。

### 13.7 专项解析输出

| kind | 调用 | 输出 | 时间戳 |
|---|---|---|---|
| Speech | Omni ASR；需要句级时 ASR + ForcedAligner | `language/transcript/translation?` | 句级只认 ForcedAligner / 字幕 cue |
| Song | Omni 歌词 → wigolo（lyrics-net-cn / flac-music / so360）→ Tavily | `lyrics/title?/artist?/album?/confidence/source` | 不写时间戳；身份低置信标“未知” |
| Music | Omni Music Analysis + librosa tempo | `genre/mood/tempo_bpm/meter/instruments/structure/energy/description` | 边界来自波形；BPM 不用于切段 |
| SFX | Omni Sound Analysis | `events[label/description/material/action/scene]` | onset/衰减；不确定标 `approximate` |
| Ambient | Sound Analysis；无法归类用 Caption | `description/tags[ambient]` | 边界不确定标 `low` |

- Speech 翻译只对非中文 Speech 执行，原文保留，翻译附后；Song 歌词翻译不属于 v1。
- §12.4 的“Speech 用 ASR + ForcedAligner”只针对需要句级时间的 Speech 子 raw；只需要整段文本时用 Omni ASR，Guide 整轨属于后者。
- Song 身份只查一次；候选必须用时長/歌手/专辑/歌词重合度交叉验证；低置信不猜。
- Music 的 `tempo_bpm` 以 librosa 为准，Omni 给的值只作参考。
- SFX 不用 ASR；不把 BGM 当 SFX。

### 13.8 父 task 挂载

- 一个视频只有一个 own task；所有音频片段都是子 raw，没有自己的 task。
- 命名：整轨 `<stem>_audio.wav`；片段 `<stem>_audio_<speech|song|music|sfx>_NNNN.wav`；片段保留源采样率/声道，不转 16k。
- Guide：整轨音频置顶；开启 scan 时，Song/Music/SFX 片段按中点挂到内容章节，挂不上的进 `## 音频片段` 附录；连续 BGM 床只写父 meta 的 `## 音频概览`，不挂双链。
- Reference/Footage：整轨例外时置顶；片段按中点挂到 scene；挂不上的进附录；未晋级候选不挂。
- 父 meta 的 `## 音频概览` 由候选时间线确定性生成：各 kind 的数量、总时长、promoted/rejected/unresolved；不调用 LLM。
- Guide 没有字幕、只能用 Omni ASR 时，task 增加 `## 音频转写`，按 30s 窗口标题组织；有字幕时以字幕章节为准，不重复贴转写。
  - **过渡例外（2026-12-15，Guide 默认链）**：本轮无 SRT 的 Guide 仍保留现有 ASR 出 cue 链路并生成 Guide 章节与 `## 字幕全文`，Omni ASR 只做整轨转写与交叉校验写入音频子 raw meta，**不新增** `## 音频转写`；该章节规则保留给未来“仅 Omni ASR 出字幕、不再走现有 ASR 链”的场景。
- task 生成门槛：所有音频候选到达终态（`promoted/rejected/unresolved/no_candidate`）后才生成；task 不可变，生成后不回填、不降级。

### 13.9 默认参数与开关

| 参数 | 默认 | 说明 |
|---|---|---|
| `audio.analysis.sample_rate` | 16000 | 分析轨；正式切片保留源采样率/声道 |
| `audio.routing.window_seconds` | 30 | Omni 单次有效上限 |
| `audio.routing.overlap_seconds` | 5 | 路由窗重叠，待真实样本校准 |
| `audio.routing.edge_margin` | 0.5s | 内部窗边缘不确定区 |
| `audio.asr.window_seconds` | 30 | Guide / Speech ASR |
| `audio.asr.overlap_seconds` | 1 | 只用于拼接，不用于路由 |
| `audio.asr.stitch_lcs_min` | 4 字 | 字符级去重最小重叠 |
| `audio.asr.conflict_similarity` | 0.6 | 与字幕交叉校验的告警阈值 |
| `guide.audio_scan` | false | true = 加 mixed 扫描并切独立 Song/Music/SFX；连续 BGM 床仍不切 |
| `guide.music_bed` | drop | 连续 BGM 床不晋级 |
| `guide.max_sfx` | 50 | 防止教程音效爆炸 |
| `reference.keep_full_track` | auto | 按 §13.4 的例外规则 |
| `reference.max_sfx` | 100 | 防止环境声爆炸 |
| `audio.verify.retries` | 3 | 扩窗重试 |
| `audio.promote.codec` | pcm_s16le | 保留源采样率/声道 |
| `audio.concurrency` | 1 | 20.75GB 峰值，v1 不并发 |

### 13.10 本切片验收

1. **Guide 默认（scan=false）**：整轨 + Omni ASR；不产生 Song/Music/SFX 子 raw；task 只有整轨。
2. **Guide + 连续 BGM（scan=true）**：整轨 + ASR；连续 BGM 不产生 Music 子 raw；独立 Song/SFX 能切出。
3. **Guide 无 BGM**：整轨 + ASR；无音频片段；task 不出现空章节。
4. **Reference 混合**：整轨例外 + Speech/Song/Music/SFX 至少各 1；片段按 scene 挂载。
5. **Footage 环境声**：无整轨；SFX/Ambient 片段；task 仍生成。
6. **261130-16**：人工标 8–12 段；promotion precision ≥0.9；Speech/SFX boundary IoU ≥0.7，Song/Music ≥0.6；unresolved ≤20%。
7. **窗口边界**：29s、31s、60s、61s、10min 各 1；不出现一窗一个子 raw、不出现同一首歌重复子 raw。
8. **失败路径**：边缘未确认、歌词为空、SFX 内有语音、连续 BGM 床，均不得晋级；task 不挂未晋级项。
9. **P2 完成口径**：Guide 音频链 + Reference/Footage 音频链都通过真实模型验收，P2 才算整体完成；单测只算代码闭环。
