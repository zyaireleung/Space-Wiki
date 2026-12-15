# Wiki 视频入库流水线 v2（评审修订版）

## 0. 本版对应评审的修订

| 评审阻断项 | 本版处理 |
|---|---|
| 1. 无真实入口、索引不写 | 只保留 `wiki run` 一个命令；索引文件进同一次事务提交；provider 在本期接线，不再推迟 |
| 2. 无事务边界 | 新增 `BundleTransaction`：staging 计算 → journal → 统一 commit → 失败回滚 / 崩溃可恢复 |
| 3. task 向量输入错误 | 先构建 `TaskDoc`，再用 `task_doc.body` 生成 task 向量；测试断言 embedding 收到的原文 |
| 4. schema 未执行约束 | 四来源键按“必须存在、可为空”校验；type/subtype 枚举非法即失败，不再回退默认 schema |
| 5. 计划跑不绿 | `pyproject` 加 `pythonpath=["src"]`；`Cue`/SRT 解析提前；Task 5 补 VectorStore 与 embedding 断言 |
| 6. 关键帧重复/越界 | 关键帧去重、严格小于时长、短视频帧数自然减少；时间码覆盖 29.97 与进位 |
| 7. E2E 不足 | 按 §9 场景矩阵补齐断言，覆盖冻结、顺序、向量、索引、恢复、重试 |

评审要求移出本期的身份识别（原 Task 3B/3C/3D）已删除，见 §11。

## 1. 目标

一条命令把视频 raw 变成可检索知识：

```bash
wiki run /path/to/demo.mp4
```

产物：`raw/` 原始文件、`meta/` 元信息、`task/` 汇总、`.vectors.json` 两层向量、`index/` 四个索引文件。

## 2. 本期范围

**做：**
- 视频 raw：`Video` + `Guide / Reference / Footage / other`
- ASR / 视觉 / 文本 / 向量四类 provider 的 HTTP 接线与失败重试；视觉当前用 Mage-VL 8bit 做画面描述 [R5]
- 字幕段落、关键帧描述、音频说明、task 正文；task 正文组织参考 VideoToNotes 的“转写 → 关键帧 → 笔记”流程 [R3]
- raw 向量、task 向量、index、事务与恢复

**不做（独立计划）：**
- entities 解析
- 派生 raw 物化（audio / srt / keyframe 落 `raw/` 并各配 meta）
- 图片、音频、文档分支；文档解析候选 MinerU [R1]
- 人物/角色联网识别（豆包、Hive、Lens）
- Omni 复核；候选模型 Qwen3-Omni [R2]

`wiki run` 只接受视频扩展名；其他类型直接报错，不静默降级。

## 3. 目录与产物

```
wiki/
  raw/<name>.mp4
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

本期关键帧只作为视觉模型的临时输入，不落 `raw/`；task 正文记录 `MM:SS:FF + 描述 + OCR`。关键帧/镜头切分思路参考 Frame-by-frame-AI-parser [R4]，实际算法仍按本项目规则实现。派生 raw 属于下一期。

## 4. 单一入口

CLI 只注册 `run`。不保留 `ingest/probe/meta/extract/task/index` 空壳命令。

```python
# src/wiki_pipeline/cli.py
from pathlib import Path

import typer

from wiki_pipeline.config import load_settings
from wiki_pipeline.pipeline import run_video
from wiki_pipeline.providers.factory import build_providers

app = typer.Typer(no_args_is_help=True)


@app.callback()
def _root() -> None:
    """Force Typer to keep `run` as a subcommand."""


@app.command()
def run(
    path: Path,
    subtype: str = "",
    root: Path = Path("wiki"),
    config: Path = Path("providers.yaml"),
) -> None:
    """Ingest one video and write meta, task, vectors, indexes."""
    if not config.exists():
        raise typer.BadParameter(f"provider config not found: {config}")
    settings = load_settings(config, wiki_root=root)
    result = run_video(path, settings, build_providers(settings), subtype or None)
    typer.echo(f"task={result.task_id} meta={result.meta_path} task_file={result.task_path}")


