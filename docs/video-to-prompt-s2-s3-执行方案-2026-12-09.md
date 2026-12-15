# video-to-prompt s2/s3 执行方案

> 交接给其他执行者：按任务顺序修改与验证。本文件是方案；编写本文件时未修改 skill 代码，也未运行模型或测试。

**目标：** 完成 `s2_transitions` 的转场信号整合与 `s3_align` 的场景对齐，使最终时间线同时给出准确的原片闭合帧区间和基于实际显示时间戳的秒数。

**代码目录：** `/Users/zyaire/Daily/.sandbox-run/video-to-prompt-261209-11`

**本轮解释器选择：** 选 1A，固定使用 `/Users/zyaire/MediaCrawler/.venv/bin/python` 运行 `scripts/analyze.py` 和测试。`prepare_signals.py` 的 Python 子脚本使用 `sys.executable`，因此会跟随该解释器。执行者在运行前记录解释器解析后的实际路径、Python/cv2/numpy 版本，并验证能 import `cv2`、`numpy`、`s2_transitions`。本方案不安装包，也不修改全局 Homebrew 环境；记录借用其他项目 venv 的可重现性风险。命令行仍须能调用 `/opt/homebrew/bin/ffmpeg`、`/opt/homebrew/bin/ffprobe`，且 `PATH` 中包含 `/opt/homebrew/bin`，因为 rea_video 和信号采集使用外部 `ffmpeg/ffprobe`。OpenCV wheel 自带的视频编解码能力不能代替这些命令行调用。后续若要把 skill 独立部署，再单独建立并锁定专用环境，不把本轮环境选择视为永久依赖契约。

**测试素材：** `/Volumes/Task/Temp/Daily/.tmp/omni test 261203`。复制视频和已有 Omni JSONL 到独立测试目录，不覆盖原始测试集；所有测试复用 JSONL，不重新调用 Omni。需要模型时只调用配置中的 Qwen3.5-2B-4bit HTTP 端点。

**素材与 2B 调用选择：** 选 1A。只读复制所需源视频及匹配的 JSONL 到代码目录下 `.test-runs/inputs/`；240 帧 VFR 样本在 `.test-runs/` 内用 ffmpeg 合成，保留生成命令和逐帧 PTS。允许向配置中的 2B 端点发真实 HTTP 请求，预计约 50–150 次；先做一正一反的单帧预检，再按分支需要顺序调用，达到覆盖即停止。达到 150 次仍未完成时停止并报告，不盲目继续。日志只记来源条目、业务帧号、截图路径、原始回答、`prompt_tokens`、耗时与判定，不记密钥或图片 base64。Omni 必须复用 sidecar，不发起新的 SSH 模型调用。VFR 合成样本用于时间映射和 s2 验证；只有提供与其画面对应的 Omni 描述时，才将它用于 s3 语义对齐验收。现有素材若没有触发某个 `M≠N` 或真实 2B 分支，明确记录未覆盖，不能推断已通过。

**依据：** 代码目录下的 `SKILL.md`、`references/omni-stage.md`、`conf/config.conf`，以及本文的边界约定。若代码与边界约定冲突，以本文明确的帧归属规则为准；不要默默改变规则。

## 固定约定与验收口径

1. 原视频真实帧号为 `1…N`。场景和真实转场都使用两端包含的 `[start_frame,end_frame]`。`[0,0]` 仅是虚拟转场，原片没有第 0 帧，其 `after_frame=1`。
2. 真实转场 `after_frame=end_frame+1`。其前一个场景的终点为 `start_frame-1`，后一个场景的起点为 `after_frame`。例如 J `[59,59]`、A `[60,100]`、K `[101,103]`。下一转场未确定时，场景终点保持待定；最后一个场景最终收到第 N 帧。
3. 用原片每帧实际显示时间戳 PTS 算秒数。`start_s` 是起始帧显示开始时刻；`end_s` 是结束帧显示完的时刻，即下一帧 PTS，末帧取视频结束时间。秒数是播放范围端点，不改变闭合帧区间的归属。
4. `0.10s`、`0.40s`、`0.80s`、`2s`、`4s` 等时长门槛使用 PTS。配置中的 `scan_step=6` 仍表示相隔 6 个实际帧，不改成秒。`fps` 可保留为媒体信息，不能代替 VFR 时间轴。
5. hyperframes、scdet 和其他适合全片运行的信号可以全片运行。**只有 `flow` 的 `gif_digest` 必须在候选窗口 `[start−0.5s,end+0.5s]` 内运行，并且最后运行。** 无候选则跳过 flow，不设全片兜底。
6. s1 全片去重是刻意规则。其后描述不得丢失；降级、升级、合并和拆分要保留来源 `s{seg}#{entry}`，不能为了匹配数量删除条目。s2/s3 验证时间线与画面落位，不重新审判 Omni 描述内容是否真实。

