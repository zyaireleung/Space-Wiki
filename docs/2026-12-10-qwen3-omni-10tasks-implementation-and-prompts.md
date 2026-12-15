---
title: Qwen3-Omni 十项多模态任务：实现机制与 Prompt 全解
date: 2026-12-10
source: QwenLM/Qwen3-Omni cookbooks（main 分支，2026-12-10 抓取）
scope: 语音识别 / 语音翻译 / 音乐分析 / 声音分析 / 音频描述 / 混合音频分析 / OCR / 视频描述 / 视频导航 / 视频场景切换
---

# Qwen3-Omni 十项多模态任务：实现机制与 Prompt 全解

> 本文不是对 README 的转述。10 个 cookbook notebook 已逐一下载，抽取了其中的 **markdown 说明、代码单元、以及执行时留下的真实输出**（含模型实际吐出的文本）。因此下面每个任务的 prompt 是原文照抄，每条"实测输出"都是 notebook 里真实跑出来的结果，不是示意。

---

## 0. 先说结论：这十项任务共享同一套推理骨架

十个 notebook 的前两个代码单元**完全相同**，只有最后两三格换掉输入文件路径和那一句 prompt。这意味着：

> 十项"能力"不是十套管线，而是 **同一个 any-to-any 模型 + 不同的消息载荷（带哪种媒体）+ 一句任务指令**。

这是理解全文的前提。骨架如下。

### 0.1 环境与后端选择

```python
import os
os.environ['VLLM_USE_V1'] = '0'                      # vLLM V1 引擎不支持 Qwen3-Omni
os.environ['VLLM_WORKER_MULTIPROC_METHOD'] = 'spawn'
os.environ["VLLM_LOGGING_LEVEL"] = "ERROR"
os.environ['CUDA_VISIBLE_DEVICES'] = "0"

MODEL_PATH = "Qwen/Qwen3-Omni-30B-A3B-Instruct"      # Thinking / Captioner 注解掉，换行即可
USE_TRANSFORMERS = False                             # 十个 cookbook 全部默认走 vLLM
TRANSFORMERS_USE_FLASH_ATTN2 = True
USE_AUDIO_IN_VIDEO = True
RETURN_AUDIO = False                                 # 十个 cookbook 全部关闭语音输出
```

模型分三种，选择对应的任务类型：

| 模型 | 结构 | 能力 | 适用 |
|---|---|---|---|
| `Qwen3-Omni-30B-A3B-Instruct` | Thinker + Talker | 音/视/图/文输入，**文本 + 语音**输出 | 本文十个任务默认 |
| `Qwen3-Omni-30B-A3B-Thinking` | 仅 Thinker | 多模态输入，**仅文本**输出，带思维链 | 复杂推理型任务 |
| `Qwen3-Omni-30B-A3B-Captioner` | Thinker（下游微调） | 音频输入 → 极细粒度、低幻觉描述 | 音频描述专项（见 §5 末） |

### 0.2 双后端推理函数（notebook 原样）

```python
def _load_model_processor():
    if USE_TRANSFORMERS:
        from transformers import Qwen3OmniMoeForConditionalGeneration
        if TRANSFORMERS_USE_FLASH_ATTN2:
            model = Qwen3OmniMoeForConditionalGeneration.from_pretrained(
                MODEL_PATH, dtype='auto',
                attn_implementation='flash_attention_2', device_map="auto")
        else:
            model = Qwen3OmniMoeForConditionalGeneration.from_pretrained(
                MODEL_PATH, device_map="auto", dtype='auto')
    else:
        from vllm import LLM
        model = LLM(
            model=MODEL_PATH, trust_remote_code=True, gpu_memory_utilization=0.95,
            tensor_parallel_size=torch.cuda.device_count(),
            limit_mm_per_prompt={'image': 1, 'video': 3, 'audio': 3},
            max_num_seqs=1, max_model_len=32768, seed=1234)
    processor = Qwen3OmniMoeProcessor.from_pretrained(MODEL_PATH)
    return model, processor

def run_model(model, processor, messages, return_audio, use_audio_in_video):
    if USE_TRANSFORMERS:
        # ① chat template：把 content 列表渲染成带 <|audio_bos|>… 占位符的文本
        text = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        # ② 媒体解析：URL / 本地路径 / base64 统一解码成 numpy 数组与帧列表
        audios, images, videos = process_mm_info(messages, use_audio_in_video=use_audio_in_video)
        inputs = processor(text=text, audio=audios, images=images, videos=videos,
                           return_tensors="pt", padding=True,
                           use_audio_in_video=use_audio_in_video)
        inputs = inputs.to(model.device).to(model.dtype)
        text_ids, audio = model.generate(**inputs,
                                         thinker_return_dict_in_generate=True,
                                         thinker_max_new_tokens=8192,
                                         thinker_do_sample=False,      # 贪婪解码
                                         speaker="Ethan",              # 只在要语音输出时生效
                                         use_audio_in_video=use_audio_in_video,
                                         return_audio=return_audio)
        response = processor.batch_decode(
            text_ids.sequences[:, inputs["input_ids"].shape[1]:],
            skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
        return response, audio
    else:
        from vllm import SamplingParams
        # 近似贪婪：top_k=1 等价于取最高概率 token，temperature/top_p 实际不起作用
        sampling_params = SamplingParams(temperature=1e-2, top_p=0.1, top_k=1, max_tokens=8192)
        text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        audios, images, videos = process_mm_info(messages, use_audio_in_video=use_audio_in_video)
        inputs = {'prompt': text, 'multi_modal_data': {},
                  "mm_processor_kwargs": {"use_audio_in_video": use_audio_in_video}}
        if images is not None: inputs['multi_modal_data']['image'] = images
        if videos is not None: inputs['multi_modal_data']['video'] = videos
        if audios is not None: inputs['multi_modal_data']['audio'] = audios
        outputs = model.generate(inputs, sampling_params=sampling_params)
        return outputs[0].outputs[0].text, None
```

