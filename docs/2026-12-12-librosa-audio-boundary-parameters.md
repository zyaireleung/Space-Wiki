# librosa 音频边界参数说明

日期：2026-12-12

状态：测试参数说明，不是生产阈值清单。

本文只定义 librosa 侧的音频预处理、特征、边界打分和失败边界。音频主流程、subtype 和 task 结构仍以 `docs/architecture/03-audio.md` 为准。

## 1. 用途与边界

librosa 在本流程中只做一件事：

```text
给定 Omni 已确认的音频类型和粗锚点
→ 用波形/频谱特征把边界收窄到可切片的位置
```

它不负责：

- 判断一段音频是 Speech、Song、Music 还是 SFX；
- 判断两段音乐是不是同一首歌；
- 生成歌词、歌名、歌手或语义摘要；
- 替代 Omni 对候选片段的最终确认。

### 1.1 输入契约

| 项 | 值 |
|---|---:|
| 采样率 | 16 kHz |
| 声道 | mono |
| 样本格式 | float32，幅度归一化到 `[-1, 1]` |
| 分析帧长 | 400 samples = 25 ms |
| 分析帧移 | 160 samples = 10 ms |
| 边界打分块长 | 0.5 s |

### 1.2 输出契约

每个候选边界至少输出：

```json
{
  "method": "logmel_1s",
  "time": 99.25,
  "score": 0.8535,
  "local_z": 2.929,
  "distance_to_anchor": 0.0
}
```

`time` 是候选切点，不是最终切点。最终切点还必须经过：

1. Omni 对左右片段的语义确认；
2. 是否属于同一 Song/Music 的确认；
3. 是否需要吸附到 onset、拍点或静音边界；
4. 至少一项独立证据，例如硬切 onset、歌词变化或 Omni 描述变化。

### 1.3 在闭环中的位置

它也不是最后一环节。librosa 的输出是“可继续收缩的候选边界”，不是一次性判定结果。只要 Omni 复核发现边界过宽、夹杂了其他内容，或左右片段不连贯，就可以把复核意见带回 librosa，在已收缩的区间内继续找下一次候选。

```text
Omni 粗定位（kind + 粗区间）
  → librosa 在区间内给出候选切点
  → Omni 复核左右片段
       ├─ 合格：晋级子 raw
       └─ 不合格：按失败原因收窄区间，回到 librosa
  → 最多 3 轮；仍不合格则 unresolved，不晋级
```

因此，评价 librosa 不能只看“第一次 Top-1 是否命中真值”，而要看：

- 第一次给出的候选区间是否包含可用的收缩起点；
- Omni 复核后，下一轮是否能收敛；
- 最终晋级片段的语义正确率，而不是边界与人工真值的绝对误差。

## 2. 预处理参数

### 2.1 STFT / mel

| 参数 | 值 | 说明 |
|---|---:|---|
| `n_fft` | 1024 | 64 ms FFT 栅格；实际窗长由 `win_length` 控制 |
| `win_length` | 400 | 25 ms |
| `hop_length` | 160 | 10 ms |
| `n_mels` | 64 | log-mel 维度 |
| `fmin` | 40 Hz | 去掉大部分直流和超低频 |
| `fmax` | 7800 Hz | 16 kHz 输入下的有效上限 |
| 功率转 dB | `librosa.power_to_db(..., ref=np.max)` | 每段独立归一化 |

### 2.2 MFCC

| 参数 | 值 |
|---|---:|
| 输入 | 上面的 log-mel |
| `n_mfcc` | 20 |
| 用途 | 音色、编曲、录音质感变化 |

MFCC 比 chroma 更适合找“编曲/音色切换”，但不能单独证明换歌。

### 2.3 chroma

| 参数 | 值 |
|---|---:|
| 特征 | `librosa.feature.chroma_cens` |
| 用途 | 调性、和声中心变化 |
| 限制 | 同一首歌的副歌/转调也会触发，不能单独当换歌证据 |