## 任务 1：统一原片帧号与 PTS

**修改：** `scripts/common.py`；按需最小修改 `scripts/s1_semantic.py`、`scripts/s2_transitions.py`、`scripts/s3_align.py`。不要重构无关代码。

- [ ] 将 s1 已有的逐帧 `best_effort_timestamp_time` 读取逻辑提供给下游共用。同一个视频应以同一份 PTS 数组为时间依据，并核对数组长度等于实际解码帧数、时间戳非逆序。沿用 s1 已验证的 4 秒切段行为。
- [ ] 约定共用接口接受 **1 起始、两端包含** 的业务帧号：`frame_start_s(f)=PTS[f-1]`；`frame_end_s(f)=PTS[f]`（`f<N`）或视频结束时间（`f=N`）；`span_seconds(f0,f1)=frame_end_s(f1)-frame_start_s(f0)`。无效帧号报错，不静默夹到范围内。
- [ ] 把 s2/s3 里用于时长门槛、转场窗口、场景时长及最终秒数的 `(f1-f0)/fps`、`帧数/fps` 改为上述共用接口。按实际秒数定位窗口边界，再映射到真实帧号。
- [ ] 逐处审核闭区间比较。已知待查点：`common.seg_of_frame()` 使用 `< frame1`；`common.recompute_bounds()` 可能把场景终点放到下一转场起点或下一场景起点；`common.est_end()` 在视频末尾返回 `N-1`；s2 有 `lo == 0` 的首段判断，s1 的首段帧号却从 1 开始。逐处按本文固定约定改正。
- [ ] 不对所有检测器输出盲目加一。先用带已知切点的短视频确定 detect_shots、hyperframes、scdet、flow 各自的帧号原点，再在信号进入统一接口时归一化。保留原始号与归一化号的可追查记录。

**验证：** 25 fps、60 fps 和现有 240 帧 VFR 样本分别验证首末帧时间、4 秒分段映射与秒级门槛。构造 J `[59,59]`／A `[60,100]`／K `[101,103]`，断言 `J.after=60`、`A.end=K.start-1`，帧 59、60、100、101 的归属各不相同且正确。只测试真实边界和时间映射，不写镜像实现的空泛测试。

## 任务 2：接通 s2 的统一信号输入

**修改：** `scripts/analyze.py`、`scripts/prepare_signals.py`、`scripts/s2_transitions.py`、`scripts/signals_reducers.py`；必要时修改 `signals/*.json` 与 `scripts/_vendor/hf_measure.py`。

- [ ] 保留 hyperframes 与 scdet 的全片运行。入口当前的全片窗口可继续用于 hyperframes，但结束时间要取实际视频结束时间，不能以 `最后帧号/fps` 截断 VFR 视频。不要把 hyperframes 改成仅候选窗口运行。
- [ ] 让 s2 直接消费 `OUT/signals.json`，删除入口为旧 `load_sources()` 搬运 `flow.csv`、`scdet.txt`、`hyperframes-cuts.json` 的过渡逻辑。`signals.json` 当前只有归一化节点；s2 的 `predict_end` 等仍需要 framedelta 逐帧测量、scdet 分数和 hyperframes cuts/events。扩展统一产物以保留这些必要测量值，例如 `measurements` 字段，同时保留现有 `sources`、`merged`、`meta`。s2 不再回读三份原始文件。
- [ ] 不改变现有七类检测器及三层优先规则的判据。输入格式改变前后，对同一组固定信号，应得到同一组转场节点和类型；若因帧号归一化而变化，逐条记录原始号与业务帧号。
- [ ] s2 最终给出有序真实转场，每条至少包含 `start_frame`、`end_frame`、`after_frame`、`type`、`src`；逐 4 秒段保留 `M/N/M2` 与判定。校验转场区间在 `1…N` 内、无互相重叠、`after_frame=end_frame+1`，且 `[0,0]` 不混入真实信号列表。
- [ ] **默认 flow 关闭时确定转场终点：** 当前 `fd` 为空，`predict_end(fd,...)` 不会得到恢复点；现有 `groups=[[n] for n in picked]` 实际是每组一个入选信号，不能假称已有“同组多路证据”。保留三层优先级的选点结果，先以**入选信号自身**明确给出的闭合 `span` 作为终点兜底：`end_frame=max(start_frame, selected.span[1])`；单帧信号就是单帧转场。若要让其他信号延长终点，须先从互斥和过滤后的候选中建立可追溯的支持组：支持信号必须覆盖选定起点且类型相容，不把仅在竞争窗口内相邻的跨度直接取并集。无论哪种来源，终点都不得超过下一转场起点前一帧、视频末帧和 0.8 秒上限。记录 `end_source=signal_span`、支持来源与裁剪原因；flow 启用且 Otsu 恢复点有效时沿用该结果。用单帧硬切、多帧渐变和相邻但不同事件三种确定样本验证，避免兜底把场景帧吞进转场。

