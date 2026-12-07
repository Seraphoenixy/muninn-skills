# 宿主共享与项目接入

## 指令文件

本仓库不创建 `CLAUDE.md`。项目规则只写在 `AGENTS.md`：

- Codex / ChatGPT 原生读取 `AGENTS.md`。
- Claude Code 在项目没有 `CLAUDE.md` 时回退读取 `AGENTS.md`。
- 两者同时存在时 `CLAUDE.md` 优先；本仓库刻意不创建它，保证只有一份规则。

若某个项目确实需要 Claude 专属说明，可以在该项目内创建薄 `CLAUDE.md`，首行写 `@AGENTS.md`，只追加 Claude 专属内容。本技能库不采用这种结构。

## 技能安装

共享技能库通过目录联接安装到两个宿主：

| 宿主 | 个人目录 | 项目目录 |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` |
| Codex / ChatGPT | `~/.agents/skills/` | `.agents/skills/` |

`install.ps1` 为 `skills/` 下的每个技能创建两个联接。技能目录只有一份，两个宿主读取同一份 `SKILL.md` 和脚本。

## 项目专属技能

项目专属技能不进入本仓库。在该项目内：

```text
project/
  AGENTS.md
  skills/
    <skill-name>/
      SKILL.md
      agents/openai.yaml
      scripts/
      references/
  .claude/skills/   -> ..\skills
  .agents/skills/   -> ..\skills
```

联接由项目内的安装脚本创建并加入 `.gitignore`；提交规范目录 `skills/`，不提交联接。Windows 使用目录联接，不需要管理员权限。

## 宿主差异

| 内容 | Claude Code | Codex / ChatGPT |
|---|---|---|
| MCP 配置 | `.mcp.json` 或客户端设置 | `.codex/config.toml` |
| 权限、hooks、子代理 | `.claude/` | `.codex/config.toml`、`.codex/agents/*.toml` |
| 技能元数据 | 无额外文件 | 技能内 `agents/openai.yaml` |
| 本地 stdio MCP | 支持 | CLI / IDE 支持；网页端需远程 MCP |

脚本只在能执行本机进程的宿主中运行。网页端或云端会话不能访问本机 loopback 的 Ygdria ETAPI。