**三个必须理解的点：**

1. **`process_mm_info()` 是真正的"多模态入口"。** 它做三件事：按 `type` 分拣内容项；把 `audio` 解成 16 kHz 单声道 numpy 数组、`image` 解成 RGB 数组、`video` 解成帧序列；当 `use_audio_in_video=True` 时还会把视频音轨抽出来按时间戳与帧对齐（产生 `mrope` 三轴位置编码所需的时序关系）。URL、本地路径、base64 都走同一条路径，所以十项任务在"喂数据"上没有差异。
2. **`apply_chat_template()` 先于媒体解析。** 文本模板里只留 `type` 占位符，真正的张量在 `processor(...)` 阶段才拼进去。这也是为什么改 prompt 只改 `messages` 里的 `text` 字段，不需要动任何处理逻辑。
3. **`use_audio_in_video` 必须三步同值**：`process_mm_info` → `processor(...)` / `mm_processor_kwargs` → `generate(...)`。README 明确警告，多轮对话中这一步不一致会得到异常结果。

### 0.3 消息载荷的通用形状

```python
messages = [
    {
        "role": "user",
        "content": [
            {"type": "audio",  "audio": audio_path},   # 或 "image" / "video"
            {"type": "text",   "text": "在这里放那一句任务指令"},
        ]
    }
]
```

**媒体项在前、文本项在后**——十个 notebook 无一例外。这不是风格问题：chat template 会把媒体占位符渲染在指令之前，模型是"先看到/听到东西，再读到要求做什么"。

**十个 notebook 都没有写 system prompt。** 唯一出现 system prompt 的场景是 README 的语音对话（§11 详述），因为那是给 Talker 做朗读约束用的，纯文本输出任务不需要。

### 0.4 统一的采样策略

| 后端 | 参数 | 实际效果 |
|---|---|---|
| vLLM | `temperature=1e-2, top_p=0.1, top_k=1, max_tokens=8192` | `top_k=1` 直接退化为**贪心解码**，温度与 top_p 无从生效 |
| Transformers | `thinker_do_sample=False, thinker_max_new_tokens=8192` | 同样是贪婪解码 |

**这不是随手写的。** ASR / OCR / 翻译这三类任务要求可复现、要少幻觉、要严格贴合输入的音/字，任何采样随机性都是害处。所以官方在全部十项里锁死了确定性解码。若要做多人格/多候选的场景（如音乐乐评生成），这里是唯一该动的地方。

---

## 1. 语音识别（Speech Recognition, ASR）

- **Notebook**：[speech_recognition.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/speech_recognition.ipynb)
- **输入**：纯音频（`asr_zh.wav` / `asr_en.wav` / `asr_fr.wav`）
- **输出**：纯文本转写

### 实现机制

音频经 `process_mm_info` 解码为 16 kHz 单声道波形，交给音频编码器（AuT，Audio Transformer，Qwen3-Omni 预训练阶段用大规模音频做通用表征学习的那部分），投影进 Thinker 的 token 空间，与文本指令一起走 MoE 主干。**没有独立 ASR 头、没有 CTC、没有强制对齐**——转写就是"给定音频 + '转成文本' 的指令，自回归生成字符"。

notebook 里额外用 `librosa` + `audioread.ffdec.FFmpegAudioFile` 只为在 notebook 里**回放**音频给人核对，不参与推理：

```python
display(Audio(librosa.load(audioread.ffdec.FFmpegAudioFile(audio_path), sr=16000)[0], rate=16000))
```

### Prompt（三条，原文）

```text
请将这段中文语音转换为纯文本。
```
```text
Transcribe the English audio into text.
```
```text
Transcribe the French audio into text.
```

### 实测输出

| 语种 | 输出 |
|---|---|
| 中文 | `甚至出现交易几乎停滞的情况。` |
| 英文 | `Mhm. Oh yeah, yeah. He wasn't even that big when I started listening to him, but and his solo music didn't overly well, but he did very well when he started writing for other people.` |
| 法文 | `Bien, on va passer à des questions un peu plus générales. Pour toi, quelle a été l'opportunité qui t'a conduit à t'impliquer dans l'industrie du doublage en fait?` |

### 要点

- **语言不需要声明。** 三个 prompt 只改语种形容词，模型自动识别并保持原语种输出；中文那条甚至没提"中文"以外的任何约束。
- **口语填充词会保留**（英文的 `Mhm.`、法文的 `Bien,`）。这是"逐字转写"而非"清洗后转写"。要干净文本，得在 prompt 里加约束（如 `去除语气词与重复`），cookbook 未做。
- **输出是模型自己判断的断句**，不含时间戳。需要时间戳就得外接强制对齐（如 WhisperX / Qwen3-ForcedAligner），Omni 本身不产出。
- 长音频：README 说该能力支持"长音频"，但 cookbook 里三条样本都很短；真正做长音频切分的是上层工程问题（切片 + 拼接 + 边界去重）。

---

## 2. 语音翻译（Speech Translation, S2TT / S2ST）

- **Notebook**：[speech_translation.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/speech_translation.ipynb)
- **输入**：源语种音频
- **输出**：目标语种**文本**（cookbook 配置）；架构上支持直接输出目标语种**语音**

### 实现机制

**与 ASR 走完全相同的路径**，唯一的差别是 prompt 里的动词从 "Transcribe" 变成了 "translate/produce a translation"。也就是说，"识别"和"翻译"在这个模型里不是两套模块，而是同一个"音频 → 文本"生成过程的两种指令：