def main() -> None:
    app()
```

契约：

- `wiki_root` 唯一来源是 CLI `--root`。`providers.yaml` 只放 providers，不写根目录。
- `load_settings(path, wiki_root)` 返回的 `Settings` 以入参根目录为准。
- `providers.yaml` 缺失，或四类 provider 缺任一，`build_providers` 抛错退出，不造空 provider。
- `pyproject.toml` 必须有 `[project.scripts] wiki = "wiki_pipeline.cli:main"`。
- Typer 必须有 callback，否则唯一命令被提升为根命令，`wiki run` 不成立。

测试入口（`tests/test_cli.py`）：`CliRunner.invoke(app, ["run", ...])` 必须命中 `run` 且 `exit_code == 0`；monkeypatch `build_providers` 与 `run_video`，断言只调用一次、参数正确；`--help` 中不存在其他阶段命令；配置文件缺失时报错。

验收用真实 console script：`wiki run tests/fixtures/demo.mp4`，不只用 monkeypatch。

## 5. 数据契约

### 5.1 frontmatter 固定九键

`title / type / subtype / tags / source / related / meta / created / updated`

- `source`、`related`：0 个 `key:`，1 个 `key: "[[...]]"`，多个 block list
- `subtype` 空写 `subtype:`
- `meta` 是字符串数组，每项 `"key: value"`
- 标题、标签含 `:`、`#`、引号时，渲染后必须能被 `yaml.safe_load` 原样读回（测试覆盖）

### 5.2 枚举

```python
TYPES = {"Video"}
SUBTYPES = {"Video": {"", "Guide", "Reference", "Footage", "other"}}
```

本期只支持 Video。其他类型后续计划再加，不预置枚举。

非法 type 或 subtype → `ValueError`，不落盘。

### 5.3 meta schema

```python
SOURCE_KEYS = ("url", "site", "creater", "creater_id")


@dataclass(frozen=True)
class MetaSpec:
    required: tuple[str, ...] = ()   # 必须存在且非空
    present: tuple[str, ...] = ()    # 必须存在，值可为空
    optional: tuple[str, ...] = ()


VIDEO = MetaSpec(
    required=("duration_sec", "width", "height", "vector_id"),
    present=SOURCE_KEYS,
    optional=("fps", "start", "end"),
)
```

```python
def validate_meta(doc: MetaDoc) -> list[str]:
    if doc.type not in TYPES:
        raise ValueError(f"unknown type: {doc.type}")
    if (doc.subtype or "") not in SUBTYPES[doc.type]:
        raise ValueError(f"unknown subtype: {doc.type}/{doc.subtype}")
    fields = parse_meta_items(doc.meta)
    spec = VIDEO
    problems = []
    if "task_id" in fields:
        problems.append("meta must not contain task_id")
    problems += [f"missing meta key: {k}" for k in spec.required if not fields.get(k)]
    problems += [f"missing meta key: {k}" for k in spec.present if k not in fields]
    problems += [f"unknown meta key: {k}" for k in fields if k not in spec.required + spec.present + spec.optional]
    return problems
```

四来源键的测试必须是两条：缺键失败；`url: ` 这类空值通过。

## 6. 事务与恢复

### 6.1 原则

1. 所有计算在 `_state/staging/<run_id>/` 完成，提交前不碰 `raw/`、`meta/`、`task/`、`index/`。
2. 提交前写 journal，列出将创建的文件、需要备份的文件。
3. 提交失败 → 删除本次创建的文件、恢复备份；重试不会产生 `_2`。
4. 进程崩溃 → 下次 `run` 启动时先 `recover_pending(root)`，按 journal 回滚。
5. 只有真正二次入库（本次成功提交过）才触发 `_2` 命名。
6. `task_id` 预览只读。计数器文件只在 `commit_bundle` 内写入。

### 6.2 接口