### 2.4 spectral contrast

| 参数 | 值 |
|---|---:|
| 特征 | `librosa.feature.spectral_contrast` |
| `n_fft` | 1024 |
| 用途 | 频谱峰谷对比、配器密度变化 |
| 限制 | 在本轮样本中不稳定，不作为主判据 |

### 2.5 RMS / HPSS / onset

| 特征 | 参数 | 用途 |
|---|---|---|
| RMS | 400 samples 窗、160 hop | 能量包络、静音/口播边界 |
| HPSS | `librosa.effects.hpss(n_fft=1024, hop_length=160)` | 分离 harmonic / percussive，辅助看瞬态 |
| onset strength | 默认 onset envelope，160 hop | 硬切、鼓点、音效起点 |
| onset peak pick | `pre_max=3, post_max=3, pre_avg=3, post_avg=5, delta=0.2, wait=5` | 输出候选瞬态 |

## 3. 边界打分

### 3.1 块级特征

所有帧级特征先按 0.5 s 分块取均值：

```text
block_size = 0.5 s
```

每个特征维度在整条音轨上做 robust z-score：

```text
z(x) = (x - median(x)) / (1.4826 * MAD(x) + 1e-6)
```

不能用全轨普通方差标准化；音乐动态范围会让弱段落被压平。

### 3.2 半窗距离

对每个块边界 `t`：

```text
a = 前 W 秒块均值
b = 后 W 秒块均值
distance(t) = 1 - cosine(a, b)
```

建议的 `W`：

| 特征 | 窗口 |
|---|---:|
| log-mel | 1 s、2 s |
| MFCC | 2 s |
| chroma | 1 s、2 s |
| spectral contrast | 1 s（仅参考） |

距离曲线再做 5 个块（2.5 s）的平滑。平滑后只保留局部峰，不使用全轨固定阈值。

### 3.3 为什么不能用固定阈值

本轮实测中，真正换歌点的分数不一定高于普通音乐段落变化：

| 事件 | log-mel 1 s 分数 |
|---|---:|
| `mix2` 真换歌点约 99.25 s | 0.854 |
| `26113016` 音乐段落变化约 45 s | 0.801 |
| `mix1` 音乐段落变化约 37 s | 1.098 |

因此：

- `score > 0.8` 不能自动切歌；
- `score` 只能在同一锚点、同一方法内做相对排序；
- 必须先由 Omni 给出“这里可能有 Song/Music/SFX 或这里换歌”的语义锚点。

### 3.4 锚点内找峰

建议流程：

```text
anchor = [start, end]
search = [start - search_pad, end + search_pad]
在 search 内对 logmel_1s 和 mfcc_2s 找局部峰
把两个方法的峰按 1 s 内合并
保留前 3 个候选
```

默认参数：

| 参数 | 建议值 |
|---|---:|
| `search_pad` | 5–10 s |
| 峰最小间隔 | 1 s |
| 最大候选数 | 3 |
| 合并半径 | 1 s |
| 最终确认 | Omni 片段确认 |

不默认对整条音轨盲搜。

### 3.4.1 两套峰规则：plain 与 prominence

两套规则服务于不同阶段，**任何情况下不混用**。

| 规则 | 判定方式 | 唯一允许的用途 | 禁止 |
|---|---|---|---|
| `plain` | 只做 1 s 最小间隔的局部峰，不加 prominence 门槛；按 `method_count × max_score` 排序 | Omni 锚点内的切点收窄；输出 `consensus_candidates` | 不能用于整轨盲搜；不能把低分多方法巧合当成切点 |
| `prominence` | `prominence >= 全轨 novelty 的 p95` | 整轨/长窗“是否存在明显结构变化”的筛查；只输出筛查命中 | 不能输出切点候选；不能与 plain 候选合并；不能进入子 raw 晋级 |