- ASR = 音频 → 同语种文本
- S2TT = 音频 → 异语种文本（**不经中间文本、端到端**，没有"先 ASR 再 MT"的两段式误差累积）

S2ST（语音 → 语音）在 Instruct 模型里是**原生支持**的：Talker 直接生成声学 token（多码本设计，把延迟压到最低）。但这条路径在 notebook 里被关掉了：

```python
RETURN_AUDIO = False
```

要开启就改 `RETURN_AUDIO = True`，并从 `Ethan / Chelsie / Aiden` 三个音色里选（默认 Ethan），此时 Talker 收到的是 Thinker 产出的文本，再转成目标语种语音。

### Prompt（三条，原文）

```text
Listen to the provided Chinese speech and produce a translation in English text.
```
```text
Listen to the provided English speech and produce a translation in Chinese text.
```
```text
Listen to the provided French speech and produce a translation in English text.
```

句式模板：`Listen to the provided {源语种} speech and produce a translation in {目标语种} text.`

### 实测输出

| 方向 | 输出 |
|---|---|
| 中 → 英 | `There was even a situation where trading almost stalled.` |
| 英 → 中 | `嗯,是啊,是啊,我开始听他的时候他还没那么大,他的个人音乐也没那么成功,但他开始为别人写歌的时候就非常成功了。` |
| 法 → 英 | `Well, we're going to move on to some more general questions. For you, what was the opportunity that led you to get involved in the dubbing industry?` |

### 要点

- **方向必须显式写。** 三个 prompt 都是 `{源} → {目标}` 双端写死。只写 "translate to English" 也能用，但官方样例选择了把源语种也说明——这对 19 种语音输入语言的选择有稳定作用。
- **口语风格被保留并"本地化"**：英译中的结果带着 `嗯,是啊,是啊`，说明模型不是做书面润色，而是保留口语节奏。要书面化需额外约束。
- **prompt 里写了 `in English text` / `in Chinese text`**，`text` 这个词不是废话——它把输出模态钉在文本上，避免模型顺手启动 Talker。如果真要语音输出，把这句改成 `...and speak the translation in English`。

---

## 3. 音乐分析（Music Analysis）

- **Notebook**：[music_analysis.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/music_analysis.ipynb)
- **输入**：音乐音频（`音乐风格-调性.mp3` / `37573.mp3` / `353349.mp3`）
- **输出**：风格、节奏、动态、情绪、乐器、场景推测等自由文本

### 实现机制

与 ASR **同一条前向路径**——音频编码后进 Thinker，生成文本。差别全在 prompt 的**提问维度**上。

这带来一个关键工程事实：**音乐分析没有专用的声学特征提取，没有 BPM 检测器、没有和弦识别器、没有乐器分类器。** 所有结论（"约 138 BPM"、"four-on-the-floor"、"Trance"）都是模型直接从波形表征到自然语言的端到端推断。这既是它的优势（一个模型不用串联多个专用模型），也是它的局限（细粒度音高/和声/精确 BPM 不如专用工具准确）。

### Prompt（三条，原文）

第一条给的是最粗的问法，用来测风格判断：

```text
请分析这是什么风格的音乐？
```

第二条是"多维展开"式问法，一条 prompt 里塞了 5 个维度：

```text
Describe the style, rhythm, dynamics, and expressed emotions of this piece of music. Identify the instruments used and suggest possible scenarios from which this music might originate.
```

第三条要"乐评"体裁 + 乐器协作分析：

```text
Write an appreciative description for this piece of music. Identifying its style and genre. Analyze the collaborative patterns of different instruments in audio and explain their impact on the overall atmosphere.
```

### 实测输出

**① 中文短问 → 民谣**

> 这首音乐的风格是**民谣 (Folk)**。
> 具体来说，它具有以下特点：
> 1. **乐器**：主要使用一把原声吉他进行伴奏，这是民谣音乐最典型的配置。
> 2. **人声**：演唱者是一位女歌手，声音清澈、真挚，情感表达直接，没有过多的修饰。
> 3. **节奏与旋律**：节奏舒缓，旋律简单、优美且易于传唱，注重歌词和情感的表达。
> 4. **氛围**：整体氛围安静、内省，带有一种淡淡的忧伤和思念感…
> 这种风格也常被称为**校园民谣**或**独立民谣**…

**② 五维展开 → Trance，且带出了具体数字**

> ### **Style**
> This is an energetic and uplifting piece of **Trance music**, characteristic of the late 1990s or early 2000s. It features a classic structure with a build-up, a central "drop" with a driving beat, and a breakdown section…
> ### **Rhythm**
> The rhythm is defined by a **four-on-the-floor** beat… The tempo is fast, approximately **138 BPM**…
> ### **Dynamics**
> The dynamics are highly structured and dramatic, following a classic trance arc: **Build-up** → **Climax (Drop)** → **Breakdown** → **Final Build-up and Climax**…

**③ 乐评体裁 → Indie Folk + 乐器协作**

> This is a beautifully crafted piece of **Indie Folk** or **Singer-Songwriter** music…
> 1. **Acoustic Guitar**：This is the song's backbone. It provides a steady, rhythmic strumming pattern that grounds the track and propels the narrative forward…
> 2. **Piano**：The piano is the song's primary melodic and harmonic voice. It enters early with a simple, melancholic chord progression that sets the nostalgic tone…

### 要点