```python
# src/wiki_pipeline/txn.py
@dataclass
class Bundle:
    run_id: str
    staging: Path
    raw_src: Path                            # staging 中的 raw
    raw_dst: Path
    text_writes: list[tuple[Path, str]]      # meta / task / index
    vectors: dict[str, dict]
    manifest_entry: dict | None
    counter_value: int | None


def commit_bundle(root: Path, bundle: Bundle) -> None: ...
def recover_pending(root: Path) -> list[str]: ...
```

`text_writes` 包含 `meta`、`task` 和四个 `index/*` 文件。索引在 staging 生成，内容取「现有目录条目 + 本次两条新条目」，不读未提交文件。

提交顺序固定：`raw` → `meta` → `task` → `index/*` → `.vectors.json` → `manifest.jsonl` → `counters.json`。

回滚顺序相反。`.vectors.json`、`counters.json` 先读原字节备份；`manifest.jsonl` 记录原字节长度；四个 `index/*` 同样备份旧字节，回滚时恢复。失败后重跑仍是首次入库，不产生 `_2`。

### 6.3 测试

- 第 3 次写入抛异常 → `raw/meta/task` 均不存在，`.vectors.json` 与 counter 字节不变，journal 已删除
- 在索引写入处抛异常 → 四个 `index/*` 恢复为运行前字节
- 手写一个 `status=committing` 的 journal → `recover_pending` 删除半成品并返回清单
- 同一文件连续跑两次：第一次失败后重跑得到 `demo.mp4`，不是 `demo_2.mp4`；两次都成功时第二次才是 `demo_2.mp4`

## 7. 流水线顺序

```
1  recover_pending
2  staging 复制 raw
3  probe
4  subtype（override 或标题推断）→ 写 meta 文本（此时已含 subtype）
5  extract（SRT 优先 → ASR；关键帧 → 视觉）
6  raw 向量
7  build task 正文
8  task 向量 ← task_doc.body
9  生成四个索引文本，放入 staging
10 commit_bundle
```

整体顺序与 VideoToNotes 的“转写 → 关键帧 → 笔记”思路一致 [R3]，但不复用其代码；视觉描述由 Mage-VL 提供 [R5]，关键帧选择参考 Frame-by-frame-AI-parser 的逐帧思路 [R4]。

测试用事件列表断言 4 在 5 前、7 在 8 前、索引生成在 8 后、commit 最后。

## 8. 任务分解

每个任务都是“红灯测试 → 最小实现 → 绿灯”。命令统一为

```bash
python -m pytest tests/<file>.py -v
```

`pyproject.toml` 必须包含：

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
```

### T1 骨架与单入口

**文件**：`pyproject.toml`、`src/wiki_pipeline/{__init__,cli,config}.py`、`tests/test_cli.py`

**红灯**：`wiki run` 不存在，或 `--help` 出现 `probe/meta/task/index`。

**绿灯**：`--help` 只有 `run`；`run` 调用注入的 `run_video` 一次。

`config.py` 只保留：

```python
class ProviderConfig(BaseModel):
    base_url: str
    model: str
    endpoint: str
    api_key: str = "local"
    timeout_sec: int = 120
    max_retries: int = 2
    backoff_sec: float = 3.0


class Settings(BaseModel):
    wiki_root: Path
    providers: dict[str, ProviderConfig] = {}


def load_settings(path: Path, wiki_root: Path) -> Settings:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Settings(wiki_root=wiki_root, providers=data.get("providers") or {})
```

### T2 命名、ID、清单

**文件**：`naming.py`、`ids.py`、`manifest.py`、`tests/test_naming.py`、`tests/test_manifest.py`

签名：

```python
def ensure_unique_raw(raw_dir: Path, filename: str) -> str: ...
def meta_name(raw_filename: str) -> str: ...
def task_name(bundle_name: str) -> str: ...
def vector_id_raw(raw_filename: str) -> str: ...
def vector_id_task(task_id: str) -> str: ...

class Manifest:
    def append(self, entry: dict) -> None: ...
    def find_task(self, bundle_key: str) -> str | None: ...

class CounterStore:
    def peek_task_id(self) -> str: ...
