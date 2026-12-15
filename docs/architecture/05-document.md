# 文档分支 v1

日期：2026-12-09

状态：v1 冻结（P0 摘要）。

字段、命名、向量和事务以 `01-contracts.md` 为准。本文定义 Document 主 raw 的解析器边界。

---

## 1. 支持格式

| 格式 | 解析 |
|---|---|
| PDF | MinerU 4.x |
| DOC / DOCX | MinerU 4.x，DocVortex 原生 Office 解析 |
| PPT / PPTX | MinerU 4.x，DocVortex 原生 Office 解析 |
| XLS / XLSX | MinerU 4.x，DocVortex 原生 Office 解析 |
| RTF | MinerU 4.x |
| ODT / ODS / ODP | MinerU 4.x |
| CSV / TSV | MinerU 4.x |
| MD | 直接读取 |

HTML / MHTML / EPUB / OFD 不在 v1 验收范围；MinerU 能解析也不进入 P3 验收。

---

## 2. MinerU 约定

1. 使用本机 MinerU 4.x，Office 解析由 DocVortex 原生完成。
2. Office / CSV / TSV 使用 Flash 原生解析档；PDF 再按需要选择档位。
3. v1 不安装、不调用、不验收 LibreOffice。
4. 解析失败时 PDF 回退纯文本，记录实际 parser；其他格式标失败，不伪造原文。
5. 默认本地解析，不自动切远端。

MinerU 2.x 曾依赖 LibreOffice；本项目以 4.x 原生路径为准，不按 2.x 的依赖清单配置。

---

## 3. 产物

- 主 meta：`parser`、`chars`、`vector_id` 和来源四键。
- 主 meta 正文 = 解析后的原文。
- own task 正文 = 原文，不摘要、不分章、不改写。
- raw 向量 + task 向量，显式 1024 维。

task：

```markdown
## 原文

（解析出的完整文本）
```

---

## 4. 验收

- PDF / DOCX / PPTX / XLSX / CSV / MD 各 1。
- `chars` 与实际正文一致。
- 不改写、不摘要、不截断。
- 解析器名称写入 `parser`。
- v1 不依赖 LibreOffice。