- **详略由 prompt 的维度数决定，不由参数决定。** 同一模型，一句话问出的是"风格 + 4 条特点"，五维问法问出的是带小节标题的结构化乐评。想做"音乐打标"就照 ② 的维度逐条具名。
- **输出语言跟随 prompt 语言**（中文问 → 中文答；英文问 → 英文答）。要中文结果就别用英文 prompt，反过来也一样。
- **会自发给出 BPM 数值与年代**，但这是估计值而非测量值——合适用于标签/检索，不适合用于工程上需要精确节拍对齐的场合。
- **markdown 标题（`### **Style**`）会在纯文本输出时照常出现**。若下游要结构化数据，建议改为要求 JSON（参考 §6 第 2 条，模型对 JSON 请求响应良好）；若要语音朗读，必须加官方 system prompt 抑制格式（§11）。

---

## 4. 声音分析（Sound Analysis / 环境音理解）

- **Notebook**：[sound_analysis.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/sound_analysis.ipynb)
- **输入**：音效/环境音（`sound1.wav` / `sound2.mp3` / `sound3.mp3`）
- **输出**：事件识别、场景推断

### 实现机制

同一条前向路径。任务本质是**音频事件识别（AED）+ 场景常识推理**，但同样没有专用分类头，是端到端生成。

注意这三条样本的**难度是递进的**：第一条要"发生了什么"（事件层），第二条要"这是什么声音、什么场景会出现"（物体层 + 常识层），第三条是 `Guess where I am?`（**纯场景推断，不给任何选项**）。

### Prompt（三条，原文）

```text
What happened in the audio?
```
```text
What is this sound? In what kind of situation might it occur?
```
```text
Guess where I am?
```

### 实测输出

**① `What happened in the audio?` → 一句话，极简**

> A dog is barking and growling aggressively.

**② `What is this sound? In what kind of situation might it occur?` → 命名 + 场景定位**

> This sound is an **alarm clock**.
> It is a classic, high-pitched, electronic beeping sound used to wake someone up in the morning. This sound would typically occur in a quiet, private setting like a bedroom, where someone has set the alarm to wake them up at a specific time.

**③ `Guess where I am?` → 推断 + 证据链**

> Based on the sounds in the audio, you are most likely at a **construction site** or a **factory**.
> The key sounds that lead to this conclusion are:
> *   **Hammering**：The loud, rhythmic banging sounds are characteristic of someone using a sledgehammer or a pile driver.
> *   **Heavy Machinery**：The constant, low-frequency rumbling and clanking in the background suggest the presence of large equipment like a bulldozer, excavator, or a conveyor belt system.
> The combination of these sounds strongly indicates an industrial or construction environment.

### 要点

- **`What happened` 与 `Guess where I am?` 的答案长度差 10 倍以上。** 开放式、需要推理的问法（"猜我在哪"）会自动激活"结论 + 证据"的回答结构；封闭式问法只给事实。这是控制输出粒度最便宜的手段，比调 `max_tokens` 有效得多。
- **`Guess` 这个词很关键。** 它把任务变成"允许不确定的推断"，模型因此给出"most likely"并附理由；如果换成 `Where am I?` 会得到更武断的单一答案，且没有证据链。
- **多个声源能同时处理**（锤击 + 重型机械 + 低频轰鸣），不是单标签分类。

---

## 5. 音频描述（Audio Caption）

- **Notebook**：[audio_caption.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/audio_caption.ipynb)
- **输入**：任意音频（`caption1/2/3.mp3`：施工声、民谣人声、卧室独白 + 环境乐）
- **输出**：长段落、高密度的音频描述

### 实现机制

同一前向路径，但这条线的产物形态与其他音频任务**根本不同**：输出不是"标签"或"结论"，而是**几分钟可读的连续散文**，包含时长、录音环境、声源层级、混音关系、甚至情绪推断。

这就是 README 强调的"**Detailed Audio Captioner**"能力：Qwen3-Omni-30B-A3B-Captioner 是一个从 Instruct 微调出来的下游模型，专门做"通用、极细、低幻觉"的音频描述，填补开源社区在这块的空白。它只含 Thinker（音频进、文本出）。

**与本节 cookbook 的区别要说清：** `audio_caption.ipynb` 里跑的是 **Instruct** 模型（`MODEL_PATH = "Qwen/Qwen3-Omni-30B-A3B-Instruct"`），靠 prompt 触发描述行为；专门的 Captioner 模型另有一个 cookbook（`omni_captioner.ipynb`），幻觉更低、细节更多。要做批量音频描述，用 Captioner；要一条管线兼顾所有任务，用 Instruct + 下面这些 prompt。

### Prompt（三条，原文）

三条 prompt 的差异只有**措辞**，都在要"详细"：

```text
Give the detailed description of the audio.
```
```text
Please provide a detailed description of the audio.
```
```text
Give a thorough description of the audio.
```

### 实测输出（第一条，截取）

> The audio clip is a 21-second, high-fidelity field recording capturing the intense, layered soundscape of a busy industrial or construction site. The recording is dominated by the powerful, rhythmic pounding of a pneumatic jackhammer, its percussive impacts sharp and metallic, occurring in irregular bursts that suggest manual operation. These impacts are accompanied by a constant, low-frequency hum from heavy machinery—likely a diesel engine—providing a steady background drone.
> At the start, a brief, high-pitched metallic squeal is heard, possibly from a piece of equipment being engaged or adjusted. As the jackhammer work progresses, the soundscape becomes increasingly complex… Around the 12-second mark, a new sound emerges—a high-pitched, continuous whine, characteristic of a power saw or grinder cutting through hard material…
> Throughout, the recording is marked by pronounced reverberation and echo, suggesting the action is taking place in a large, enclosed, or semi-enclosed space with hard, reflective surfaces…

第三条（`thorough`）的输出同样包含歌词摘录：

> …She sings in English, with lyrics that include phrases like "I wonder why," "live a lie," "walk alone," "one day night," "the moonlight," and "I know I meet the end of light."…
> Throughout the clip, a soft, ethereal ambient music track plays in the background. The music features a high-pitched, breathy female vocal line with heavy reverb and delay… The music is mixed at a lower volume than the speech, serving as an emotional underscore rather than a dominant element.