```

`peek_task_id()` 只读，返回 `current + 1`，不写盘。`counters.json` 只由 `commit_bundle` 写入。

**补测**：

- 连续预览两次返回值相同
- 提交失败后计数器字节不变
- 提交成功后重建 `CounterStore`，继续 `task-000003`，不归零

### T3 frontmatter 渲染与读取

**文件**：`frontmatter.py`、`tests/test_frontmatter.py`

**补测**：`title="a: b #c"`、`tags=["x:y", "[z]"]` 渲染后 `yaml.safe_load` 值不变；`read_meta` 与 `render_meta` 往返一致。

### T4 schema 与校验

**文件**：`meta_schema.py`、`tests/test_meta_schema.py`

覆盖 §5.2、§5.3 全部规则，包括：

- `Video/Guide` 缺 `width` 失败
- 四来源键缺失失败；存在但为空通过
- `type="video"`、`subtype="Tutorial"` 抛错
- `meta` 含 `task_id` 失败

### T5 探测与 subtype

**文件**：`probe.py`、`subtype.py`、`tests/test_probe.py`、`tests/test_subtype.py`

`probe_from_ffprobe` 解析分辨率、帧率、音轨、字幕 sidecar；`infer_video_subtype` 先看标题意图，判不了返回 `other`。

### T6 SRT、段落、时间码（纯函数，提前到 T6）

**文件**：`extract/__init__.py`、`extract/sections.py`、`tests/test_sections.py`

`Cue` 定义在此，解决原计划 Task 5 提前引用的问题。

```python
def block_timestamp(seconds: float, fps: float) -> str:
    total = int(seconds)
    frames = int(round((seconds - total) * fps))
    if frames >= int(round(fps)):
        total += 1
        frames = 0
    minutes, secs = divmod(total, 60)
    return f"{minutes:02d}:{secs:02d}:{frames:02d}"
```

测试：`5.1@30 → 00:05:03`、`65.0@30 → 01:05:00`、`59.999@30 → 01:00:00`、`0.999@29.97` 的 `FF < 30`。

### T7 视频抽取与关键帧

**文件**：`extract/video.py`、`tests/test_video_extract.py`

```python
def keyframe_times(subtype, probe, sections, limit=6) -> list[float]:
    duration = probe.duration_sec
    if duration <= 0:
        return []
    if subtype == "Guide" and sections:
        times = {round(min(s.start, duration - 1e-3), 3) for s in sections}
        return sorted(times)[:limit]
    interval = max(2.0, duration / limit)
    count = min(limit, math.ceil(duration / interval))
    return [round(index * interval, 3) for index in range(count) if index * interval < duration]
```

测试：

- `6s Footage` → `[0, 2, 4]`，无重复、全部 `< 6`
- `30s Footage` → 6 个
- `Guide` 多段 → 去重且顺序稳定
- `duration=0` → `[]`

抽取规则：

- `Guide`：有 sidecar SRT 时只读 SRT，不调 ASR；无 SRT 且有音轨时调 ASR 一次
- `Footage`：不调 ASR
- `Reference`：可调 ASR，但不生成“梗概”

### T8 事务

**文件**：`txn.py`、`tests/test_txn.py`

按 §6 实现并测试回滚、恢复、重试命名。

### T9 Providers 与 factory

**文件**：`providers/{__init__,protocols,http,factory}.py`、`tests/test_providers.py`

`providers.yaml`：

```yaml
providers:
  asr:       { base_url: "http://127.0.0.1:8001/v1", model: "qwen3-asr", endpoint: "/audio/transcriptions" }
  vision:    { base_url: "http://127.0.0.1:8002/v1", model: "qwen3.5-2b", endpoint: "/chat/completions" }
  embedding: { base_url: "http://127.0.0.1:8003/v1", model: "wemm", endpoint: "/embeddings" }
  llm:       { base_url: "http://127.0.0.1:8002/v1", model: "qwen3.5-2b", endpoint: "/chat/completions" }