使用规则：

1. 一轮分析只能选一种峰规则，脚本用 `--peak-mode` 显式指定。
2. 只有 `plain` 模式会生成 `consensus_candidates`；`prominence` 模式该字段为空。
3. `prominence` 命中只说明“这里可能有结构变化”，下一步必须在同一区间改用 `plain` 重新取候选。
4. 两种模式的分数不可跨模式比较；`prominence` 的分数不是切点置信度。
5. 默认生产路径只用 `plain`，`prominence` 只做离线筛查。

### 3.4.2 迭代收缩协议

librosa 不是一锤子买卖。Omni 只对“这一段是否始终是同一首歌/同一类内容”回答 yes/no，不输出时间戳；边界由 librosa 的候选切点来试探。

```text
round 1: librosa plain 在 Omni 粗区间内给出候选 t1..tn
  → Omni(整个区间) → ok?
      ├─ true：晋级，不再收缩
      └─ false：用 t1 切成 left / right
            ├─ Omni(left) true, Omni(right) true：再问 A/B 是否同一首
                  ├─ 不同歌：t1 是边界
                  └─ 同一首：再问整段 ok?
                        ├─ true：整段通过，t1 只是段落变化
                        └─ false：换 t2
            ├─ Omni(left) false, Omni(right) true：递归 verify(left)
            ├─ Omni(left) true, Omni(right) false：递归 verify(right)
            └─ 两侧都 false：换 t2
  → 最多 3 轮；仍不合格标 unresolved
```

每轮必须记录：

- 本轮使用的区间；
- 本轮 librosa 候选及 `rank_score`；
- Omni 对整段和左右子段的 yes/no；
- 下一轮递归的是左段还是右段。

### 3.4.3 晋级判定：先语义，后边界

边界是否“紧”不是晋级的第一条件。一个比真实事件更宽、但语义完整的片段，可以先晋级；一个边界很准、但混入其他内容的片段，必须拒绝。

晋级按三轴判断：

| 轴 | 问题 | 不通过时的动作 |
|---|---|---|
| `kind_consistent` | 主结构是否仍是声明的 Song / Music / SFX / Speech？允许的 overlap 不算改变 kind | 按类型变化点拆分或收窄 |
| `content_complete` | 是否缺开头、缺结尾，导致内容不完整？ | 向缺失方向扩展后重跑 |
| `no_contamination` | Song 内是否切换至另一段不同的音乐/歌曲？独立口播另做 `Speech Insert` 检查 | 用 librosa 候选切点二分；左右都 yes 的 t 才是边界 |

Song 的夹杂规则放在下游，不写进 prompt：

- 允许：SFX 叠在歌曲上、同一首歌内的纯音乐前奏/间奏/尾奏、与歌曲一体的说唱/念白。
- 致命：歌词/旋律/演唱者/编曲明确切换到另一首歌且持续 >3s。
- 与歌曲无关的独立口播另发 `Speech Insert` yes/no，不塞进连续性问题。
- 换歌不是整段 `reject`：Omni 对整段返回 `ok=false` 后，用 librosa 候选 t 切开左右，分别问 yes/no；两侧都 yes 的 t 才是边界。Omni 不提供秒数。

这里的复核不能靠默认 mixed prompt。必须用 `03-audio.md` §11.5 的独立 `Segment Verification` prompt，只问一句：

```text
这段音频是否始终连续，且没有过渡或者切换至另一段不同的音乐或歌曲？只输出 JSON：{"ok": true}
```

例如真实歌曲是 `[10.50, 45.25]`，librosa 给出 `[5.80, 62.10]`。Omni 对整段回答 `ok=false`，librosa 给出候选 `t=45.0`；分别问 `[5.80,45.0]` 和 `[45.0,62.10]`，两侧都 `ok=true`，再问 A/B 回答“不是同一首”，于是 `45.0` 是边界。Omni 只回答了 yes/no，没有任何时间戳。SFX 或同一首歌内的纯音乐段不算致命夹杂；只要 Omni 对整段回答 `ok=true`，宽区间可以直接晋级。

