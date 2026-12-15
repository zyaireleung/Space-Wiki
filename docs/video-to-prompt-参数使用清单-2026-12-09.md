# video-to-prompt 当前版参数使用清单（2026-12-09）

> 本文件记录当前生产草稿的参数来源、当前值、实际消费者和生效状态。
>
> 快照目录：`/Users/zyaire/Daily/.sandbox-run/video-to-prompt-261209-16`
>
> 旧文档 `/Users/zyaire/ToDo/docs/2026-12-08-video-to-prompt-信号源清单.md` 保持不变。

## 0. 先看结论

当前版本不是“所有行为都能只改 `conf/config.conf`”：

- `[omni]`、`[omni_remote]`、`[frame_check]`、`[tmp]` 的当前条目都由代码读取。
- `[threshold]` 中只有 `seg_sec` 和 `dedup_sim` 直接由配置读取。
- `[threshold]` 的 `hard`、`gap`、`scene`、`may_merge`、`must_split`、`scan_step`、`change_max`、`head`、`win` 没有被 `common.py` 读取。
- `gap`、`scene`、`may_merge`、`must_split`、`change_max`、`head`、`win` 在代码里各自有同名或同义的硬编码值；当前值与配置相同，但修改配置不会改变行为。
- `hard` 当前没有实际消费者。
- `scan_step` 当前没有消费者；s3 的扫描偏移和步长写死为“起点后 3 帧、每次 6 帧”。
- `flow` 默认关闭。因此默认运行不会产生 `framedelta` 测量，也不会使用 `anchored_otsu` 终点预测；转场终点默认来自信号自身的闭合区间。

## 1. 参数状态标记

| 标记 | 含义 |
|---|---|
| `生效` | 运行时直接读取该参数，修改后会改变对应行为或连接目标 |
| `规则` | 由 `signals/*.json` 决定；规则文件是运行时入口 |
| `硬编码` | 值写在 Python 源码中，修改配置文件不会生效 |
| `仅记录` | 会写进中间 JSON，但当前算法不消费 |
| `运行时保护` | 超时、等待、断言、令牌下限或内存保护，不作为业务可调阈值 |

## 2. 入口、解释器与公共开关

### 2.1 命令入口

当前入口：`scripts/analyze.py`

| 参数/输入 | 当前行为 | 状态 |
|---|---|---|
| `<video>` | 必填的原片路径；先复制成临时目录中的 `input/video.mp4` | 生效 |
| `--keep-tmp` | 保留本次临时目录；不传则结束即删 | 生效 |
| `--md` | 在视频旁额外写同名 `.md`；默认不写 | 生效 |
| `--semantic-only` | 只跑到 `3-semantic.json`，不跑转场和 2B | 生效 |
| `<视频同名>.0-omni.jsonl` | 存在时跳过 Omni 调用和 35B 等待，但之后仍校验段序、段数和字段 | 生效 |
| stdout | 只输出最终 JSON | 生效 |
| stderr | 进度、阶段日志、错误和保留目录信息 | 生效 |

### 2.2 环境变量

| 变量 | 当前作用 | 状态 |
|---|---|---|
| `V2P_IN` | 覆盖 input 目录；`analyze.py` 运行时会设置为临时 input | 生效 |
| `V2P_OUT` | 覆盖 output 目录；`analyze.py` 运行时会设置为临时 output | 生效 |
| `V2P_CONF` | 覆盖 `conf/` 目录；设置后目录无效会直接退出 | 生效 |
| `V2P_PROMPT` | 覆盖 `prompt/` 目录；设置后目录无效会直接退出 | 生效 |
| `V2P_VERBOSE` | 非空时输出断言通过项和 `save()` 日志 | 生效 |
| `DSH_FRAMEDELTA_MAX_BYTES` | `gif_digest` 解码内存上限；未设时 2.5 GiB，非正数关闭上限 | 运行时保护 |
| `HF_CLI` | 理论上可由环境传入，但当前 `signals/hyperframes.json` 会覆盖它 | 受规则覆盖 |

### 2.3 外部解释器与工具