```

四个类都走 OpenAI 兼容形状；用 `httpx.MockTransport` 测试，不访问网络：

- ASR：multipart 上传，返回 `segments[]` → `Cue[]`
- Vision：`image_url` 传 `data:image/png;base64,...`，返回文本
- Embedding：`{"data":[{"embedding":[...]}]}`
- LLM：`choices[0].message.content`

重试：`max_retries + 1` 次，间隔 `backoff_sec * 2**attempt`。只重试，不跨 provider 回退。

### T10 索引

**文件**：`index.py`、`tests/test_index.py`

接口：

```python
def render_indexes(root: Path, extra_meta: MetaDoc | None, extra_task: TaskDoc | None) -> list[tuple[Path, str]]: ...
```

读现有 `meta/`、`task/` 目录，再合并本次两条，产出四个文件文本，不写盘。`subtype` 为 `None` 时输出空串；顺序按文件名稳定排序。写入由 `commit_bundle` 负责。

### T11 编排与向量

**文件**：`pipeline.py`、`tests/test_pipeline_e2e.py`

**接口**：

```python
@dataclass
class RunResult:
    meta_path: Path
    task_path: Path
    task_id: str
    task_vector_id: str


def run_video(source, settings, providers, subtype_override=None, probe_fn=probe_video) -> RunResult: ...
```

```python
def run_video(source, settings, providers, subtype_override=None, probe_fn=probe_video):
    recover_pending(settings.wiki_root)
    run_id = uuid4().hex
    staging = settings.wiki_root / "_state" / "staging" / run_id

    raw_path = staging / source.name
    shutil.copy2(source, raw_path)
    probe = probe_fn(raw_path)
    subtype = subtype_override or infer_video_subtype(raw_path.stem, probe)
    now = datetime.now()
    unique_name = ensure_unique_raw(settings.wiki_root / "raw", source.name)

    vector_id = vector_id_raw(unique_name)
    meta_doc = build_meta(unique_name, probe, subtype, vector_id, now)  # subtype 已确定
    extract = extract_video(probe, subtype, providers, staging / "frames")
    raw_vector = providers.embedding.embed_video(raw_path)

    bundle_key = unique_name
    manifest = Manifest(settings.wiki_root / "_state" / "manifest.jsonl")
    task_id = manifest.find_task(bundle_key)
    if task_id is None:
        task_id = CounterStore(settings.wiki_root / "_state" / "counters.json").peek_task_id()
    task_vector_id = vector_id_task(task_id)

    task_doc = build_video_task(Path(unique_name).stem, [unique_name], subtype, extract, meta_doc.meta, task_id, task_vector_id, now)
    task_vector = providers.embedding.embed_text(task_doc.body)

    meta_path = settings.wiki_root / "meta" / f"{meta_doc.title}.md"
    task_path = settings.wiki_root / "task" / f"{task_doc.title}.md"
    index_writes = render_indexes(settings.wiki_root, extra_meta=meta_doc, extra_task=task_doc)
    commit_bundle(
        settings.wiki_root,
        Bundle(
            run_id=run_id,
            staging=staging,
            raw_src=raw_path,
            raw_dst=settings.wiki_root / "raw" / unique_name,
            text_writes=[(meta_path, render_meta(meta_doc)), (task_path, render_task(task_doc)), *index_writes],
            vectors={
                vector_id: {"layer": "raw", "owner": meta_doc.title, "model": "wemm", "vector": raw_vector, "start": None, "end": None},
                task_vector_id: {"layer": "task", "owner": task_doc.title, "model": "wemm", "vector": task_vector, "start": None, "end": None},
            },
            manifest_entry={...},
            counter_value=int(task_id.removeprefix("task-")),
        ),
    )
    return RunResult(
        meta_path=meta_path,
        task_path=task_path,
        task_id=task_id,
        task_vector_id=task_vector_id,
    )