## 4. 参考项目可迁移参数

### 4.1 FireRedVAD

源码：`/Volumes/Task/Temp/Tools/FireRedVAD`

可迁移：

| 参数 | 值 | 含义 |
|---|---:|---|
| 帧长 | 25 ms | 与 librosa 分析窗一致 |
| 帧移 | 10 ms | 与 librosa hop 一致 |
| 平滑 | 5 帧 | 50 ms 概率平滑 |
| 最短事件 | 20 帧 | 0.2 s |
| 最短静音 | 20 帧 | 0.2 s |
| 最长事件 | 2000 帧 | 20 s |
| 后处理 | 四状态滞回 | SILENCE / POSSIBLE_SPEECH / SPEECH / POSSIBLE_SILENCE |

不能迁移：

| 项 | 原因 |
|---|---|
| `speech_threshold=0.4` | 需要 FireRedVAD 的 speech 概率输出 |
| `singing_threshold=0.5` | 需要 singing 概率输出 |
| `music_threshold=0.5` | 需要 music 概率输出 |
| 标签集 `speech / singing / music` | librosa 不产生这些标签 |

把 FireRed 的四状态机套在能量二值上只能平滑能量，不能恢复它的语义分类能力。

### 4.2 inaSpeechSegmenter

源码：`/Volumes/Task/Temp/Tools/inaSpeechSegmenter`

可迁移：

| 参数 | 值 | 含义 |
|---|---:|---|
| 能量活动比 | `0.03` | `mean(log_energy) + log(0.03)` |
| Viterbi 转移 | `150` | 状态切换代价 |
| `cost0` | `-5` | 静音自保持代价 |
| mel | 24 带 | 100–8000 Hz |
| MFCC | 13 系数 | 25 ms 窗、10 ms hop、预加重 0.97 |
| patch | 68 帧 | 约 0.68 s 上下文 |

不能迁移：

| 项 | 原因 |
|---|---|
| `speech / music / noise` 标签 | 需要其 CNN 模型 |
| speech-over-music 判断 | 其 README 明确说 speech over music 会被标成 speech，且不能发现语音下的 BGM |
| 性别分类 | 不属于本流程的边界任务 |

### 4.3 结论

可迁移的是时间尺度、能量 VAD、平滑、最短段、滞回、Viterbi 和 MFCC 参数。

不可迁移的是参考项目的模型标签和概率阈值。不要把它们写成 librosa 的参数，也不要用它们的标签集假装 librosa 能分类。

## 5. 按类型的判定规则

### 5.1 Song / Music

主方法：

```text
logmel_1s + logmel_2s + mfcc_2s
```

使用条件：

- Omni 描述中出现 Song 或 Music；
- 或 Omni 明确说“这里换歌/这里进入音乐”；
- 或歌词文本出现明确断裂。

边界确认：

- logmel 和 MFCC 的峰在 1 s 内一致；
- 峰位于锚点附近；
- 最好有 onset 或歌词断裂作为独立证据；
- 否则标 `unresolved`，不直接晋级。

不再使用：

- 全轨 p95 阈值；
- 只看 chroma 单峰；
- 只看 spectral contrast 单峰。

### 5.2 Speech

能量 VAD 只在“口播 → 静音/音乐”有明显能量差时有效。

本轮结果：

| 样本 | VAD 结果 | 说明 |
|---|---|---|
| `mix2` | `0–2.96 s`、`3.58–125.06 s` | 开头口播到音乐有能量边界 |
| `26113016` | `0–62.62 s` | 连续音乐床，全激活 |
| `mix1` | `0.22–60.17 s` | 连续音乐床，全激活 |
| `mix3` | `0.43–79.93 s` | 连续音乐床，全激活 |
| `mix4` | `0–40.59 s` | 连续音乐床，全激活 |