### 要点

- **三种措辞得到的结构高度一致**：`时长 + 录音质量 + 声源层级 + 时间推进 + 空间/混响推断`。说明这是模型在描述任务上的稳定先验，不依赖某一个特定词。
- **会给相对时间锚点**（"Around the 12-second mark"），但这是估计。要精确时间码仍需外部对齐。
- **会主动判断"混音关系"**（音乐音量低于人声、作为情绪底衬），这是 ASR/声音分析类 prompt 不会给出的信息——**描述型 prompt 天然带出"层次 + 关系"**，这就是为什么做素材理解时应该用 caption 而不是 multiple-choice 式提问。
- **歌词能摘出来但不保证完整**。做歌词转写请用 ASR prompt（§1），不要指望 caption。
- 建议：批量生产描述时，用 Captioner 模型 + 最简单的 `Give the detailed description of the audio.`（避免 prompt 变体带来格式漂移）。

---

## 6. 混合音频分析（Mixed Audio Analysis）

- **Notebook**：[mixed_audio_analysis.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/mixed_audio_analysis.ipynb)
- **输入**：语音 + 音乐 + 环境音叠加的混合音频（`mixed_audio1.mp3` / `mixed_audio2.mp3`）
- **输出**：多要素拆解（说话人属性 + 音效 + 乐器）

### 实现机制

同一前向路径，但这是对"**分层解耦能力**"的直接考验：模型必须从一条混合波形里分别说出"谁在说话（国籍/性别）"和"背景里有什么音效"。

**关键点：它是"一次前向、一段文本"，不是"分离后再分别识别"。** 没有源分离（source separation）模块。模型直接在混合表征上做多属性联合推断。这使得它比"先 Demucs 分离再跑分类器"的流水线简单得多，但也意味着**当某一层被完全淹没时它会漏**。

### Prompt（两条，原文）

第一条中文，双问题复合：

```text
判断说话人的国籍和性别，并告诉我音频里出现的音效是什么？
```

第二条英文，明确要结构化：

```text
Determine which sound effects and musical instruments are present in the audio.
```

### 实测输出

**① 国籍 + 性别 + 音效（中文 prompt）**

> *   **国籍**: 法国
> *   **性别**: 男
> *   **音效**: 音频中出现了多次重复的、类似蜂鸣器或闹钟的电子音效。

**② 音效 + 乐器（英文 prompt）→ 模型自发输出 JSON**

```json
{
  "sound effects": [
    "Dog bark"
  ],
  "musical instruments": [
    "Piano",
    "Bass guitar",
    "Drums"
  ]
}
```

### 要点

- **`Determine which ... are present` 这种"枚举式"问法会诱导模型输出结构化结果。** 第二条 prompt 完全没提 JSON，模型却给了合法 JSON——原因是 "which X and Y are present" 天然是一个集合枚举任务，模型选了最紧凑的表示。**这是最省事的结构化输出手段**，比在 prompt 里长篇规定 schema 更稳。（若需严格 schema，仍建议显式给出字段名 + `Output JSON only.`）
- **中文 prompt 的输出带 markdown 列表标记**（`*   **国籍**`），英文 prompt 的输出是纯 JSON。同一模型、同一解码策略，**输出格式跟随 prompt 语言的书写习惯**。做管道时这是真实存在的麻烦：要么统一 prompt 语言，要么显式要求 `plain text, no markdown`。
- **"国籍"是推断不是识别。** 从口音推"法国"属于高置信度的常见情形，但这类属性推断天然有误差，且涉及敏感属性——生产环境慎用，或至少不要当作硬判定（这与"别给结果通道加质量层"是两件事：这里是模型侧的不确定性，应在 prompt 或下游标注为推断）。
- **可叠加追问**：一次前向就能拿到多要素；若要素多到互相干扰，拆成多轮、每轮一问反而更准（代价是多次前向）。

---

## 7. 光学字符识别（OCR）

- **Notebook**：[ocr.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/ocr.ipynb)
- **输入**：复杂图片（`ocr2.jpeg` 中文贺卡 / `ocr1.jpeg` 手写物理公式）
- **输出**：文本（含 LaTeX 公式）

### 实现机制

**模态从音频切到图像**，其余全同。图像经视觉编码器（与 Qwen3-VL 同源的 ViT 路线）打成视觉 token，与文本指令一起进 Thinker。

"复杂图片"在官方样例里指的是两类：**中文排版文本**（贺卡，多行短句、非规则布局）和**手写公式**（需要同时做字符识别和数学结构解析）。后者是分水岭——普通 OCR 引擎会把手写公式识别成一堆孤立符号，而这里直接输出了可渲染的 LaTeX。

### Prompt（两条，原文）

```text
请提取图片中的文字。
```
```text
Extract the text from the image.
```

### 实测输出

**① 中文贺卡（`ocr2.jpeg`）→ 逐行还原**

```
尊敬的老师
展信舒颜
气温骤降
树叶无声无息的掉落
教诲如春风
师恩深似海
愿温馨、喜悦与幸福
如同吐露芬芳的花朵
永远洋溢在您幸福的时光里
```

**② 手写公式（`ocr1.jpeg`）→ 直接给 LaTeX**

```latex
$$\left\{ \begin{array} { l } { v = v _ { 0 } + a t \Rightarrow t = \frac { v - v _ { 0 } } { a } } \\ { x = v _ { 0 } t + \frac { 1 } { 2 } a t ^ { 2 } } \end{array} \right.$$
```

### 要点

