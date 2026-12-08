# 技能登记表

| 技能 | 触发场景 | 依赖 | 宿主验证 | 状态 |
|---|---|---|---|---|
| `pdf-extract` | 解析本地 PDF（双栏排序、页眉页脚去重、位图/矢量图表提取、页面渲染核对），输出分段包 JSON 与图表 PNG | Python 3.10+、`pymupdf`、`Pillow` | 离线单测与目标 PDF 抽取已验证 | 可用 |
| `web-article-extract` | 抓取静态/服务端渲染网页文章，清理导航、相关阅读、页面元信息与非正文图片，还原公式为 LaTeX，识别语言并输出分段包 JSON | Python 3.10+、`requests`、`beautifulsoup4`、`lxml`、`markdownify` | 离线单测与真实网页抽取已验证 | 可用 |
| `youtube-transcript-extract` | 通过 `yt-dlp` 或本地字幕文件提取 YouTube 转写文稿与章节，去重滚动字幕并输出分段包 JSON | Python 3.10+、`yt-dlp` | 离线单测已验证 | 可用 |
| `translate-en-to-zh` | 将英文技术文章、博客或文档翻译为忠实流畅的简体中文（信、达、雅，以信为先） | 无（由调用方模型执行） | — | 可用 |
| `ygdria-note-import` | 消费分段包（及可选译文与图表目录），执行写库前校验、上传附件并通过 MCP 归档到 Ygdria | Python 3.10+、Node 18+、Ygdria 桌面 | 离线单测、MCP 协议与日历写入已验证 | 可用 |
| `ygdria-knowledge-distill` | 将长篇技术文章或播客转写（已有 Ygdria 译文或本地文稿）提炼为单篇结构化知识笔记，保留原译文并以「知识笔记」标签写入 Ygdria 当天日历目录 | Python 3.10+、Node 18+、Ygdria 桌面 | 离线单测已验证 | 可用 |
