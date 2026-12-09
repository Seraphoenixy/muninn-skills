---
name: youtube-transcript-extract
description: "通过 yt-dlp 或本地字幕文件（VTT/SRT/JSON3）提取 YouTube 视频转写文稿与章节信息，去重滚动字幕、合并段落并按章节分段输出标准 JSON（bundle_version: 1），供 translate-en-to-zh 与 ygdria-note-import 下游消费。"
---

# YouTube 转写文稿抽取与分段

本技能提取 YouTube 视频的字幕或自动转写文稿（`.vtt` / `.srt` / `.json3`），清理滚动重复行与内联时间标签，按章节或长度分段输出标准分段包 JSON（`bundle_version: 1`），与 `translate-en-to-zh`、`ygdria-note-import` 衔接。

## 前置条件

- Python 3.10+；在技能目录执行 `pip install -r requirements.txt`（`yt-dlp`）。
- 若 YouTube 返回登录或人机校验提示，需通过 `--cookies-from-browser <浏览器>`（如 `edge`、`chrome`）或 `--cookies <cookies.txt>` 传入本机已登录会话，也可离线传入已导出的字幕文件。

## 执行

```powershell
# 在线抓取字幕并生成分段包
python scripts/cli.py "https://www.youtube.com/watch?v=<VIDEO_ID>" --output "$env:TEMP\yt-sections.json"

# 需要本机浏览器 Cookie 时
python scripts/cli.py "https://www.youtube.com/watch?v=<VIDEO_ID>" --cookies-from-browser edge --output "$env:TEMP\yt-sections.json"

# 离线处理本地字幕（可选附带 yt-dlp 的 .info.json）
python scripts/cli.py "https://www.youtube.com/watch?v=<VIDEO_ID>" --subtitle-file path/to/video.en.vtt --info-json path/to/video.info.json --output "$env:TEMP\yt-sections.json"
```

- 常用选项：`--lang en`（优先语言，支持逗号分隔如 `en,zh-Hans`）、`--max-chars 6000`（单段上限）。
- 输出 JSON 摘要包含 `url`、`title`、`language`、`sections`、`chars`、`output` 与 `cleanup_hints`。

## 清洗与分段规则

详细清洗与章节分段规则见 [references/transcript-rules.md](references/transcript-rules.md)。
