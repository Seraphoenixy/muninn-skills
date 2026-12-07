# muninn-skills

个人跨宿主技能库。每个技能是可复用的任务单元，同时供 Claude Code 与 ChatGPT / Codex 读取。

## 定位

- 跨项目复用的技能放在本仓库 `skills/`。
- 只服务单个项目的技能放在该项目仓库，不进入本仓库。
- 本仓库不创建 `CLAUDE.md`；`AGENTS.md` 是唯一项目指令来源。Claude Code 在项目没有 `CLAUDE.md` 时回退读取 `AGENTS.md`。

## 目录

```text
muninn-skills/
  AGENTS.md                 项目规则
  README.md                 使用说明
  catalog.md                技能登记表
  install.ps1               安装到两个宿主目录
  docs/host-sharing.md      宿主共享与项目技能接入说明
  skills/
    <skill-name>/
      SKILL.md              技能入口
      agents/openai.yaml    OpenAI 侧元数据
      references/           按需读取的规则与格式
      scripts/              确定性执行代码
      tests/                离线测试与固定样本
```

## 技能编写约束

- 一个技能只做一个任务；名称使用小写连字符，领域前缀在前。
- `SKILL.md` frontmatter 只写 `name` 与 `description`；宿主专属设置写入 `agents/openai.yaml` 或项目文档。
- 脚本自包含，按自身文件位置解析资源路径，不依赖当前工作目录。
- 参考资料与脚本分离；`SKILL.md` 保持简短，细节放 `references/`。
- 不在仓库写入令牌、Cookie、密钥、本机绝对路径或用户个人数据。
- 测试不联网、不加载模型、不写入真实笔记；固定 HTML 样本自行构造。

## 验证

```powershell
python -m unittest discover -s skills/pdf-extract/tests -v
python -m unittest discover -s skills/web-article-extract/tests -v
python -m unittest discover -s skills/ygdria-note-import/tests -v
```

```powershell
python skills/web-article-extract/scripts/cli.py "https://example.com/article" --html-file skills/web-article-extract/tests/fixtures/sample_article.html --output "$env:TEMP\web-sections.json"
```

测试与默认示例使用 dry-run，不写入真实笔记；正常处理文章或 PDF 任务时，校验通过后的增量新建笔记可直接写入 Ygdria，对已有笔记的编辑或 `--force` 覆盖需先经用户确认。

## 宿主

| 宿主 | 技能发现路径 | 说明 |
|---|---|---|
| Claude Code | `~/.claude/skills/`、项目 `.claude/skills/` | 读取 `SKILL.md` |
| Codex / ChatGPT | `~/.agents/skills/`、项目 `.agents/skills/` | 读取 `SKILL.md`；技能目录内 `agents/openai.yaml` 提供 OpenAI 侧元数据 |

安装见 `install.ps1` 与 [docs/host-sharing.md](docs/host-sharing.md)。