| 项 | 当前值 | 状态 |
|---|---|---|
| Python | Skill 已验证 `/Users/zyaire/MediaCrawler/.venv/bin/python`（Python 3.11，含 cv2、numpy、Pillow） | 环境前置 |
| ffmpeg | `/opt/homebrew/bin/ffmpeg` | 硬编码 |
| ffprobe | `/opt/homebrew/bin/ffprobe` | 硬编码 |
| 2B 密钥文件 | `~/.dsh/.env` | 硬编码 |
| Hyperframes CLI | `/Users/zyaire/openmotion/node_modules/.bin/hyperframes` | 规则参数 |

## 3. `conf/config.conf` 逐项清单

### 3.1 `[omni]`

Omni 通过 SSH 在远端 Python 进程内调用 `mlx_vlm`，不是 HTTP 调用。视频、worker、prompt 和结果通过共享目录交换。

| 参数 | 当前值 | 实际用法 | 状态 |
|---|---:|---|---|
| `model_path` | `/Users/zyaire/.omlx/models/Qwen3-Omni-30B-A3B-Instruct-4bit` | 传给远端 `omni_worker.py --model` | 生效 |
| `fps` | `12` | 同时传给 `apply_chat_template()` 和 `generate()` | 生效 |
| `max_pixels` | `45000000` | 写入 `processor.video_processor.max_pixels`，并读回校验 | 生效 |
| `max_tokens` | `2048` | 传给 `generate()` | 生效 |
| `temperature` | `0.0` | 传给 `generate()` | 生效 |
| `top_k` | `1` | 传给 `generate()` | 生效 |
| `top_p` | `0.1` | 传给 `generate()` | 生效 |

`omni_worker.py` 另外固定：

| 固定参数 | 当前值 | 作用 |
|---|---:|---|
| MLX cache limit | 2 GiB | `mx.set_cache_limit(2 * 1024 ** 3)` |
| `min_p` 记录值 | `0.0` | 写入结果 `gen`，没有作为 `generate()` 参数传入 |
| 复读周期下限 | 8 字 | 连续 3 次相同周期才判原文复读 |
| 句子复读保护 | 前 40 字 | 截断抢救时遇到相同前缀即停止 |

### 3.2 `[omni_remote]`

| 参数 | 当前值 | 实际用法 | 状态 |
|---|---|---|---|
| `host` | `192.168.1.112` | SSH 状态查询、Omni worker 启动、`shasum` 和 `cat` 取回 | 生效 |
| `python` | `/Users/zyaire/.omlx/mlx-vlm/venv/bin/python` | 远端 Omni worker 的解释器 | 生效 |

### 3.3 `[frame_check]`

2B 通过 HTTP 调用，接口是 OpenAI 兼容的 `/v1/chat/completions`。

| 参数 | 当前值 | 实际用法 | 状态 |
|---|---:|---|---|
| `base_url` | `http://192.168.1.112:18088/v1/chat/completions` | 单帧二元判断请求地址 | 生效 |
| `model` | `Qwen3.5-2B-4bit` | 请求模型名，也是按需加载的模型名 | 生效 |
| `key_env` | `M2MAX_API_KEY` | 从 `~/.dsh/.env` 找这个名称对应的值 | 生效 |
| `timeout` | `120` 秒 | 2B 请求和模型加载请求的超时 | 运行时保护 |
| `max_tokens` | `8` | 限制回答只可能很短 | 生效 |
| `temperature` | `0` | 请求采样参数 | 生效 |
| `top_k` | `1` | 请求采样参数 | 生效 |
| `top_p` | `0.1` | 请求采样参数 | 生效 |
| `size` | `original` | `original` 不缩放；数字表示最长边上限，短边等比推算 | 生效 |
| `desc_max_chars` | `120` | `first2()` 截取前两句后的硬上限 | 生效 |
| `token_floor` | `400` | `prompt_tokens` 低于此值即停止 | 运行时保护 |

其他请求固定值：

| 固定项 | 当前值 |
|---|---|
| 思考开关 | `chat_template_kwargs.enable_thinking = false` |
| 抽帧格式 | JPEG，ffmpeg `-q:v 2` |
| 回答契约 | 只接受恰好 `是` 或 `否` |
| 无 tokens | 立即停止，不把空值当零 |
| 2B 状态接口 | `<base_url 去掉 /v1/...>/v1/models/status` |
| 2B 加载接口 | `POST /v1/models/<URL-encoded model>/load` |

