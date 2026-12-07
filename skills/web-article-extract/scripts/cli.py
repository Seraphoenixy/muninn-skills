from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from web2note import __version__  # noqa: E402
from web2note.audit import cleanup_hints  # noqa: E402
from web2note.bundle import bundle_payload, write_bundle  # noqa: E402
from web2note.errors import MuninnError  # noqa: E402
from web2note.extract import extract_article  # noqa: E402
from web2note.fetch import fetch_url, read_html_file  # noqa: E402
from web2note.segment import split_sections  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="抓取网页文章正文，识别语言并按标题分段输出 JSON。")
    parser.add_argument("url", help="文章 URL")
    parser.add_argument("--output", required=True, help="分段包输出 JSON 路径")
    parser.add_argument("--html-file", help="离线 HTML 文件，跳过网络抓取")
    parser.add_argument("--max-chars", type=int, default=6000, help="分段字符上限")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        fetched = (
            read_html_file(args.html_file, args.url)
            if args.html_file
            else fetch_url(args.url, timeout=25)
        )
        article = dataclasses.replace(
            extract_article(fetched.html, fetched.requested_url, fetched.final_url),
            canonical_url=fetched.canonical_url,
        )
        sections = split_sections(article.markdown, max_chars=args.max_chars)
        if not sections:
            raise MuninnError("正文分段为空")
        output = Path(args.output).expanduser().resolve()
        write_bundle(output, bundle_payload(article, sections))
        hints = cleanup_hints(sections)
        if hints:
            print(
                f"清理提示：发现 {len(hints)} 处疑似非正文内容，"
                "请按 references/cleaning-rules.md 复核 cleanup_hints。",
                file=sys.stderr,
            )
        print(
            json.dumps(
                {
                    "url": article.canonical_url,
                    "title": article.title,
                    "language": article.language,
                    "sections": len(sections),
                    "chars": len(article.markdown),
                    "output": str(output),
                    "cleanup_hints": hints,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except MuninnError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
