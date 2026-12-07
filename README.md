# muninn-skills

跨宿主技能库，供 Claude Code 与 ChatGPT / Codex 共用。每个技能是一个独立目录，包含 `SKILL.md`、脚本、参考资料与离线测试。

## 安装

把技能目录联接到两个宿主的个人技能目录：

```powershell
.\install.ps1
```

默认目标：

- Claude Code：`$HOME\.claude\skills`
- Codex / ChatGPT：`$HOME\.agents\skills`

卸载联接：

```powershell
.\install.ps1 -Uninstall
```

安装脚本只创建目录联接，不复制文件；修改仓库后立即生效。

## 技能

| 技能 | 用途 |
|---|---|
| `web-article-to-ygdria` | 读取英文网页文章，翻译为简体中文，通过 Ygdria MCP 写入笔记 |

详见 [catalog.md](catalog.md)。

## 项目指令

本仓库不创建 `CLAUDE.md`。项目规则统一写在 [AGENTS.md](AGENTS.md)；Claude Code 在无 `CLAUDE.md` 时回退读取 `AGENTS.md`，Codex 原生读取 `AGENTS.md`。

## 新增技能

1. 新建 `skills/<domain>-<task>/`。
2. 写 `SKILL.md`：frontmatter 仅 `name`、`description`；描述写清触发与不触发场景。
3. 需要宿主专属元数据时添加 `agents/openai.yaml`。
4. 脚本与参考资料分别放入 `scripts/`、`references/`。
5. 补离线测试，并在 `catalog.md` 登记。
6. 运行 `.\install.ps1`，让两个宿主发现新技能。

## 测试

```powershell
python -m unittest discover -s skills/web-article-to-ygdria/tests -v
```