因此：

- 有清晰静音/口播段的 Speech，可以用能量 VAD；
- 连续音乐床上的 Speech，不用 librosa 单独切；
- `mix3` 的 74.25 s 口播插入只有 chroma 命中，样本不足，标为实验候选，不写成通用规则。

### 5.3 SFX

可用：

- onset / spectral flux 找瞬态起点；
- HPSS 辅助看 percussive 能量；
- Omni 片段描述确认“是什么声音”。

不可用：

- 用 onset 证明这是 SFX；
- 用 HPSS 直接分类 SFX / Music / Speech；
- 在没有终点检测的情况下输出精确 `end`。

本轮 `mix4` 约 18.4–19.0 s 的音效只能定位起点，终点需要 Omni 片段确认或标 `approximate`。

## 6. 本轮实测结果

下表是**手工窄窗复核**的结果，不是闭环盲测。`mix3` 的 66.75 s、`mix4` 的 23.25 s 只在已经接近答案的窗口里成立；换成更宽的 Omni 粗锚点后，Top-1 会落到同一首歌内的段落变化上。因此这些数字只能证明“窄窗内能定位”，不能证明“第一次就能自动定位”。

| 样本 | 事件 | 推荐方法 | 结果 |
|---|---|---|---|
| `26113016` | 无明显硬切 | 无 | 45 s 附近是段落变化，不应自动切 |
| `mix1` | 无明显硬切 | 无 | 37 s 附近是段落变化，不应自动切 |
| `mix2` | 约 100.0 s 换歌 | logmel 1 s：99.25 s；MFCC 2 s：99.25 s | 误差约 0.75 s |
| `mix3` | 约 67.0 s 换歌 | logmel 1 s：66.75 s；MFCC 2 s：67.25 s | 误差约 0.25 s |
| `mix3` | 约 74.0 s 口播插入 | chroma 1 s：74.25 s | 实验候选，样本不足 |
| `mix4` | 约 18.4–19.0 s 音效 | onset：18.82 s | 只能定位起点 |
| `mix4` | 约 23.2–23.5 s 歌曲进入 | logmel 2 s：23.25 s；MFCC 2 s：24.25 s | 误差约 0–1 s |

补充复验（`plain` 规则，`consensus` 按 `method_count × max_score` 排序）：

| 事件 | 搜索窗 | Top-1 | 误差 | Top-3 是否含真值 |
|---|---:|---:|---:|---|
| `mix2` 100.02 s | ±5 s / ±10 s | 99.25 s | 0.77 s | 是 |
| `mix3` 67.0 s | ±5 s | 66.25 s | 0.75 s | 是 |
| `mix3` 67.0 s | ±10 s | 61.25 s | 5.75 s | 是（66.25 s 排第 3） |
| `mix4` 23.25 s | ±5 s | 19.75 s | 3.50 s | 是（23.25 s 排第 2） |
| `mix4` 23.25 s | ±10 s | 14.25 s | 9.00 s | 否 |
| `mix4` SFX 18.4 s | onset | 18.55 s | 0.15 s | 是 |

这张表说明的是“宽锚点下 Top-1 不稳定”，不是“librosa 失败”。宽锚点的正确用法是：拿 Top-3 去让 Omni 复核，按复核失败原因生成下一轮更窄的区间。

## 7. 参数状态与消费者

本文件的参数目前是测试建议，不是生产配置。

