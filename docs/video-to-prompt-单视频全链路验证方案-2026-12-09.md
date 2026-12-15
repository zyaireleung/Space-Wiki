# video-to-prompt 单视频全链路验证方案

**目标：**验证只给一个视频、没有 Omni sidecar 时，`analyze.py` 能完成切段、NAS 中转、SSH 远端 Omni、JSONL 回收与校验，再顺序完成 s1/s2/s3，输出可直接使用的时间线。本方案只规定验证，不修改 skill，也不把复用 JSONL 的成功算作全链路成功。

**代码：**`/Users/zyaire/Daily/.sandbox-run/video-to-prompt-261209-11`。**测试输出：**在该目录新建 `.test-runs/fullchain-<时间>/`；原始视频和 `/Volumes/Task/Temp/Daily/.tmp` 内的材料只读。使用 `/Users/zyaire/MediaCrawler/.venv/bin/python`，`PATH` 包含 `/opt/homebrew/bin`。远端 SSH/共享目录/模型路径沿用 `conf/config.conf`，不在报告中记录密钥。

**本轮分层：**任务 1 是必须通过的单视频全链路验收；任务 2、3 是已登记缺口的定向补测，结果分别记载，不用它们的失败否定已经通过的其他素材范围。Omni 必须完整退出、JSONL 校验通过，才能进入转场与 2B。不要同时启动两个模型任务；先观察现有服务状态，不擅自停启 18088 服务。

## 任务 1：没有 sidecar 的完整运行（必做）

1. 在 `.test-runs/fullchain-<时间>/inputs/` 复制 `.test-runs/inputs/v19.mp4` 为 `v19-live.mp4`。记录源与副本 SHA256。确认同目录没有 `v19-live.0-omni.jsonl`；不要移动或删除既有 sidecar。v19 为 1920×1080、25 fps、429 帧、约 17.193 秒，已有缓存跑批可作结构对照。
2. 记录解释器、`cv2`/`numpy`、ffmpeg/ffprobe 版本，当前配置的非密钥项；确认共享目录可写、SSH BatchMode 可连通，远端 Python 与模型路径可访问。记录 112 的可用内存和 18088 服务状态。预检不调用 Omni 模型、不改服务状态。若条件不具备，停在此处并报告原始错误。
3. 运行：

   ```bash
   /Users/zyaire/MediaCrawler/.venv/bin/python scripts/analyze.py \
     .test-runs/fullchain-<时间>/inputs/v19-live.mp4 --keep-tmp \
     > .test-runs/fullchain-<时间>/stdout.json \
     2> .test-runs/fullchain-<时间>/stderr.log
   ```

   在 skill 根目录执行。保留退出码及开始/结束时间。命令只传视频；输入目录不得有同名 Omni sidecar。若 Omni 因内存或远端错误失败，保留日志、中转目录及阶段产物，停止，不靠缓存补跑来冒充成功。
4. 从 stderr 中记录共享中转目录和 `--keep-tmp` 的本地临时目录；将中转的 `clips/`、`0-omni.jsonl`、worker 日志（若有）与本地 `in/0-omni.jsonl`、`1-omni.json`、`2-merged.json`、`3-semantic.json`、`out/signals.json`、`out/4-list.json`、`out/7-list.json` 的路径和哈希写入报告。不要复制密钥或图片 base64。配置当前 `clean_omni_output=false`，因此远端目录会保留；本轮不清理它。
5. 独立核对：stderr 出现“SSH 运行”而非“复用”；4 秒切段为 `s00…s04`，中转 JSONL 与本地副本逐字节相同，5 行 `task_id` 连续、每行有 `entries` 和 `raw`；s1 记录修复、去重、合并、分级来源；Omni 进程结束后才有信号和 2B 日志。`stdout.json` 只能是一份可解析 JSON，`timeline` 从虚拟 `[0,0]` 开始，真实帧 `1…429` 逐帧恰好归属一处，场景/转场交替，真实转场 `after=end+1`，秒数与原视频 PTS 对应，s1 留存条目在最终场景或候选中可追溯。
6. 与既有 `.test-runs/e2e/v19-default/` 对照**结构和不变量**。Omni 新生成文本可能不同，不能要求描述、场景数或转场数逐字相等。人工抽查最终转场的前一帧、转场帧、after 帧。若发生合法内容差异，在报告中列出，不改结果凑齐旧数量。

