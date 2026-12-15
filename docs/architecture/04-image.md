# 图像分支 v1

日期：2026-12-09

状态：v1 冻结（P0 摘要）。

字段、命名、向量和事务以 `01-contracts.md` 为准。本文定义图片主 raw 与视频派生图片子 raw 的处理差异。

---

## 1. subtype

### 1.1 主图片

| subtype | 处理 |
|---|---|
| 空 | caption + 有文字才 OCR；不做人物识别 |
| `Characters` | caption + 有文字才 OCR + 人物识别支线 |

主图片不写 `source`，`timestamp` 为空。

### 1.2 子图片

| subtype | 来源 | 处理 |
|---|---|---|
| `Cover` | 视频 ingest 封面 | 独立封面文字 / 布局识别；无 task |
| `Screenshot` | Guide 证据点 | Guide 确认通过后 caption + 按需 OCR |
| `KeyFrame` | Reference / Footage scene | 场景确认后 caption + 按需 OCR |

子图片都写 `source`；`Screenshot` / `KeyFrame` 有时间码，`Cover` 没有帧信息，时间码为空。

---

## 2. 主图片

### 2.1 通用链

```
probe
→ caption
→ 有文字才 OCR
→ 主 meta
→ own task
→ 向量
```

### 2.2 subtype 空

task：

```markdown
## 图像描述

画面描述……

## OCR

识别出的文字……
```

没有文字时省略 `## OCR`，不写占位。

### 2.3 subtype Characters

task：

```markdown
## 图像描述

画面描述……

## 人物识别

- 角色 / 人物：
- 外观特征：
- 服装 / 配饰：
- 其他可确认信息：

## OCR

识别出的文字……
```

人物识别只写画面能确认的信息，不猜身份、不编造姓名。

---

## 3. 子图片

### 3.1 Cover

- 没有帧信息，不是普通截图。
- 使用独立封面 prompt，主动查找文字与布局。
- 默认 2B；文字密集或版式复杂时是否改 35B，待样本评测。
- 只产 meta，不生成独立 task。

meta 正文固定：

```markdown
## 封面文字与布局

文字识别与版面/层级结果……
```

不写普通 `## 图像描述`，不做人物识别。

### 3.2 Screenshot

- 只由 Guide 产生。
- 一个信息点固定 1 张。
- 先由 2B 回答“是否包含该信息点所述的操作 / 界面 / 文字”，通过后再 caption + 按需 OCR。
- 不做人物识别。

### 3.3 KeyFrame

- 只由 Reference / Footage 产生。
- 场景窗口、图像参数、2B 确认规则见 `02-video.md` §6.3。
- caption + 按需 OCR；不做人物识别。
- 全部候选未通过内容确认时记 `no_content`，0 张，不保留未确认帧。

---

## 4. 验收

- 普通图、文字图、Characters 图各 1。
- Cover / Screenshot / KeyFrame 各 1。
- Cover 没有时间码、没有独立 task。
- OCR 为空时不写 `## OCR` 占位。
- 图片与 task 向量均为 1024 维。