| 参数组 | 当前状态 | 说明 |
|---|---|---|
| 16 kHz / mono | 测试输入 | 与参考项目一致 |
| 25 ms / 10 ms | 已验证 | 可直接用于 librosa |
| 0.5 s 分块 | 可用于候选 | 时间量化 ±0.25 s；硬切仍需 onset 吸附，不能保证最终 ≤0.5 s |
| logmel 1–2 s | 已验证 | Song/Music 主方法 |
| MFCC 2 s | 已验证 | Song/Music 主方法 |
| chroma | 仅辅助 | 不能单独判换歌 |
| spectral contrast | 仅参考 | 本轮不稳定 |
| 能量 VAD | 有局限 | 连续音乐床下失效 |
| onset | 仅辅助 | 找硬切/瞬态起点 |
| `plain` 峰规则 | 已验证 | 唯一允许用于锚点内切点收窄的规则 |
| `prominence` 峰规则 | 仅筛查 | 不输出切点候选，不与 `plain` 混用 |
| `consensus` 排序 | 已验证 | 按 `method_count × max_score`，再按方法数和分数 |
| 迭代收缩 | 未验证 | 需要统计 1/2/3 轮收敛率和最终晋级正确率 |
| FireRed 概率阈值 | 不可迁移 | 没有对应模型输出 |
| ina 模型标签 | 不可迁移 | 没有对应模型输出 |

## 8. 附件

脚本用法：

```bash
python3 '/Users/zyaire/Daily/.sandbox-run/Multimodal Test File/Song/librosa_boundary_probe.py' \
  /path/to/audio.wav \
  --anchor-start 90 \
  --anchor-end 120 \
  --search-pad 8 \
  --peak-mode plain \
  --json /tmp/boundary.json
```

输出包含：

- `parameters`：本次实际使用的帧长、hop、FFT、mel、MFCC 参数；
- `vad`：能量 VAD 的阈值、激活比例和区间；
- `onsets`：瞬态候选；
- `candidates`：每个方法的局部峰；
- `consensus_candidates`：`logmel_1s`、`logmel_2s`、`mfcc_2s` 在 1 s 内合并后的候选，按 `rank_score` 排序；`prominence` 模式下为空；
- `decision_note`：提醒不能只凭分数选边界。

整轨筛查只能用另一套模式，且不能把结果当切点：

```bash
python3 '/Users/zyaire/Daily/.sandbox-run/Multimodal Test File/Song/librosa_boundary_probe.py' \
  /path/to/audio.wav \
  --anchor-start 0 \
  --anchor-end 120 \
  --search-pad 0 \
  --peak-mode prominence
```

`prominence` 命中后，必须回到同一区间用 `--peak-mode plain` 重新取候选。

标签字段：

```text
samples[].id / audio_path / duration / negative / events[]
events[].kind: Speech | Song | Music | SFX
events[].event: segment | switch | start | insert
events[].time / start / end
events[].confidence: high | medium | low
events[].precision: 估计精度
events[].evidence: 可复核依据
```

可复跑脚本：

```text
/Users/zyaire/Daily/.sandbox-run/Multimodal Test File/Song/librosa_boundary_probe.py
```

人工边界标签样例：

```text
/Users/zyaire/Daily/.sandbox-run/Multimodal Test File/Song/librosa_boundary_labels.example.json
```

上一轮原始测试结果：

```text
/Users/zyaire/Daily/.sandbox-run/omni-audio-261212-boundary2/REPORT.md
/Users/zyaire/Daily/.sandbox-run/omni-audio-261212-boundary2/results2.json
```

## 9. 未验证项

- 口播叠在连续音乐床上的通用边界规则；
- 同一首歌内副歌/主歌变化与换歌的可分性；
- 循环音频的重复检测；
- 纯环境声与低能量 SFX 的终点检测；
- 真实多说话人、多人声重叠场景。
- 宽边界经 Omni 复核后直接晋级的比例；
- 迭代 1/2/3 轮的收敛率和最终晋级正确率；
- `plain` 与 `prominence` 在真实长音频上的误报率。

在这些项完成验证前，librosa 只能提供候选边界，不能替代 Omni 的语义确认；它也不是最后一环节，最终晋级由 Omni 复核和迭代收缩共同决定。