**通过条件：**退出码 0；确实走 SSH Omni；JSONL 完整回收并通过段序/字段校验；s1/s2/s3 全部完成；stdout 为单条 JSON；最终帧覆盖、PTS、来源追溯和像素抽查通过。任何一项失败，判定“单视频全链路尚未通过”，定位首次失败阶段。

## 任务 2：60 fps + flow（定向补测）

用户提供的完整素材是 `/Users/zyaire/Daily/sandbox/framing-lab/inputs/footage/落雨无声_凡人女修花嫁合集，你最喜欢哪一位？ wallpaper：凡人女修花嫁  #可灵AI #可灵AI创作者_抖音.mp4`。已用 ffprobe 核实为 1920×1080、60 fps、4710 帧、78.507 秒。本项从原片**截取包含明确转场的连续 8 秒**到隔离目录，核对截取片的实际帧数和 PTS；以实际时长核对 Omni 应切为两个 4 秒段 `s00`、`s01`。对截取片现跑 Omni，不套用原片或 v08 的 JSONL。复制 skill 到测试副本，仅把副本 `signals/flow.json` 的 `enabled` 设为 `true`，原配置不改；运行副本 `analyze.py --keep-tmp`。确认 stderr 确实调用 Omni，flow 仅覆盖初步候选的 `[start−0.5s,end+0.5s]`，无整片窗口；`flow.csv` 被并入 `signals.json` 并触发第二遍 s2。以截取片的实际解码帧数和 PTS 检查窗口映射与最终覆盖。若选出的 8 秒没有候选转场，就换另一段连续 8 秒，不把“零次 flow 调用”算作本项通过。无需运行完整 78.5 秒原片。

## 任务 3：小尺寸 token 阈值（定向补测）

`.test-runs/inputs/vfr240.mp4` 是 960×540 的合成 VFR 视频，旁边有对应的 `vfr240.0-omni.jsonl`。在本轮目录复制并等比缩放画面到 320×180、补边到 320×240，保留缩放命令、帧数与逐帧 PTS 对照；若转码改变帧数或时间戳，停止，不能沿用原 sidecar。原 sidecar 只可用于验证相同画面缩放后的下游接口，不可声称验证真实 Omni 语义。先在 320×240 帧上各做一次明显符合/明显不符的 2B 请求，记录 `prompt_tokens` 分布与原始单字回答，再据实给**测试副本**设置 `token_floor`，不得直接把阈值设为 0 或跳过 token 检查。随后用匹配的 sidecar 跑一次下游；确认两种回答可通过、缺失或低于阈值的 token 仍会停止。若尺寸或端点使回答不能稳定满足契约，记录该尺寸暂不支持，不为了“通过”放松回答规则。

## 交回材料与边界

- `REPORT.md`：逐项结果、退出码、耗时、环境、未覆盖项和首次失败位置。
- `stdout.json`、`stderr.log`、本地/中转 JSONL 哈希、阶段产物路径、2B 调用摘要（帧号、回答、tokens，不含密钥）、PTS/逐帧覆盖检查、转场前后像素抽查。
- 任务 1 是单视频目标的门槛；任务 2、3 分别回答 60 fps flow 和小尺寸支持范围。现有 `.test-runs/e2e/` 是缓存结果，不得覆盖。
- `/Volumes/Task/Temp/Daily/.tmp/omni test 261203/out/` 有 v01–v21 的既有 JSONL 和切段视频，但我未在该目录发现原始完整视频；本方案因此选已核实的 `.test-runs/inputs/v19.mp4` 与 `v08.mp4`。若另选源视频，先核对完整视频与对应 JSONL 的来源和帧数。

**目前未纳入本次门槛：**超 4 秒且无法拆分的 `keep_over/no_cut` 分支。报告已有明确未覆盖标记；只有需要保证这一异常分支的具体输出形态时，再构造可重复输入单独验收，不为此重跑 Omni。