**验证：** 使用已有 Omni JSONL 与对应视频分别测试 25 fps、60 fps、VFR。保留 `signals.json`、s2 产物、各信号原始输出和日志。人工对照实际切点的前一帧、转场帧及 after 帧，不能只依赖数量断言。

## 任务 3：仅在候选窗口运行 flow

**修改：** `scripts/prepare_signals.py`、`scripts/analyze.py`、`signals/flow.json`；补齐目前缺失的 `scripts/_vendor/flow_windows.py`（若执行者选择同等最小实现，须保持规则文件与脚本路径一致）。

- [ ] 默认 `flow.enabled=false` 保持不变。默认流程由其余信号和 detect_shots 形成最终 s2，不等待 flow。
- [ ] 启用 flow 的流程分两次计算 s2：先用非 flow 信号得出初步候选转场；把候选按实际 PTS 换成秒范围，并各向两侧扩 0.5 秒、夹在视频时长内；合并重叠窗口后才运行 `gif_digest`；最后将 flow 结果并入 `signals.json` 并重算一次最终 s2。flow 永远排在其他信号后。
- [ ] 没有候选窗口时记录“flow 跳过”，不得把整片交给 `gif_digest`。每个 flow 调用记录其窗口秒数与所覆盖的原片帧号，供验收内存范围。
- [ ] 归一化 flow 输出时保留 s2 终点预测需要的逐帧字段；新增信号若需要新判据，提供对应 reducer，不能仅凭 JSON 声明产生算法。

**验证：** 默认配置确认无 flow 调用。用测试副本启用 flow，检查每次调用窗口都来自初步候选且只覆盖候选±0.5 秒；无候选时为零次调用。比较最终 `signals.json` 与 s2 结果，确认 flow 确实可参与而非只生成一个未消费的文件。

## 任务 4：修正 s3 取帧与 2B HTTP 判定

**修改：** `scripts/common.py`、`scripts/s3_align.py`；保持 `conf/config.conf` 中 2B 端点和 `prompt/frame_check.md` 的单字回答契约。

- [ ] `frame_img(f)` 接收 1 起始业务帧号，传给 ffmpeg `select` 的实际解码序号是 `f-1`。`frame_img(1)` 必须为视频首帧，`frame_img(N)` 必须为末帧；`0`、`N+1` 报错。虚拟 `[0,0]` 不取图、不发给模型。
- [ ] 实际请求只发往 `http://192.168.1.112:18088/v1/chat/completions` 的 Qwen3.5-2B-4bit。先做一张明显符合、一张明显不符合描述的图像请求，记录业务帧号、截图、原始回答、`prompt_tokens`、解析结果；不要记录密钥。
- [ ] `ask()` 只接受明确的单字“是”或“否”。当前 `"是" in ans[:4]` 会将“不是”误判为真；“不是”、空串、多余解释和其他回答均视为违约并停止。当前 token 用量缺失时会绕过图片检查；应要求可核对的 `prompt_tokens` 且达到现有阈值，否则停止，不把文字图注当成真实看图结果。
- [ ] 用已验证的业务帧号执行 s3 的 after 探测、向前/向后扫帧和拆分判定；扫帧不得越过 `1…N`。保留 `M=N`、`M>N`、`M<N` 以及需要时的 `M2` 逻辑。转场未定前，不凭猜测给场景确定终点；新建或吸收转场后重新计算相邻边界。
- [ ] 所有降级、升级、合并和拆分后，最终结果仍可逐一追溯 s1 去重后保留的 `s{seg}#{entry}`。不要把复制到 `secondaries` 的来源记录误当成最终可见的独立场景。

**验证：** 用带首末帧编号的短视频核对 `frame_img(1)` 和 `frame_img(N)`。用固定回答覆盖“是”“否”“不是”“空串”“缺失 token 用量”。真实 HTTP 只在单帧预检及需要定位的分支触发；若选中的视频未触发 2B，另用可复现的分支输入触发一次，不把“流水线通过”记作“2B 已测”。