- **公式场景的输出格式不是"文字"而是"数学标记"。** 没有人要求 LaTeX，模型自己判断"这是公式，应该用能表达结构的写法"。这对知识库解析（把教材/试卷/论文图片转成可编辑公式）是决定性的。
- **换行结构被保留**（贺卡每行独立），说明它不是把文字压成一段。但**不保证版式坐标**——要 bbox 请用 Object Grounding（另一个 cookbook）而不是 OCR。
- **prompt 只要两三个字。** OCR 是这十项里 prompt 最短、最不需要技巧的任务；写长了反而可能触发"解释这张图"而不是"抽取文字"。
- 若要表格，需要显式要求（`输出 Markdown 表格`），否则会退化为逐行文本。

---

## 8. 视频内容描述（Video Description）

- **Notebook**：[video_description.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/video_description.ipynb)
- **输入**：视频（`video1.mp4`，体操/杂技表演）
- **输出**：整段视频的内容描述

### 实现机制

这是**第一条真正进入"视频"模态**的任务，机制上有三处实质变化：

1. **帧采样 + 音频对齐。** `process_mm_info` 用 `qwen-vl-utils` 抽帧（notebook 日志里可见 `qwen-vl-utils using torchvision to read video.`），得到帧列表；`use_audio_in_video=True` 时再把音轨切片，与帧按时间对应起来。
2. **`mrope` 三轴位置编码。** 视频的时间维、图像的高/宽维要分别编码，这正是 README 说的 "multi-codebook design" 之外的另一处关键设计；它让"第 3 秒出现的东西"和"画面右上角的东西"能被区分。
3. **显存与时长强相关。** 官方给出实测下限（Transformers + BF16 + FlashAttention2）：

   | 模型 | 15s | 30s | 60s | 120s |
   |---|---|---|---|---|
   | Instruct（Thinker+Talker） | 78.85 GB | 88.52 GB | 107.74 GB | 144.81 GB |
   | Thinking（仅 Thinker） | 68.74 GB | 77.79 GB | 95.76 GB | 131.65 GB |

   注意 15 秒就要 78 GB——这不是"能不能跑"的问题，是"必须多卡"。同时 vLLM 侧要相应放宽 `limit_mm_per_prompt` 与 `max_model_len`（cookbook 用 32768），否则长视频直接超长报错。

### Prompt（一条，原文）

```text
Describe the video.
```

### 实测输出

> The video showcases a series of impressive acrobatic performances by various gymnasts, highlighting their strength, balance, and coordination. The performances take place in a large indoor arena with a blue mat, surrounded by spectators and judges. The gymnasts, dressed in colorful and elaborate costumes, execute a variety of complex maneuvers, including lifts, balances, and flips. The routines are synchronized and fluid, demonstrating the athletes' skill and artistry. The audience watches intently, adding to the atmosphere of excitement and anticipation.

### 要点

- **`Describe the video.` 这么短的 prompt 就够**，因为视频本身信息密度高，模型有充足素材；写长 prompt 反而容易把它钉死在某一个维度上。
- 输出覆盖：**主体（体操运动员）+ 动作类型（托举/平衡/翻腾）+ 场景（室内场馆蓝垫）+ 环境（观众/裁判）+ 服装 + 情绪氛围**。这是"概括式描述"的典型结构。
- **无时间轴。** 整段是一段总结，不给"第几秒发生了什么"。要时间轴必须自己做（分段送 + 要求逐段描述），或参考 §10 的场景切换问法。
- notebook 日志里有一行 `Unused or unrecognized kwargs: images.` ——纯视频输入时 `images` 为空，vLLM 忽略该键。属正常现象，不是错误。

---

## 9. 视频导航（Video Navigation / 第一人称指令生成）

- **Notebook**：[video_navigation.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/video_navigation.ipynb)
- **输入**：第一人称运动视频（`video2.mp4`，室内行走）+ 一个目的地
- **输出**：极短的转向指令（`left`）

### 实现机制

**这条 notebook 与其他九个有一处显式差异**：

```python
USE_AUDIO_IN_VIDEO = False
video_path = ".../video2.mp4"
```

**主动关掉了视频里的音频。** 原因很明确：第一人称导航只需要空间/运动信息，音轨是纯噪声；而且关掉音轨能降低 token 数与显存。这是十个 notebook 里唯一一处按任务特性调整多模态开关的地方，值得单独记一笔。

其余同 §8：抽帧 + `mrope` 时序编码，模型从**帧序列的视角变化**推断自身朝向与运动，再结合语言描述的目的地（"the window"）给出方向。这是一个**"视觉 → 空间推理 → 动作指令"**的链，不是简单的图像分类。

### Prompt（一条，原文）

```text
If I want to stop at the window. Which direction should I take?
```

### 实测输出

```
left
```

### 要点

- **输出长度由任务性质决定，不由 prompt 长度决定。** 一个完整疑问句，换回一个单词。导航指令就该是这样——长答案反而错。
- **提问里必须给"目的地"**。这是本任务唯一的条件变量：把 `the window` 换成 `the door` 就是另一个问题，视频不变、prompt 变即可复用。真正的工程化做法是**同一条视频 + 不同目的地多次前向**。
- **适合做"下一步动作"的 VLA 式闭环**：每帧/每小段问一次 → 得动作 → 执行 → 再问。当前 cookbook 是单次离线问答，不含闭环。
- 该任务对**镜头运动敏感**，手持抖动会显著影响方向判断；README 未涉及，属实测经验层面。

---

## 10. 视频场景切换分析（Video Scene Transition）

