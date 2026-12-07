# YouTube 转写文稿清洗与分段规则

## 字幕解析与去重

1. **格式支持**：支持 `.vtt`（WebVTT）、`.srt` 与 YouTube `.json3`。
2. **内联标签清理**：移除 VTT 时间戳标签（如 `<00:01:02.340>`）及样式标签（`<c>`、`<i>`、`<b>` 等）。
3. **滚动字幕去重**：YouTube 自动字幕常在相邻 cue 中重复上一句末尾或整行文本；按前缀/后缀重叠合并并跳过连续重复行，保留唯一语义文本。
4. **舞台/非语音标记**：`[Music]`、`[Applause]`、`[Laughter]` 等纯音效标记在独立成行时默认剔除。

## 段落合并与章节切分

1. **段落合并**：按句末标点（`.`、`?`、`!`、`。`、`？`、`！`）、说话人切换标记（`>>`）或时间间隔（默认超过 2.5 秒）将碎片字幕合并为自然段落。
2. **章节分段**：
   - 若 `.info.json` 含 `chapters`，按章节起止时间将转写段落归入对应章节，生成 `## HH:MM:SS 章节标题`（或 `## MM:SS 章节标题`）。
   - 若无 `chapters`，尝试从视频简介（`description`）中解析时间戳目录行（如 `7:17 AI mania`）。
   - 无章节信息或单章过长时，按 `max_chars`（默认 6000 字符）在段落边界切分，确保下游 `translate-en-to-zh` 与 `ygdria-note-import` 稳定处理。

## 产物格式

输出 `bundle_version: 1` JSON，字段与 `web-article-extract` 保持一致，其中 `url` / `canonical_url` 为规范化 `https://www.youtube.com/watch?v=<id>`，`site` 为 `YouTube`。
