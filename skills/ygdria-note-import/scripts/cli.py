#!/usr/bin/env python3
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from web2note import __version__  # noqa: E402
from web2note.bundle import (  # noqa: E402
    bundle_payload,
    load_bundle,
    read_translations,
    write_bundle,
)
from web2note.config import ygdria_config  # noqa: E402
from web2note.errors import GateError, MuninnError  # noqa: E402
from web2note.extract import extract_article  # noqa: E402
from web2note.fetch import canonicalize_url, fetch_url, read_html_file  # noqa: E402
from web2note.gates import check_translation  # noqa: E402
from web2note.images import ImageImporter  # noqa: E402
from web2note.markdown_utils import normalize_markdown, sha256_text  # noqa: E402
from web2note.mcp_client import McpStdioClient  # noqa: E402
from web2note.note import build_note  # noqa: E402
from web2note.segment import split_sections  # noqa: E402
from web2note.sink import YgdriaSink  # noqa: E402
from web2note.state import StateStore  # noqa: E402


def log(message: str) -> None:
    print(message, file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="抓取网页文章并分段，校验调用方提供的译文后通过 Ygdria MCP 写入笔记。"
    )
    parser.add_argument("url", nargs="?", help="文章 URL；使用 --bundle 时可省略")
    parser.add_argument("--folder", help="Ygdria 目标目录路径；默认写入日历树的今日笔记")
    parser.add_argument(
        "--extract", action="store_true", help="只抓取并输出分段包，不翻译、不写库"
    )
    parser.add_argument(
        "--bundle", help="使用已生成的分段包 JSON，跳过抓取与分段"
    )
    parser.add_argument("--translations", help="调用方提供的译文 JSON 文件")
    parser.add_argument(
        "--direct", action="store_true", help="跳过翻译直接清理并导入（中文文章默认启用）"
    )
    parser.add_argument("--figures-dir", help="本地图表 PNG 目录（嵌入并上传为笔记附件）")
    parser.add_argument("--dry-run", action="store_true", help="只生成 Markdown，不写库")
    parser.add_argument("--output", help="--extract 的分段包或 --dry-run 的 Markdown 输出路径")
    parser.add_argument("--html-file", help="离线 HTML 文件，跳过网络抓取")
    parser.add_argument("--tags", default="", help="额外标签，逗号分隔")
    parser.add_argument("--max-chars", type=int, default=6000, help="分段字符上限")
    parser.add_argument("--force", action="store_true", help="忽略本地状态并更新已有笔记")
    parser.add_argument("--skip-gates", action="store_true", help="校验失败仍继续写库")
    parser.add_argument(
        "--no-images", action="store_true", help="不下载图片，保留原始图片地址"
    )
    parser.add_argument("--mcp-entry", help="Ygdria MCP index.js 路径")
    parser.add_argument("--state-file", help="本地状态文件路径")
    parser.add_argument("--mcp-timeout", type=int, help="MCP 请求超时秒数")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def _tags(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _summary(article, draft, sections, report, *, output: str | None = None) -> dict:
    result = {
        "url": article.canonical_url,
        "title": draft.title,
        "sections": len(sections),
        "chars": len(draft.content),
        "tags": draft.tags,
        "gates": {
            "passed": report.passed,
            "failures": report.failures,
            "warnings": report.warnings,
        },
    }
    if output:
        result["output"] = output
    return result


def _extract_summary(article, sections, output: str) -> dict:
    return {
        "url": article.canonical_url,
        "title": article.title,
        "language": article.language,
        "sections": len(sections),
        "chars": len(article.markdown),
        "output": output,
    }


def _load_article(args):
    if not args.url:
        raise MuninnError("缺少 URL")
    if args.html_file:
        fetched = read_html_file(args.html_file, args.url)
    else:
        log(f"抓取：{args.url}")
        fetched = fetch_url(args.url, timeout=25)
    log(f"抽取正文：{fetched.final_url}")
    article = dataclasses.replace(
        extract_article(fetched.html, fetched.requested_url, fetched.final_url),
        canonical_url=fetched.canonical_url,
    )
    log(
        f"标题：{article.title}｜正文字符：{len(article.markdown)}｜"
        f"代码块：{len(article.code_blocks)}｜链接：{len(article.links)}"
    )
    return article


def run(args: argparse.Namespace) -> int:
    if args.extract and args.translations:
        raise MuninnError("--extract 与 --translations 不能同时使用")

    if args.bundle:
        article, sections = load_bundle(Path(args.bundle).expanduser())
        if args.url and canonicalize_url(args.url) != article.canonical_url:
            raise MuninnError(
                f"URL 与分段包不一致：{args.url} ≠ {article.canonical_url}"
            )
        log(f"读取分段包：{args.bundle}｜{len(sections)} 段")
    else:
        article = _load_article(args)
        sections = split_sections(article.markdown, max_chars=args.max_chars)
        if not sections:
            raise MuninnError("正文分段为空")
        log(f"分段：{len(sections)} 段")

    if args.extract:
        if not args.output:
            raise MuninnError("--extract 需要 --output 指定分段包路径")
        output = Path(args.output).expanduser()
        write_bundle(output, bundle_payload(article, sections))
        log(f"已写入分段包：{output}")
        print(
            json.dumps(
                _extract_summary(article, sections, str(output)),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    is_translated = bool(args.translations)
    if args.translations:
        translated_title, translated_sections = read_translations(
            Path(args.translations).expanduser(), sections
        )
    elif article.language == "zh" or args.direct:
        translated_title = article.title
        translated_sections = [section.markdown for section in sections]
    else:
        raise MuninnError(
            "英文文章未提供译文：先用 --extract 生成分段包，经 translate-en-to-zh 翻译后以 --translations 提交"
        )

    translated_body = normalize_markdown("\n\n".join(translated_sections))
    is_pdf = article.source_type == "pdf" or str(article.canonical_url or "").startswith("pdf://")
    report = check_translation(article.markdown, translated_body, is_pdf=is_pdf)
    for failure in report.failures:
        log(f"校验失败：{failure}")
    for warning in report.warnings:
        log(f"校验提示：{warning}")
    if report.failures and not args.skip_gates:
        raise GateError("写库前校验未通过；修正译文后重试，或使用 --skip-gates 强制继续")

    fig_dir = Path(args.figures_dir).expanduser().resolve() if args.figures_dir else None
    if fig_dir and fig_dir.is_dir():
        fig_files = sorted(list(fig_dir.glob("*.png")) + list(fig_dir.glob("*.svg")))
        unreferenced = [
            p for p in fig_files
            if f"({p.name})" not in translated_body
        ]
        if unreferenced:
            fig_lines = ["## 提取图表", ""]
            for p in unreferenced:
                fig_lines.append(f'![{p.stem}]({p.name})\n\n<p style="text-align: center"><em>{p.stem}</em></p>')
            translated_body = normalize_markdown(translated_body + "\n\n" + "\n\n".join(fig_lines))

    extra_tags = _tags(args.tags)
    draft = build_note(
        article,
        translated_title,
        translated_body,
        tuple(extra_tags),
        translated=is_translated,
    )

    if args.dry_run:
        if args.output:
            output = Path(args.output).expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(draft.content, encoding="utf-8")
            log(f"已写入：{output}")
            print(
                json.dumps(
                    _summary(article, draft, sections, report, output=str(output)),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(draft.content, end="")
        return 0

    ygdria = ygdria_config(
        folder=args.folder,
        mcp_entry=args.mcp_entry,
        state_file=args.state_file,
        timeout=args.mcp_timeout,
    )
    if ygdria.mcp_entry is None:
        raise MuninnError(
            "未找到 Ygdria MCP 入口。设置 MUNINN_YGDRIA_MCP 或传入 --mcp-entry。"
        )
    state = StateStore(ygdria.state_file)
    source_hash = sha256_text(article.markdown)
    content_hash = sha256_text(draft.content)

    images = None if args.no_images else ImageImporter(ygdria.api_url, local_dir=fig_dir)
    log(f"连接 Ygdria MCP：{ygdria.mcp_entry}")
    with McpStdioClient(ygdria.mcp_entry, timeout=ygdria.timeout) as client:
        sink = YgdriaSink(client, images=images)
        result = sink.write(
            draft,
            ygdria.folder,
            state,
            canonical_url=article.canonical_url,
            source_hash=source_hash,
            content_hash=content_hash,
            force=args.force,
        )

    payload = _summary(article, draft, sections, report)
    uploaded = [item for item in result.images if item.attachment_url]
    failed = [item for item in result.images if item.error]
    payload.update(
        {
            "action": result.action,
            "note_id": result.note_id,
            "version": result.version,
            "message": result.message,
            "folder": ygdria.folder,
            "images": {
                "uploaded": len(uploaded),
                "failed": [
                    {"url": item.source_url, "error": item.error} for item in failed
                ],
            },
        }
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except MuninnError as error:
        log(f"错误：{error}")
        return error.exit_code
    except KeyboardInterrupt:
        log("已取消")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
