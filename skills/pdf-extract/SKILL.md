---
name: pdf-extract
description: 解析本地 PDF 文档（支持双栏排版、页眉页脚去重、连字符修复、位图与矢量图表提取及页面渲染核对），输出标准分段包 JSON 与图表 PNG。用于读取、提取或预处理 PDF 内容；翻译与写入笔记由 translate-en-to-zh 与 ygdria-note-import 等下游技能独立完成。
---

# PDF 文本、图表与页面解析

本技能将本地 PDF（含学术论文、技术报告与标准文档）解析为结构化分段包 JSON（`bundle_version: 1`）与图表 PNG，不绑定翻译或笔记写入，供调用方或下游技能（如 `translate-en-to-zh`、`ygdria-note-import`）组合使用。

## 前置条件

- Python 3.10+；在技能目录执行 `pip install -r requirements.txt`（`pymupdf`、`Pillow`）。

## 命令

在技能目录内执行 `scripts/cli.py`（调用时使用其绝对路径）。

### 1. 抽取文本与分段

```powershell
python scripts/cli.py extract "<PDF路径>" --output "$env:TEMP\pdf-sections.json" --figures-dir "$env:TEMP\pdf-figs" --pages-dir "$env:TEMP\pdf-pages" --backend auto
```

- `--backend` 支持 `auto` / `pymupdf` / `marker` / `mineru`：`auto` 在本机已安装 `marker_single` 或 `mineru` / `magic-pdf` 时优先调用专用版面与公式识别后端直接输出 LaTeX 与 Markdown 表格，否则回退至内置 `pymupdf`。
- 自动识别首页多行标题与「标题—摘要之间」的作者/单位块（忽略编译机用户名等无效 PDF 元数据），并将作者信息写入 `author`。
- 自动识别双栏/通栏版式、剔除跨页重复页眉页脚与页码、修复行尾连字符与连字（`ﬁ`/`ﬂ`/`ﬃ`）。
- 传入 `--figures-dir` 时提取位图/矢量图表（含等宽字体代码块与邻近矢量框联合聚类）并将 `![图题](figure-N.svg)` / `![图题](figure-N.png)` 锚定到对应分段正文内；传入 `--pages-dir` 时自动渲染含数学公式或表格的页面（`formula_pages` / `table_pages`），供下游翻译阶段对照页面图像还原 LaTeX 公式与 Markdown 表格。
- 输出 JSON 摘要包含 `language`（`en` / `zh`）、`has_text_layer`、`pages`、`sections`、`formula_pages`、`table_pages`、`extracted_figures` 与 `rendered_special_pages`。
- 若 `has_text_layer` 为 `false`（纯扫描件），先用 `render` 渲染页面后通过视觉识图处理。

### 2. 图表提取与联系表核对

```powershell
python scripts/cli.py figures "<PDF路径>" --out "$env:TEMP\pdf-figs" --manifest "$env:TEMP\pdf-manifest.json" --sheet "$env:TEMP\pdf-sheet.pdf"
```

- 独立位图优先提取原生像素并合成透明遮罩，避免页面渲染拉伸失真。
- 矢量图基于绘图簇与题注位置裁剪，并过滤交叉引用链接框。

### 3. 页面渲染（核对复杂公式与表格）

```powershell
python scripts/cli.py render "<PDF路径>" --out "$env:TEMP\pdf-pages" --pages 1,3-5 --dpi 150
```

详细提取与裁图规则见 [references/pdf-extraction-rules.md](references/pdf-extraction-rules.md)。