### 3.4 `[tmp]`

| 参数 | 当前值 | 实际用法 | 状态 |
|---|---|---|---|
| `omni_dir` | `/Volumes/Task/Temp/Daily/.tmp` | 创建 `v2p-omni-*` 中转目录；远端必须能看到同一路径 | 生效 |
| `clean_omni_output` | `true` | 仅在远端成功且 JSONL 经 SSH 校验、原子发布后删除；失败保留 | 生效 |

### 3.5 `[threshold]`

| 参数 | 当前值 | 当前实际结果 | 状态 |
|---|---:|---|---|
| `hard` | `0.10` | `common.py` 定义了 `T_HARD=0.10`，但当前没有消费者 | **配置未生效；代码常量也未使用** |
| `gap` | `0.40` | 配置不读取；s3 用硬编码 `T_GAP=0.40` 作为短场景合并下界 | **配置未生效；对应行为硬编码** |
| `scene` | `0.80` | 配置不读取；s3 用硬编码 `T_SCENE=0.80` | **配置未生效；对应行为硬编码** |
| `may_merge` | `2.00` | 配置不读取；s3 用硬编码 `T_MAY=2.00` | **配置未生效；对应行为硬编码** |
| `must_split` | `4.00` | 配置不读取；s2/s3 用硬编码 `T_MUST=4.00` | **配置未生效；对应行为硬编码** |
| `seg_sec` | `4.00` | Omni 定长分段、段数、每段秒边界 | 生效 |
| `dedup_sim` | `0.80` | 与全片此前所有保留条目做 `difflib` 相似度比较，达到即删 | 生效 |
| `scan_step` | `6` | 配置不读取；s3 三段扫描代码都写死 6 帧 | **配置未生效** |
| `change_max` | `0.80` | 配置不读取；s2 用硬编码 `MAX_CHANGE_S=0.8` | **配置未生效；对应行为硬编码** |
| `head` | `0.40` | 配置不读取；s2 用硬编码 `HEAD_S=0.4` | **配置未生效；对应行为硬编码** |
| `win` | `0.40` | 配置不读取；s2 用硬编码 `WIN_S=0.4` | **配置未生效；对应行为硬编码** |

截至本快照，上表中真正可作为配置调整的业务阈值只有：

```text
seg_sec    = 4.00
dedup_sim  = 0.80
```

## 4. s1_semantic：Omni 与语义预处理

### 4.1 分段、抢救、去重

| 规则 | 当前值/条件 | 状态 |
|---|---|---|
| 分段长度 | `seg_sec=4.00` 秒 | 生效 |
| 帧映射 | 根据原片每帧 PTS 映射；业务帧号 1 起始、两端包含 | 硬编码规则 |
| 段尾 | 最后一段用视频实际结束时间 | 硬编码规则 |
| 截断抢救 | `entries` 为空时从 `raw` 正则提取；按句号切分；前 40 字复读即停 | 硬编码 |
| worker 原文复读 | 最小周期 ≥8 字，连续 3 次即截断 | 硬编码 |
| 条目去重范围 | 全片，与所有此前保留文本比较 | 硬编码规则 |
| 去重阈值 | `dedup_sim=0.80` | 生效 |
| 去重动作 | 达到阈值只保留第一条，后面相同或高度相似条目删除 | 硬编码规则 |

### 4.2 合并与分级

| 规则 | 当前值/条件 | 状态 |
|---|---|---|
| 段首合并 | 非首段、段首条目、且该段至少 2 条时，并入上一单元作候选 | 硬编码规则 |
| 单条段保护 | 段内只有 1 条时不合并，保留为该段自己的描述 | 硬编码规则 |
| 一级判定 | 文本以 `画面` 开头 | 硬编码规则 |
| 二级判定 | 文本以 `镜头` 开头 | 硬编码规则 |
| 首条强制一级 | 全片第一条若不是 `画面`，仍强制为一级，以承接虚拟 `[0,0].after=1` | 硬编码规则 |
| 其他开头 | 记为 `other`，s3 断言要求最终为 0 | 硬编码规则 |