- **Notebook**：[video_scene_transition.ipynb](https://github.com/QwenLM/Qwen3-Omni/blob/main/cookbooks/video_scene_transition.ipynb)
- **输入**：多场景剪辑视频（`video4.mp4`）
- **输出**：转场序列的文本描述

### 实现机制

同 §8（`use_audio_in_video=True`，路径未改），但任务语义不同：不是"概括内容"，而是**要求模型沿时间轴做分割**——识别出有几个场景、每个场景是什么、按什么顺序切换。

这依赖的正是 `mrope` 的时间轴：模型必须区分"同一场景内的镜头运动"和"场景已经换了"。它是一个**内隐的镜头边界检测 + 场景理解**，没有显式的 shot-boundary 模块。

### Prompt（一条，原文）

```text
How the scenes in the video change?
```

注意这句的语法并不完美（缺 `do`），但完全可用——**模型对指令的语法容错度很高，语义要素（scenes / change）到位就行**。

### 实测输出

> The video transitions from a dimly lit, narrow hallway with a person in dark clothing to a bright, outdoor scene featuring a woman in a red dress on a wooden boat. The setting then shifts to an industrial environment with large pipes and machinery, where the woman is seen running. Finally, the scene changes to a serene, open water setting where the woman is on a wooden platform, and another person joins her.

四个场景，用 `transitions from ... to ... / The setting then shifts to ... / Finally, the scene changes to ...` 串起来——**连接词本身就是场景边界的标记**。

### 要点

- **这是十项里最适合做"分段预处理"的探针。** 先用它问一次，拿到场景序列；再按场景切段，逐段做更细的任务（描述 / OCR / ASR）。比"固定 4 秒切分"合理得多。
- **仍然不给时间戳**，只给顺序。要时间码必须自己补：分段送 + 记录每次输入的时间窗口，或外接 PySceneDetect 之类做边界检测，再用 Omni 做"边界后的内容理解"。这也是知识库解析类项目里常见的分工（检测交专用工具，理解交 Omni）。
- **对转场类型（hard cut / 淡入淡出 / 匹配剪辑）不做分类**，只说"换了场景"。需要转场技法分类得另加 prompt 或换工具。

---

## 11. 唯一需要 system prompt 的场景（重要补充）

十个 cookbook 都没写 system prompt，但 README 明确给了一条**语音对话场景**的 system prompt。它不属于上面任何一项任务，但它解释了"为什么纯文本任务不需要它、语音任务必须要它"：

```text
You are Qwen-Omni, a smart voice assistant created by Alibaba Qwen.
You are a virtual voice assistant with no gender or age.
You are communicating with the user.
In user messages, "I/me/my/we/our" refer to the user and "you/your" refer to the assistant. In your replies, address the user as "you/your" and yourself as "I/me/my"; never mirror the user's pronouns—always shift perspective. Keep original pronouns only in direct quotes; if a reference is unclear, ask a brief clarifying question.
Interact with users using short(no more than 50 words), brief, straightforward language, maintaining a natural tone.
Never use formal phrasing, mechanical expressions, bullet points, overly structured language.
Your output must consist only of the spoken content you want the user to hear.
Do not include any descriptions of actions, emotions, sounds, or voice changes.
Do not use asterisks, brackets, parentheses, or any other symbols to indicate tone or actions.
You must answer users' audio or text questions, do not directly describe the video content.
You should communicate in the same language strictly as the user unless they request otherwise.
When you are uncertain (e.g., you can't see/hear clearly, don't understand, or the user makes a comment rather than asking a question), use appropriate questions to guide the user to continue the conversation.
Keep replies concise and conversational, as if talking face-to-face.
```

**为什么必须要有：** Thinker 产出的文本是 Talker 的输入。如果 Thinker 输出 `### **Style**`、`*   **国籍**`、`**`、括号、括号里的动作描写，Talker 会把这些符号**读出来或读得磕巴**。这条 system prompt 逐条禁止：markdown 结构、强调符号、括号、动作/情绪旁白、长句（50 词上限），并要求"只输出想让用户听到的话"。

**推论（对做工程的人最关键的一条）：**

> **输出要不要"人声友好"，取决于你会不会让 Talker 接这段话。**
> 纯文本管道（ASR / OCR / 打标 / 知识库入库）→ 不要加这条 system prompt，加了反而损失结构化能力（§3、§6 的 markdown 与 JSON 都会被压掉）。
> 语音管道（对话助手、TTS 朗读、语音导航播报）→ 必须加，且 `return_audio=True`。

README 还强调 `user_system_prompt` 字段是可定制的角色设定位——人格、口吻、称呼都从这里注入。

---

## 12. 十个 Prompt 的共性规律（横向归纳）

把十条 prompt 并排看，规律很清楚：

| 规律 | 证据 |
|---|---|
| **单句祈使句，动词开头** | Transcribe / Describe / Give / Extract / Listen...and produce / Write / Guess / Determine / 请提取 / 请分析 |
| **媒体在前、指令在后，指令即全部任务声明** | 十条全部如此，无一条用 system prompt 交代任务 |
| **语言自洽：prompt 用什么语言，输出就用什么语言** | 中文问→中文答（§3①、§6①、§7①）；英文问→英文答（其余）。要跨语言只能显式写 `in English text`（§2） |
| **详略由 prompt 里的粒度词控制** | `detailed` / `thorough` / `appreciative` + 维度枚举 ⇄ 一句话短问（§5 vs §4①） |
| **结构化输出由"枚举式提问"诱导，不必写 schema** | §6② `Determine which ... are present` 直接吐出合法 JSON |
| **推理型问法自发带证据链** | §4③ `Guess where I am?` → 结论 + 三条声学证据 |
| **不要求时间戳就不会给时间戳** | §8、§10 都只给顺序/整体，唯一相对时间锚点是 §5 的 "Around the 12-second mark" |
| **任务换方向只需换 prompt 里的名词/动词，媒体处理零改动** | §9 把 `the window` 换 `the door` 即可复用同一条视频 |
| **语法容错极高** | §10 `How the scenes in the video change?`（缺 do）依然正确执行 |
| **prompt 越短越好的任务** | OCR（§7 两三个字）、视频描述（§8 四个词）、导航（§9 一句问） |

**一句话总结：Qwen3-Omni 的"十项能力"本质是"一次多模态前向 + 一句祈使指令"。** 工程上真正要设计的是：媒体怎么切、`use_audio_in_video` 开不开、要不要语音输出（决定 system prompt 与 `return_audio`）、以及 prompt 用哪种语言和粒度词。

---

## 13. 速查表

| # | 任务 | 输入 | Prompt（`text` 字段原文） | 输出形态 | 特殊配置 |
|---|---|---|---|---|---|
| 1 | 语音识别 | audio | `请将这段中文语音转换为纯文本。` / `Transcribe the English audio into text.` | 逐字文本 | 无 |
| 2 | 语音翻译 | audio | `Listen to the provided {源} speech and produce a translation in {目标} text.` | 目标语文本 | 改 `RETURN_AUDIO=True` 即 S2ST |
| 3 | 音乐分析 | audio | `请分析这是什么风格的音乐？` / `Describe the style, rhythm, dynamics, and expressed emotions...` | 结构化乐评 | 无 |
| 4 | 声音分析 | audio | `What happened in the audio?` / `What is this sound? In what kind of situation might it occur?` / `Guess where I am?` | 事件 / 场景+证据 | 无 |
| 5 | 音频描述 | audio | `Give the detailed description of the audio.` | 长段落散文 | 批量建议换 Captioner 模型 |
| 6 | 混合音频分析 | audio | `判断说话人的国籍和性别，并告诉我音频里出现的音效是什么？` / `Determine which sound effects and musical instruments are present in the audio.` | 列表 / JSON | 无 |
| 7 | OCR | image | `请提取图片中的文字。` / `Extract the text from the image.` | 文本 / LaTeX | 无 |
| 8 | 视频描述 | video | `Describe the video.` | 概括段落 | `use_audio_in_video=True` |
| 9 | 视频导航 | video | `If I want to stop at the window. Which direction should I take?` | 极短指令 | **`use_audio_in_video=False`** |
| 10 | 场景切换 | video | `How the scenes in the video change?` | 场景序列 | `use_audio_in_video=True` |

---

## 14. 工程坑位清单（来自 notebook 与 README 的硬约束）

1. **`use_audio_in_video` 三步一致。** `process_mm_info` → `processor(...)` 或 `mm_processor_kwargs` → `generate(...)`。多轮对话中不一致会出现"意外结果"。§9 是唯一按任务关掉它的样例。
2. **vLLM 必须 `VLLM_USE_V1=0`。** V1 引擎不支持 Qwen3-Omni。
3. **vLLM 不支持语音输出**（Instruct 的音频输出推理"即将支持"）；要 Talker 只能用 Transformers 路径。批量推理也必须 `return_audio=False`。
4. **`vllm serve` 不支持 `use_audio_in_video`。** 走 OpenAI 兼容接口时要把视频和音频当作两个独立输入分别传。
5. **`disable_talker()` 省约 10 GB 显存**，代价是 `return_audio` 只能是 `False`。纯文本管道必开。
6. **`limit_mm_per_prompt` 是显存预分配阀门。** notebook 用 `{'image':1,'video':3,'audio':3}`；OOM 就往下调，不是调 `gpu_memory_utilization`。
7. **视频显存随时长线性增长**：15s 就要 78.85 GB（Instruct/BF16/FA2），120s 要 144.81 GB。做长视频必须分段。
8. **FlashAttention 2 只在 `torch.float16` / `torch.bfloat16` 下可用**，且需要硬件支持。
9. **`ffmpeg` 必备**（`qwen-omni-utils` 与 `qwen-vl-utils` 都依赖它解码音频/视频）。
10. **`transformers` 需从源码装**（PyPI 版尚未发布 Qwen3-Omni 支持）：
    ```bash
    pip install git+https://github.com/huggingface/transformers
    pip install accelerate
    pip install qwen-omni-utils -U
    pip install -U flash-attn --no-build-isolation
    ```
11. **Thinking 模型每轮都要带文字指令**，否则推理能力发挥不出来（README 明确建议）。
12. **国内下载走 ModelScope**：
    ```bash
    pip install -U modelscope
    modelscope download --model Qwen/Qwen3-Omni-30B-A3B-Instruct --local_dir ./Qwen3-Omni-30B-A3B-Instruct
    ```
13. **多模态语言覆盖**：文本 119 种、语音输入 19 种、语音输出 10 种。要做冷门语种 ASR/S2ST 前先核对是否在清单内。
14. **采样参数别乱调**：十项任务全部 `top_k=1` / `do_sample=False`。改采样只对"创意型"任务（乐评、描述）有意义，且会破坏可复现性。

---

## 附：抓取与核对说明

- 数据来源：`https://raw.githubusercontent.com/QwenLM/Qwen3-Omni/main/cookbooks/*.ipynb`，2026-12-10 经本地代理抓取，10 个 notebook 全部下载成功（`music_analysis.ipynb` 21 MB，因内嵌输出含二进制；其余 0.2–2.6 MB）。
- 提取方式：解析 notebook JSON，仅取 `cell_type` 的 `source` 与 `outputs` 中的文本流，**丢弃所有 base64 图像/音频**。所以本文的"实测输出"是模型真实生成的文本，不是重跑、不是改写。
- 所有 prompt 均从代码单元的 `{"type": "text", "text": ...}` 字段原样抄录，未做任何修词（包括 §10 那句缺 `do` 的原文）。
- 附带的 README 事实（模型架构、显存表、语言清单、system prompt、安装命令）取自同仓库根 `README.md`。
