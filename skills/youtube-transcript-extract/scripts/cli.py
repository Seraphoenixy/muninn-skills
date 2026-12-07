from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from yt2note.bundle import build_bundle, write_bundle  # noqa: E402
from yt2note.clean import deduplicate_cues, detect_language, merge_paragraphs  # noqa: E402
from yt2note.errors import TranscriptError  # noqa: E402
from yt2note.fetch import canonical_youtube_url, fetch_with_ytdlp  # noqa: E402
from yt2note.parse import parse_subtitles  # noqa: E402
from yt2note.segment import MAX_SECTION_CHARS, build_sections, extract_chapters  # noqa: E402


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="提取并清洗 YouTube 转写文稿，生成标准分段包 JSON。"
    )
    parser.add_argument("url", help="YouTube 视频链接")
    parser.add_argument("--output", "-o", required=True, help="输出分段包 JSON 路径")
    parser.add_argument("--subtitle-file", help="离线读取本地字幕文件（.vtt/.srt/.json3）")
    parser.add_argument("--info-json", help="可选：配合 --subtitle-file 使用的 yt-dlp .info.json")
    parser.add_argument("--lang", default="en,en-US,zh-Hans,zh-CN,zh", help="字幕语言优先级，逗号分隔")
    parser.add_argument("--max-chars", type=int, default=MAX_SECTION_CHARS, help="单段字符上限")
    parser.add_argument("--cookies-from-browser", help="传递给 yt-dlp 的浏览器名称（如 edge、chrome）")
    parser.add_argument("--cookies", help="传递给 yt-dlp 的 cookies.txt 路径")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    langs = tuple(item.strip() for item in args.lang.split(",") if item.strip())
    canonical = canonical_youtube_url(args.url)

    try:
        if args.subtitle_file:
            sub_path = Path(args.subtitle_file)
            if not sub_path.exists():
                raise TranscriptError(f"字幕文件不存在：{sub_path}")
            info: dict = {}
            if args.info_json:
                info_path = Path(args.info_json)
                if not info_path.exists():
                    raise TranscriptError(f"元数据文件不存在：{info_path}")
                info = json.loads(info_path.read_text(encoding="utf-8"))
        else:
            with tempfile.TemporaryDirectory() as tmp:
                info, sub_path = fetch_with_ytdlp(
                    canonical,
                    langs=langs,
                    cookies_from_browser=args.cookies_from_browser,
                    cookies_file=Path(args.cookies) if args.cookies else None,
                    work_dir=Path(tmp),
                )
                sub_content = sub_path.read_text(encoding="utf-8", errors="replace")
                sub_ext = sub_path.suffix
                cues = parse_subtitles(sub_content, sub_ext)
                return _finalize(args, canonical, info, cues)

        sub_content = sub_path.read_text(encoding="utf-8", errors="replace")
        cues = parse_subtitles(sub_content, sub_path.suffix)
        return _finalize(args, canonical, info, cues)
    except TranscriptError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


def _finalize(args: argparse.Namespace, canonical: str, info: dict, cues: list) -> int:
    cleaned_cues = deduplicate_cues(cues)
    paragraphs = merge_paragraphs(cleaned_cues)
    if not paragraphs:
        raise TranscriptError("字幕解析后内容为空")

    title = str(info.get("title") or "").strip() or "YouTube Transcript"
    author = str(info.get("uploader") or info.get("channel") or "").strip() or None
    published = str(info.get("upload_date") or "").strip() or None
    tags = [str(t).strip() for t in (info.get("tags") or []) if str(t).strip()][:8]
    chapters = extract_chapters(info)
    sections = build_sections(paragraphs, chapters, video_title=title, max_chars=args.max_chars)
    language = detect_language("\n".join(p.text for p in paragraphs))

    bundle = build_bundle(
        url=canonical,
        canonical_url=canonical,
        title=title,
        author=author,
        published=published,
        language=language,
        tags=tags,
        sections=sections,
    )
    output_path = write_bundle(bundle, Path(args.output))
    summary = {
        "url": canonical,
        "title": title,
        "language": language,
        "chapters": len(chapters),
        "sections": len(sections),
        "chars": len(bundle["markdown"]),
        "output": str(output_path),
        "cleanup_hints": [],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