```

硬性顺序：`task_doc` 先于 `embed_text`；`embed_text` 的入参就是 `task_doc.body`；索引文本在 commit 前生成。

提交成功后必须返回 `RunResult`。CLI 断言命令退出码为 0。

`build_video_task` 也在本任务实现，不另建模块。最小实现：

```python
def build_video_task(bundle_name, raws, subtype, extract, raw_meta, task_id, vector_id, now):
    title = f"{bundle_name}_task"
    meta = [item for item in raw_meta if not item.startswith(("vector_id:", "task_id:"))]
    meta += [f"vector_id: {vector_id}", f"task_id: {task_id}"]
    return TaskDoc(
        title=title,
        type="Video",
        subtype=subtype,
        tags=[],
        source=[f"[[{raw}]]" for raw in raws],
        related=[],
        meta=meta,
        created=now,
        updated=now,
        body=f"# {title}\n\n{render_body(subtype, extract)}",
    )
```

`render_body` 四个分支：

| subtype | 段落顺序 |
|---|---|
| Guide | `## 梗概` · `## 字幕段落汇总` · `## 音频说明` · `## 关键帧说明` |
| Reference | `## 内容说明` · 有字幕才加 `## 字幕段落汇总` · `## 音频说明` · `## 关键帧说明` |
| Footage | `## 素材说明` · `## 镜头说明` · `## 音频说明` · `## 关键帧说明` |
| other | `## 梗概` · `## 原文` · `## 关键帧说明` |

向量记录结构固定：

```json
{"layer": "raw|task", "owner": "文件名不含 .md", "model": "wemm", "vector": [0.1], "start": null, "end": null}
```

正文内容固定样本（`tests/fixtures/extract_guide.py`）：

- 2 个段落：`开场 0-5s` 文本 `开场正文`；`实操 5-12s` 文本 `第二步`
- 1 个音频段：`0-12 Speech 原声`
- 2 个关键帧：`00:00:00` 描述 `桌面特写`、OCR 空；`00:05:03` 描述 `参数面板`、OCR `曝光 +0.3`

断言：

- 正文含 `00:05:03`
- 正文含 `参数面板`
- 正文含 `曝光 +0.3`
- 正文含 `原声`
- 顺序为 段落 1、段落 2、音频、关键帧 2
- 空 OCR 的关键帧不输出 `- OCR:` 行

## 9. 测试矩阵（验收依据）

| 场景 | 红灯断言 | 绿灯断言 |
|---|---|---|
| CLI 完整运行 | `run` 抛 `NotImplementedError` | 一条命令产出 raw、meta、task、两层向量、四个索引 |
| 阶段顺序 | 事件表缺步骤或顺序错 | subtype/meta 在 extract 前，task 正文在 task 向量前，索引文本在 commit 前 |
| 中途失败 | vision/embedding 失败后留下文件 | `max_retries + 1` 次全部失败后无残留、无 `_2`，journal 清理 |
| 首次失败后重试成功 | 第 2 次成功仍回滚或改名 | 第 2 次成功即提交，文件名无 `_2` |
| 索引写失败 | 索引残留半成品 | 四个 `index/*` 恢复运行前字节 |
| 崩溃恢复 | 无 journal 处理 | `recover_pending` 回滚半成品 |
| 重名与重试 | 失败重试生成 `demo_2.mp4` | 首次失败重跑仍是 `demo.mp4` |
| schema 来源键 | 缺键通过 | 缺键失败、空值通过 |
| type/subtype | 非法值回退默认 schema | 非法值抛错 |
| Guide + sidecar | 仍调用 ASR | 只读 SRT，ASR 调用次数 0 |
| Guide 无 SRT | 未调 ASR | ASR 调用 1 次，段落非空 |
| Footage | 调用 ASR 或重复关键帧 | ASR 0 次，关键帧唯一且 `< duration` |
| Reference | 生成 `## 梗概` | 有 `## 内容说明`，有字幕才出字幕段，task 向量收正文 |
| other | 无字幕时崩溃 | 无字幕无音轨仍出 task，正文含 `## 梗概` 与 `## 原文` |
| subtype override | 非法值静默回退 | `Guide` 生效；`Tutorial` 报错 |
| 非视频输入 | 静默处理或落盘 | 直接报错，`raw/` 无新文件 |
| 短视频 / 29.97 | 结束帧重复或 FF 非法 | 时间唯一，`0 ≤ FF < fps` |
| task 向量 | 收到 transcript/summary | 收到 `task_doc.body` 原文 |
| raw 冻结 | raw 被覆盖或改写 | 提交前后内容哈希一致 |
| 向量账本 | 缺 raw 或 task 记录 | 两条记录 layer/owner/model 正确 |
| task 结构 | 缺 source/body 或空段落 | frontmatter 九键；body 含时间码、描述、OCR、音频描述，四段顺序正确 |
| 清单持久化 | 重建 counter 归零 | 从上一 `task_id` 继续 |
| 计数器事务 | 失败后 ID 已前进 | 预览不写盘，失败后字节不变，提交后才前进 |
| provider 重试 | 首次失败即放弃 | 重试次数、退避、默认不回退 |
| frontmatter 特殊字符 | 渲染后 YAML 解析失败 | 往返值不变 |
| 索引 | run 后缺失或陈旧 | 四个文件都含本次条目 |