## 5. 信号规则 `signals/*.json`

### 5.1 启用状态

| 规则 | 当前状态 | 当前运行范围 |
|---|---|---|
| `hyperframes` | 启用 | 首遍先给一个覆盖全片的 `[1,N]` 锚点 |
| `scdet` | 启用 | 全片 |
| `flow` | **关闭** | 若启用，只在 s2 初步候选窗口里跑 |
| `rea-video shots` | 启用 | s2 对全片建立缩略图轨迹并检测 |

### 5.2 `signals/hyperframes.json`

| 参数/行为 | 当前值 |
|---|---|
| `enabled` | `true` |
| CLI | `/Users/zyaire/openmotion/node_modules/.bin/hyperframes` |
| 首遍窗口 | `analyze._seed_list4()` 生成全片 `[1,N]` |
| 自然秒边界 | `start_s/end_s` 由 PTS 得出；没有秒时才退回帧号/fps |
| 窗口扩展 | `hf_measure.py --pad` 默认 `0.5s`，并夹到视频时长内 |
| `measure cuts` 超时 | 120 秒 |
| `measure events` 超时 | 180 秒 |
| 保留事件 | `cut`、`flash`、`change` |
| 丢弃事件 | `hold`、`appear`、`disappear` 不作为边界 |
| 帧号归一 | 按 Hyperframes 的 `t` 秒映射回原片 PTS；`frame_raw` 保留原检测器帧号 |

### 5.3 `signals/scdet.json`

| 参数/行为 | 当前值 |
|---|---|
| `enabled` | `true` |
| ffmpeg 滤镜 | `scdet=threshold=10,metadata=print` |
| 日志级别 | `info`，否则 metadata 行会被吞掉 |
| 节点判据 | 分数 `>= 10.0` |
| 连续段合并 | 相邻命中帧间隔 `<= 2` 帧即合并 |
| 输出类型 | `peak` |
| 帧号归一 | 原始 `frame:N` 加 1，变成业务帧号 |

### 5.4 `signals/flow.json`

| 参数/行为 | 当前值 |
|---|---|
| `enabled` | `false` |
| 前置要求 | 已有初步 `4-list.json.boundaries` |
| 窗口扩展 | `--pad 0.5` 秒 |
| 重叠窗口 | 合并后再分别切片 |
| 无候选 | 零次 `gif_digest` 调用，不跑全片兜底 |
| 输出 | 汇总 `flow.csv`；窗口记录写入 `flow.csv.windows.json` |
| 解码内存上限 | 默认 2.5 GiB；可设 `DSH_FRAMEDELTA_MAX_BYTES` |
| 节点判据 | 仅 `kind == "jump"` |
| 连续 jump 合并半径 | `transition_gap_ms=250`，按传入 fps 换算 |

当前默认运行因 `enabled=false`，以上 flow 阈值都不会参与转场结果。

## 6. `rea_video.shots` 固定检测参数

入口调用使用默认值：

```text
min_shot_s     = 0.35 秒
cut_threshold  = 0.30
dissolve       = true
```

### 6.1 公共轨迹与硬切

| 参数 | 当前值 | 作用 |
|---|---:|---|
| `THUMB_W` | 96 px | 逐帧缩略图宽度；内存与检测精度的共同尺度 |
| 分数 | `0.6×直方图距离 + 0.4×clip(灰度差×4, 0, 1)` | 硬切基础分数 |
| 局部基线半径 | `max(4, round(fps×0.5))` 帧 | 比较局部中位数 |
| 强切 | `score > 0.30`、`score > 局部中位数×2.5+0.06`、变化像素 `>0.25` | 硬切主判据 |
| 相对变化切 | 变化占比 `>0.45`、`>局部变化中位数×3+0.2`、`score > 局部基线×4+0.03` | 硬切补充判据 |
| 静止版面互换 | 直方图距离 `>0.25`、变化占比 `>0.18`、前 3 帧几乎不动等 | 幻灯片/卡片切页 |
| `SHORT_SHOT_S` | `0.12` 秒 | 两侧均为干净硬切时允许的极短镜头 |

