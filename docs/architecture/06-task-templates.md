# Task 模板 v1

日期：2026-12-09

状态：v1 冻结（P0 摘要）。

字段与命名以 `01-contracts.md` 为准。本文只定义 own task 的正文结构和证据规则。

---

## 1. 通用约束

1. 只有主 raw 有 own task；子 raw 没有 task。
2. task 在主 raw meta + 全部子 raw meta 完成后一次性生成。
3. task 生成后不可变；不因模板、模型或 prompt 升级回填旧 raw。
4. 一个子 raw 只挂一次；挂不上的进文末附录。
5. 图像证据：`![[file]] \`HH:MM:SS:FF\``。
6. 音频证据：`[[file]] \`start–end\``。
7. 没有证据的章节不伪造双链。

---

## 2. Video / Guide

```markdown
![[demo_image_0001.jpg]]

## 01 开场与功能介绍 [00:00–00:36] 36s

这一段讲了什么。

![[demo_image_0002.png]] `00:00:12:08`
[[demo_audio_0001.mp3]] `00:00–00:36`
```

1. 章节来自 Guide 主 meta 的内容分段。
2. 字幕全文必须存在。
3. 不逐句配图；只挂证据 Screenshot。

---

## 3. Video / Reference、Footage

```markdown
![[demo_image_0001.jpg]]

## <Omni 场景描述> [00:00:00:00–00:00:01:18] 1.600s

该场景的叙述，直接来自 meta。

![[demo_image_0002.png]] `00:00:00:12`
[[demo_audio_0001.mp3]] `00:00:00–00:00:01`
```

1. 不使用 `## NN 标题`。
2. 标题就是 scene 描述 + 时间范围 + 时长。
3. 正文直接来自 meta。
4. 证据直接挂，不加“证据：”标签。

---

## 4. Video / other

v1 不生成正文 task；只保留 ingest 产物。

---

## 5. Audio

### 5.1 Speech

```markdown
## 01 标题 [MM:SS–MM:SS] 时长

这一段口播内容。

[[demo_subtitle.srt]]
```

### 5.2 Song

```markdown
## 歌词

歌词正文……

[[demo_subtitle.srt]]
```

不写时间戳。

### 5.3 Music / SFX

```markdown
## 音频描述

声音内容、风格、情绪和可用场景。
```

平铺，不做章节。

---

## 6. Image

### 6.1 普通图

```markdown
## 图像描述

画面描述……

## OCR

识别文字……
```

没有文字时省略 OCR。

### 6.2 Characters

```markdown
## 图像描述

画面描述……

## 人物识别

- 角色 / 人物：
- 外观特征：
- 服装 / 配饰：
- 其他可确认信息：

## OCR

识别文字……
```

### 6.3 Cover

Cover 子 raw 没有独立 task，只产 meta：

```markdown
## 封面文字与布局

文字与版面结果……
```

---

## 7. Document

```markdown
## 原文

（完整原文）
```

不摘要、不分章、不改写。

---

## 8. Subtitle

```markdown
## 字幕全文

（完整字幕）
```

不按内容分段、不摘要。

---

## 9. 验收

- 五类主 raw 各 1 条 task。
- Video 三 subtype 各自符合对应模板。
- 子 raw 无 own task，Cover 无 task。
- 所有双链可解析，时间码格式一致。
- 旧 task 不被新模板重写。
