---
name: web-article-extract
description: "抓取静态或服务端渲染的英文/中文网页文章，清理导航、相关阅读、页面元信息与非正文图片，并把 KaTeX/MathJax 公式转换为 LaTeX，识别语言后按标题分段输出标准 JSON（bundle_version: 1）。不绑定翻译与写库，由 translate-en-to-zh 与 ygdria-note-import 等下游技能独立消费。"
---

# 网页文章抽取与分段

本技能从静态或服务端渲染的网页 HTML 中抽取正文、元信息与图片链接，将 KaTeX/MathJax/MathML 公式还原为 `$...$` / `$$...$$`，识别语言（`en` / `zh`）并按标题分段输出标准分段包 JSON。

## 前置条件

- Python 3.10+；在技能目录执行 `pip install -r requirements.txt`（`requests`、`beautifulsoup4`、`lxml`、`markdownify`）。

## 执行

```powershell
python scripts/cli.py "<文章 URL>" --output "$env:TEMP\web-sections.json"
```

- 离线测试可加 `--html-file <本地HTML>`。
- 输出 JSON 摘要包含 `url`、`title`、`language`（`en` / `zh`）、`sections`、`chars`、`output` 与 `cleanup_hints`。
- 若页面需要登录、付费墙或纯客户端 JavaScript 渲染导致正文过短，脚本报错停止。

## 非正文清理

脚本自动删除导航、页脚、分享与订阅、相关阅读、广告、署名与阅读时长、标签条、追踪像素、图标、头像、徽标与 `data:` 图片。`cleanup_hints` 列出仍需判断的段落与图片。

处理分段包前按 [references/cleaning-rules.md](references/cleaning-rules.md) 复核：

1. 逐条核对 `cleanup_hints`，按丢弃清单处理后清空。
2. 保留正文、图注、脚注、来源与引用链接。页面含提示框时，按[正文提示框](references/cleaning-rules.md#正文提示框)核对抽取结果。
3. 删除时同时修改分段包与译文对应段，保持段数、索引与链接一致；无法判断时保留。