### 6.2 主要类型阈值

| 类型 | 当前核心参数 |
|---|---|
| `jump` | 变化占比 `≥0.17`；至少为两侧中位数的 `2.5` 倍加 `0.02`；两侧各静 `2` 帧；回切比 `≥0.7` |
| `fade` | 暗场 `< min(10, 全片中位亮度×0.35)` 或亮场 `>248`；持续 `≤2.5s`；段内最低缩略图标准差 `<4.0` |
| `dissolve` | 三尺度约 `0.12/0.20/0.45s`；两端差异覆盖 `≥15%`；`alpha∈[0.2,0.8]`；残差 `<0.20` |
| `wipe` | 窗口 `0.3/0.6/1.0/1.6s`；网格 `6×8`；纹理均值 `≥4.0`；多块区间多数匹配旧/新画面 |
| `flash` | 起始亮度跃升 `>40`；衰减超过 1 帧且不超过 `1.5s` |
| `mg_transition` | 冻结段 `≥0.4s`；两个冻结段中点画面差异面积 `>12%` |
| 最小普通镜头 | `0.35s` |

## 7. s2_transitions：固定选择与终点参数

### 7.1 三层优先级

| 层 | 当前阈值/规则 | 配置入口 |
|---|---|---|
| `change` 预排除 | 转场 span 超过 `0.8s` 即排除 | **硬编码** `MAX_CHANGE_S=0.8` |
| 现象互斥 | `flash > cut`；`fade/dissolve > change` | 硬编码 |
| `[0,0]` 压头 | 起点早于 `0.4s` 的候选排除 | **硬编码** `HEAD_S=0.4` |
| 区间竞争窗口 | `0.4s` | **硬编码** `WIN_S=0.4` |
| 单窗口选择 | 范围大 > 确认源多 > 起点靠后 | 硬编码 |
| 单向取代 | 后候选可取代前候选，前不反向取代后 | 硬编码 |
| 相邻转场合并 | 直接相邻，或两转场合计跨度 `<0.4s` 即合并 | **硬编码** `GAP_S=0.4` |

### 7.2 终点预测

| 参数 | 当前值 | 实际条件 |
|---|---:|---|
| `DELTA_S` | `0.067s` | 起点前回看约 2 帧 @30fps；按 PTS 定位 |
| `SLIDE_S` | `(0.5, 1.0, 1.5)` 秒 | 滑窗逐级放大 |
| 单窗口最少帧数 | 8 | 少于 8 帧不预测 |
| 有效动作样本 | 至少 3 帧 | 不足则不预测 |
| 三类分类 | 精确枚举三类 Otsu | 恢复、尾部、爆发 |
| 恢复判据 | 峰值后连续 2 帧落入低类 | 前一帧作为转场终点 |
| 最大转场时长 | `0.8s` | PTS 计算，不用固定 fps |
| 默认终点 | 信号自身闭合 span | flow 关闭时通常走这里 |

### 7.3 会写入 `4-list.json.params` 但未必参与计算的值

| 参数 | 当前值 | 状态 |
|---|---:|---|
| `SIG_GAP_S` | `0.25s` | 仅记录到 `4-list.json.params`；未参与当前 `build_boundaries()` |
| `SLIDE_S` | `[0.5, 1.0, 1.5]` | 参与 flow/framedelta 可用时的终点预测 |
| `TIER` | 类型优先级字典 | 在类型平票时参与选择 |
| `EPS` | `1e-6` | 时间和区间边界比较容差 |

### 7.4 重复声明但未使用的 `TH`

`s2_transitions.py` 与 `signals_reducers.py` 都声明了这组值：

```text
still_energy        0.8
still_changed_frac  0.02
still_dx_dy         0.5
transition_gap_ms   250
spike_factor        1.5
spike_offset        3.0
jump_hsv_score      18.0
jump_ncc            0.55
```

- 在 `s2_transitions.py` 中，这一整组 `TH` 当前没有消费者。
- 在 `signals_reducers.py` 中，只有 `transition_gap_ms` 被 `framedelta_nodes()` 使用。
- flow 启用时，`gif_digest.py` 自己还有同值 `TH` 字典，真正的帧差分分类在那里执行。

