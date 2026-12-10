---
name: ygdria-note-import
description: 将 web-article-extract 或 pdf-extract 生成的分段包（及可选的 translate-en-to-zh 译文与图表目录）执行写库前校验、上传图片/图表附件并通过 Ygdria MCP 归档到笔记（默认写入日历树的今日笔记）。增量新建笔记校验通过后直接写入，编辑已有笔记需先经用户确认。
---

# Ygdria 笔记校验与归档

本技能作为下游写入器，消费 `web-article-extract` 或 `pdf-extract` 产出的分段包 JSON（`bundle_version: 1`），可选结合 `translate-en-to-zh` 的译文 JSON 与本地图表目录，完成结构校验、附件上传与 Ygdria 写入。

## 前置条件

- Python 3.10+；在技能目录执行 `pip install -r requirements.txt`。
- Node.js 18+，以及正在运行的 Ygdria 桌面应用（开启「AI 与外部访问 → 允许本机工具访问」）。
- 默认目标目录为日历树的今日笔记（`日历/YYYY/MM - 月份/DD - 周X`）；可通过 `--folder` 或 `MUNINN_YGDRIA_FOLDER` 覆盖。

## 执行

在技能目录内执行 `scripts/cli.py`（调用时使用其绝对路径）。

### 1. 出稿校验（`--dry-run`）

含加粗内容的稿件按[加粗复核规则](references/note-format.md#加粗复核)核对草稿和写入结果。含提示框的稿件按[提示框复核](references/note-format.md#提示框复核)检查块结构。含链接的稿件在写库前按[链接复核规则](references/note-format.md#链接复核)检查显示文字、目标地址及已获授权的更正。

```powershell
# 英文（带译文 JSON）
python scripts/cli.py --bundle "$env:TEMP\sections.json" --translations "$env:TEMP\translations.json" --dry-run --output "$env:TEMP\draft.md"

# 中文（直接清理导入，省略 --translations）
python scripts/cli.py --bundle "$env:TEMP\sections.json" --dry-run --output "$env:TEMP\draft.md"
```

- 有 `gates.failures` 时不得写库，向用户报告失败项。
- 增量新建笔记且无 `gates.failures` 时，可直接进入第 2 步写库，无需暂停等待确认；若涉及编辑已有笔记或需要 `--force` 覆盖，需先报告草稿与目标笔记信息，待用户确认后再写库。

### 2. 写入 Ygdria

```powershell
python scripts/cli.py --bundle "$env:TEMP\sections.json" --translations "$env:TEMP\translations.json"
```

- 来自 `pdf-extract` 的分段包可附带 `--figures-dir "$env:TEMP\pdf-figs"` 上传本地图表 PNG。
- 详细格式与去重规则见 [references/note-format.md](references/note-format.md)。