## 任务 5：最终时间线与端到端验收

**修改：** `scripts/s3_align.py`、必要的说明文档与聚焦的测试文件。完成后更新 skill 的快速开始与阶段验证记录，准确描述已验证范围。

- [ ] 最终场景与转场按业务帧号排序。首场景从 1 起；真实转场 `after=end+1`；每个场景的已确认终点为下一转场 `start-1`；末场景到 N。若存在未定边界，输出应明确标示待定并使验收失败，不能伪装成已对齐。
- [ ] **7-list.json 输出选 1A：** 保留已有顶层 `segments`、`scenes`、统计及决策记录，新增顶层 `timeline` 作为对外直接取用的有序时间线。第 0 条固定为 `{"kind":"transition","type":"virtual","start_frame":0,"end_frame":0,"after_frame":1,"start_s":0.0,"end_s":0.0}`；虚拟转场不映射视频 PTS。其后按最终闭合帧区间交替放场景和真实转场。场景条目带描述、候选及来源；真实转场条目带 `type`、`src`、`after_frame`；两类真实条目均带 `start_frame/end_frame/start_s/end_s`，秒数由共用 PTS 接口计算。已有结构不改名，`analyze.py` 现有 `--md` 路径继续可用。
- [ ] `timeline` 只在 stage7 完成所有合并、拆分、吸收和新切点后生成一次。真实转场取最终有效集合：原转场与新切点合并，排除 `absorbed_trans`；不得把 `segments[*].trans` 中已失效的候选直接抄入。每对相邻最终场景之间应恰有一条真实转场，区间正好是 `[前场景.end_frame+1,后场景.start_frame-1]`；若最终有效转场与该空档不一致，停止并报告，不静默删除或拉伸。新建切点若没有像素类型证据，标明推断来源，不冒充已测出的硬切类型。
- [ ] `timeline` 是从现有最终 `scenes` 和有效转场生成的派生视图，不作为第二份可独立修改的状态。保存前断言 `timeline` 场景投影与顶层 `scenes` 的帧号、描述和来源一致，真实转场投影与有效转场一致；虚拟 `[0,0]` 仅出现在 `timeline`，不计入真实帧覆盖或真实转场统计。
- [ ] 对 `1…N` 逐帧检查：每帧恰好属于一个场景或一段真实转场；没有重叠、空白或把转场 after 帧归到转场内。检查最终秒数由 PTS 映射，VFR 视频不能按全片平均 fps 换算。
- [ ] 对照 `1-omni.json` 的去重后来源集合与最终场景、候选、合并来源集合，确认来源均可追溯。只允许 s1 的既定去重记录解释条目减少。
- [ ] 将视频及同名 `<视频名>.0-omni.jsonl` 放入独立输入目录，运行 `analyze.py <video> --keep-tmp`。检查 stderr 显示复用 JSONL、没有 SSH Omni；stdout 是单个可解析 JSON。使用默认配置和启用 flow 的测试副本各跑一次。

**验收素材：** 现有测试集的 25 fps、60 fps 视频及 240 帧 VFR 素材；还需一条能触发 s3 的 `M≠N` 与真实 2B 判定的素材。若现有样本不覆盖某分支，构造确定性的短输入补齐该分支，不重复运行无关样本。

**最终通过条件：** 默认和启用 flow 两种配置均能完成；2B 的真实 HTTP 判定可信；闭合帧区间无重叠、无漏帧地覆盖 `1…N`；秒数来自实际 PTS；s1 保留的 Omni 描述在后续阶段均可追溯。任一条件失败时，记录首次失败输入和中间产物，不能以一次成功退出代替验收。

## 交回给审阅者的材料

1. 代码修改清单或 diff、测试时的代码版本；所有修改仅在代码目录内进行。
2. 默认和启用 flow 两次运行的 `signals.json`、s2 产物、最终 `7-list.json`、stderr 日志和测试命令。测试产物放代码目录下独立的 `.test-runs/`，不覆盖原测试集。
3. 2B 请求记录：业务帧号、实际截图、原始回答、`prompt_tokens`、解析结果；不要附密钥。
4. 25/60 fps、VFR 的 PTS 对照，以及 J `[59,59]`／A `[60,100]`／K `[101,103]` 的边界检查结果。
5. 对照原片抽查的转场前一帧、转场帧和 after 帧；若未通过，附首次失败的输入、断言和相关中间文件。