## 8. s3_align：对齐、扫描与最终时间线

### 8.1 场景时长规则

| 规则 | 当前值 | 来源 |
|---|---:|---|
| 短场景下界 | `<0.8s` 触发合并/降级判断 | `T_SCENE=0.8` 硬编码 |
| 初始合并候选下界 | 短场景时长 `≥0.4s` 且合并后 `<0.8s` 才进入初始合并 | `T_GAP=0.4` 硬编码 |
| 初始合并上界 | 合并后必须 `≥0.8s` 且 `<2.0s` | `T_MAY=2.0` 硬编码 |
| 超长场景 | `>4.0s` 标为待拆 | `T_MUST=4.0` 硬编码 |
| 拆分两侧下界 | 左侧和右侧都 `≥0.8s` | `T_SCENE=0.8` 硬编码 |
| 末场景 | 默认可收到第 N 帧；若视频以转场收尾，则末场景止于转场前 | 硬编码规则 |
| 闭环上限 | stage7 最多 200 轮 | 运行时保护 |

### 8.2 2B 扫描

| 阶段 | 首问位置 | 后续步长 |
|---|---:|---:|
| s3 stage6 往后扫 | `anchor + 3` | `+6` 帧 |
| s3 stage6 往回扫 | `anchor - 3` | `-6` 帧 |
| s3 stage6 拆分 | 先问转场 `after_frame`，再问 `after+3` | `+6` 帧 |
| s3 stage7 拆分 | 先问转场 `after_frame`，再问 `after+3` | `+6` 帧 |

这些值全部硬编码；`[threshold].scan_step=6` 不控制它们。

### 8.3 2B 判定保护

| 规则 | 当前值 |
|---|---:|
| 图片尺寸 | `[frame_check].size` |
| 描述长度 | `[frame_check].desc_max_chars=120` |
| 生成上限 | `[frame_check].max_tokens=8` |
| `prompt_tokens` 下限 | `[frame_check].token_floor=400` |
| 显式回答 | 仅 `是` 或 `否` |
| 请求日志 | `output/2b-calls.jsonl`，记录帧号、截图名、回答、tokens、解析结果、描述，不记密钥 |

### 8.4 最终 `7-list.json.timeline`

| 规则 | 当前口径 |
|---|---|
| 帧号 | 1 起始、两端包含 |
| 秒数 | 原片 PTS 计算；`end_s` 是结束帧播放完的时刻 |
| 首条 | 虚拟转场 `[0,0]`，`after_frame=1` |
| 交替结构 | 虚拟转场 → 场景 → 真实转场 → 场景 → … |
| 帧覆盖 | 第 1…N 帧每帧且仅属于 timeline 中一个条目 |
| 视频末尾 | 末条可以是收到 N 的场景，也可以是结束于 N 的真实转场 |

## 9. 运行时保护与模型生命周期

### 9.1 Omni 运行前

仅当没有 sidecar、需要现场跑 Omni 时执行：

| 项 | 当前值 | 行为 |
|---|---:|---|
| 等待模型名 | `Qwen4-35B-A3B-4bit` | 若状态接口显示它已加载，不启动 Omni |
| 最长等待 | 20 分钟 | 超时退出 |
| 轮询间隔 | 30 秒 | 再查 `/v1/models/status` |
| 状态 HTTP 超时 | 10 秒 | 连不上则停止；此阶段查询失败不静默继续 |
| SSH 内存查询超时 | 20 秒 | `hw.memsize` + `vm_stat` |
| 空闲内存门槛 | **无独立门槛** | 只检查 35B 是否已卸载，不检查 free/inactive 达到某 GB |
| 主动卸载/加载 | 无 | 依赖 18088 服务自身的空闲卸载策略 |

### 9.2 Omni 结果回收

