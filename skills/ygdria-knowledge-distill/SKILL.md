---
name: ygdria-knowledge-distill
description: 将深度技术文章（如工程实践分享）或长篇播客/访谈转写（已有 Ygdria 译文笔记或本地文稿）提炼整理为单篇结构化知识笔记，保留原译文存档并以「知识笔记」标签归档至 Ygdria 当天日历目录。当用户要求把某篇文章、播客或已有翻译笔记“整理为知识笔记”“提炼知识”“沉淀为结构化笔记”时使用。
---

# Ygdria 知识笔记整理

将长篇技术文章或播客访谈的线性对话与草稿整理为分章节、保留论述深度的知识笔记，保留原译文笔记不覆盖，并将新笔记写入 Ygdria 当天日历目录。

## 执行流程

1. **获取源材料**：
   - 若来源为已有 Ygdria 笔记，运行导出命令读取完整正文与元数据（`noteId`、标题、版本、原文链接）。
   - 若来源为本地 Markdown、纯文本或分段包 JSON，直接读取其全文。
2. **阅读整理规范**：
   - 执行整理前先读取 [references/note-structure.md](references/note-structure.md)，按自然主题分章节组织，不套用死板模板过度压缩原论证细节。
3. **单上下文整理**：
   - 由当前上下文直接完成全文阅读与分章节整理，不拆分子 agent，确保术语与行文一致。
   - 剔除播客寒暄、口头填充与重复啰嗦，整合为连贯的章节阐述；完整保留关键论证、类比、数据与案例；开头保留**原文链接**，正文不补充源材料未出现的信息，不保留逐段来源锚点或时间戳。
4. **校验与归档**：
   - 先运行 `--dry-run` 校验知识笔记结构与 Markdown 格式。
   - 校验通过后执行写入：在当天 `日历/YYYY/MM - 月份/DD - 周几` 目录**新建**独立知识笔记，附加 `知识笔记` 及来源类型标签，不覆盖原译文存档。

## 脚本用法

从 Ygdria 读取已有笔记作为源材料：

```powershell
python skills/ygdria-knowledge-distill/scripts/cli.py fetch --query "<笔记标题关键词>" --out "$env:TEMP\distill_source.json"
python skills/ygdria-knowledge-distill/scripts/cli.py fetch --note-id "<noteId>" --out "$env:TEMP\distill_source.json"
```

校验并预览知识笔记（默认干跑，不写库）：

```powershell
python skills/ygdria-knowledge-distill/scripts/cli.py publish --input "$env:TEMP\distilled_note.md" --title "<知识笔记标题>" --kind article --tags "专题标签" --dry-run
```

写入 Ygdria（新建独立知识笔记）：

```powershell
python skills/ygdria-knowledge-distill/scripts/cli.py publish --input "$env:TEMP\distilled_note.md" --title "<知识笔记标题>" --kind podcast --tags "专题标签"
```

常用参数：

- `--kind`：`article`（附加标签 `技术文章`）或 `podcast`（附加标签 `播客精要`）
- `--source-note-id` / `--source-url`：可选，补充或覆盖溯源元信息
- `--folder`：指定 Ygdria 目标目录，默认使用当天日历路径
- `--mcp-entry`：指定 Ygdria MCP 入口（或设置环境变量 `MUNINN_YGDRIA_MCP`）