## 10. 验收

```bash
python -m pytest -q
wiki run tests/fixtures/demo.mp4
```

验收只看四件事：

1. 上述命令在临时 `--root` 下一次通过。
2. `wiki/index/*` 四个文件包含本次 meta 与 task。
3. 让 vision 在本次运行的 `max_retries + 1` 次尝试中全部失败：`raw/`、`meta/`、`task/` 为空，`.vectors.json` 与 `index/*` 字节不变。
4. 另测一次：第 1 次尝试失败、第 2 次成功，运行正常提交，文件名无 `_2`。

## 11. 后续独立计划

- entities 解析与分类
- 派生 raw 物化（audio / srt / keyframe + 各自 meta）
- 图片、音频、文档分支；文档解析用 MinerU [R1]
- 人物/角色联网识别（豆包 CDP、Hive、Lens）
- Omni 复核；候选模型 Qwen3-Omni [R2]
- 混合检索与重排

模型调用编排、三条模式的逐步顺序与调用预算，见
[`2026-11-19-video-model-orchestration.md`](2026-11-19-video-model-orchestration.md)。

## 12. 参考项目与依赖

本节只记录与本计划及后续分支有关的项目，不代表都已采用。详细调研见
[`../../research/2026-11-18-video-document-reference-projects.md`](../../research/2026-11-18-video-document-reference-projects.md)。

正文中的 `[R1]`–`[R5]` 对应下表：

| 编号 | 项目 | 链接 | 角色 | 当前结论 |
|---|---|---|---|---|
| [R1] | MinerU | https://github.com/opendatalab/MinerU | 文档解析依赖 | 后续文档分支安装；本机已验证 `4.2.3`，`standard` 模型约 `2.0G`，本地串行 |
| [R2] | Qwen3-Omni | https://github.com/QwenLM/Qwen3-Omni | 音画联合理解候选 | 本期不接入；4bit 模型约 `21.8GB`，后续按需复核 |
| [R3] | VideoToNotes | https://github.com/mire403/VideoToNotes | 视频转笔记流程参考 | 不作依赖；链接可访问性待核实 |
| [R4] | Frame-by-frame-AI-parser | https://github.com/JucieOvo/Frame-by-frame-AI-parser_by_JucieOvo | 逐帧/镜头解析参考 | 不复制代码；只参考镜头切分与逐帧描述 |
| [R5] | Microsoft Mage / mage_vl | https://github.com/microsoft/Mage/tree/main/mage_vl | 视觉模型来源 | 当前使用 Mage-VL 8bit，负责画面描述，不承担可靠 OCR |

引用原则：

- 只参考思路时不写“引用代码”，在文档中标明“设计参考”。
- 实际复制代码或算法时，必须保留原项目 license 与 attribution。
- MinerU、Mage-VL 等已采用项记录版本、模型目录和调用方式，避免后续无法复现。