| 项 | 当前行为 |
|---|---|
| 中转目录 | `[tmp].omni_dir/v2p-omni-*` |
| worker | 远端进程内加载一次模型，串行处理所有 4s clip |
| 正式结果 | SSH `cat` 读取远端 JSONL；本地共享目录不直接作为正式来源 |
| 完整性 | 远端 sha256 与本地收到的字节 sha256 必须相同；拒绝 NUL、非 UTF-8、空文件 |
| 段校验 | `task_id` 必须依次为 `s00…sNN`，且每行有 `entries` 和 `raw` |
| 发布 | 写临时文件、`fsync`、`os.replace` 原子发布 |
| 清理 | 只有全程成功后才按 `clean_omni_output` 删除远端中转目录 |

### 9.3 2B 运行前

s2 完成后、进入 s3 前：

| 项 | 当前行为 |
|---|---|
| 已加载 | 直接使用 |
| 未加载 | `POST /v1/models/Qwen3.5-2B-4bit/load` |
| 加载返回后再查 | 必须看到状态为 loaded，否则失败 |
| 加载超时 | 复用 `[frame_check].timeout=120s` |

### 9.4 Flow 内存保护

| 项 | 当前值 |
|---|---:|
| 整片 flow | 禁止 |
| 窗口外扩展 | `0.5s` |
| `gif_digest` 默认解码上限 | 2.5 GiB |
| 超限行为 | 在解码前退出 |
| 环境变量覆盖 | `DSH_FRAMEDELTA_MAX_BYTES` |

## 10. 当前版本参数变更时的安全结论

### 可以直接改配置并期待生效

- Omni 模型路径、采样 fps、像素上限、生成长度与采样参数。
- Omni SSH 主机和远端 Python。
- 2B 地址、模型名、密钥变量、请求超时、图片尺寸、描述长度和 token 下限。
- NAS 中转根目录、Omni 成功后清理开关。
- Omni 分段长度与全片去重相似度。
- 信号开关、外置命令参数和规则执行顺序（`signals/*.json`）。

### 改 `config.conf` 当前不会生效

- `hard`、`gap`、`scene`、`may_merge`、`must_split`。
- `scan_step`。
- `change_max`、`head`、`win`。

要调整这些值，当前必须同步修改并验证：

- `scripts/common.py`
- `scripts/s2_transitions.py`
- `scripts/s3_align.py`
- 对应断言和测试，否则配置、行为、文档会三套口径。

## 11. 当前快照指纹

用于确认本清单对应的源码和配置：

| 文件 | SHA-256 |
|---|---|
| `conf/config.conf` | `37b288225b244d581ef478050397c10fe20cc1d352be383ff2003fd31bcebd69` |
| `scripts/common.py` | `306dda638212b04d7c7975e8668b4ce17b6d7db6691ab7c6537061a0b2a2ff62` |
| `scripts/analyze.py` | `73f49afda852910ac33f44505a781089bb2f717e31ffd5139e786abf9616182d` |
| `scripts/s1_semantic.py` | `a6422ea9c027fd45f8a23b75cd8737968b651e8293fb33c311cc82726e3ea19f` |
| `scripts/s2_transitions.py` | `717f1e70c9cd08a7bdcd905fee83f0fe65653e3d562dcb79239f7d2c31494dff` |
| `scripts/s3_align.py` | `36e71a2050a346a14c5a3d3e2a5f103ea78579378645de1bf4082900b06bc8fb` |
| `scripts/signals_reducers.py` | `a7cd16f8b6e309014cb29b6562574829a434adb12462407e3be26d94e35db6d3` |
| `scripts/_vendor/rea_video/shots.py` | `dbb38f5ea532ee884b58e451d3925ff8b25d11609695d3d946ce8b8cf78bbd67` |
| `scripts/_vendor/gif_digest.py` | `242d27a4f26ee18457448beb04ce3de74ebb91103284729896adf500b6f32e18` |
| `signals/flow.json` | `7a5c8176ada9c8293dd5cf5d3dab50103184ce8178313a6d8fbcfc95c910b9e7` |
| `signals/hyperframes.json` | `b846be305b6f230968addcdb7a4b596fef3a7fb023bd3da08b94fdcc1dbcce77` |
| `signals/scdet.json` | `267de0c06ae6204cfccbeeb70fbddeecc28403eabfe6b38e686dfc4825618c81` |

