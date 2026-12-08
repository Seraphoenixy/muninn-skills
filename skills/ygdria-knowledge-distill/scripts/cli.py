from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from mcp import DistillError, McpStdioClient, resolve_folder_id  # noqa: E402

_CALENDAR_MONTHS = (
    "一月", "二月", "三月", "四月", "五月", "六月",
    "七月", "八月", "九月", "十月", "十一月", "十二月",
)
_CALENDAR_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
_KIND_TAGS = {"article": "技术文章", "podcast": "播客精要"}
_ESCAPE_ARTIFACT_RE = re.compile(r"\\[:.\-+]")
_PLACEHOLDER_RE = re.compile(r"<(?!https?://|mailto:)[^>\s]{1,40}>|\bTODO\b")
_H2_RE = re.compile(r"^##\s+\S", re.M)
_PROVENANCE_RE = re.compile(r"^>\s*(?:来源|原文|对应译文笔记|noteId)", re.M)
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|`[^`\n]+`")


def default_calendar_folder(today: date | None = None) -> str:
    """Return Ygdria calendar tree path for the given date (defaults to today)."""
    target = today or date.today()
    month_name = _CALENDAR_MONTHS[target.month - 1]
    weekday_name = _CALENDAR_WEEKDAYS[target.weekday()]
    return (
        f"日历/{target.year:04d}/"
        f"{target.month:02d} - {month_name}/"
        f"{target.day:02d} - {weekday_name}"
    )


def build_tags(kind: str, extra_tags: str = "") -> list[str]:
    """Build deduplicated tag list always including 知识笔记 and kind tag."""
    if kind not in _KIND_TAGS:
        raise DistillError(f"不支持的知识笔记类型：{kind}（可选：article, podcast）")
    raw = ["知识笔记", _KIND_TAGS[kind]]
    if extra_tags:
        raw.extend(part.strip() for part in extra_tags.split(",") if part.strip())
    seen: set[str] = set()
    result: list[str] = []
    for tag in raw:
        if tag not in seen:
            seen.add(tag)
            result.append(tag)
    return result


def validate_knowledge_note(title: str, content: str) -> tuple[list[str], list[str]]:
    """Validate structure, provenance, and formatting of a distilled knowledge note."""
    failures: list[str] = []
    warnings: list[str] = []

    clean_title = title.strip()
    if not clean_title:
        failures.append("标题为空")
    elif _PLACEHOLDER_RE.search(clean_title):
        failures.append(f"标题包含未替换占位符：{clean_title}")
    elif re.search(r"[｜|]\s*知识笔记\s*$", clean_title):
        failures.append("标题不应包含 `｜知识笔记` 后缀，类型已通过标签区分")

    body = content.strip()
    if len(body) < 300:
        failures.append(f"正文过短（{len(body)} 字符，至少需要 300 字符）")

    if not extract_source_url(body):
        failures.append("开头元信息区缺少原文链接（需在首部包含 `http://` 或 `https://` 链接）")

    h2_count = len(_H2_RE.findall(body))
    if h2_count < 3:
        failures.append(f"二级标题不足（当前 {h2_count} 个，至少需要 3 个 `## ` 分区）")

    stripped_code = _CODE_BLOCK_RE.sub("", body)
    escapes = _ESCAPE_ARTIFACT_RE.findall(stripped_code)
    if escapes:
        failures.append(f"正文包含编辑器残留反斜杠转义（{len(escapes)} 处）：{', '.join(escapes[:5])}")

    if _PLACEHOLDER_RE.search(stripped_code):
        warnings.append("正文中疑似存在未替换占位符（如 <...> 或 TODO）")

    return failures, warnings


def extract_source_url(content: str) -> str | None:
    """Extract first URL from the leading provenance quote block if present."""
    head = "\n".join(content.splitlines()[:10])
    m = re.search(r"https?://[^\s>)\"']+", head)
    return m.group(0) if m else None


def inject_provenance_if_needed(
    content: str,
    *,
    kind: str,
    source_note_id: str | None = None,
    source_url: str | None = None,
) -> str:
    """Ensure leading provenance block includes source_url if provided."""
    if not source_url or extract_source_url(content):
        return content
    return f"> 原文：<{source_url}>\n" + content.lstrip()


def cmd_fetch(args: argparse.Namespace) -> int:
    with McpStdioClient(args.mcp_entry) as client:
        note_id = args.note_id
        if not note_id:
            search = client.call_tool("search_notes", {"query": args.query})
            items = search.get("items", []) if isinstance(search, dict) else []
            if not items:
                raise DistillError(f"未在 Ygdria 中找到匹配笔记：{args.query}")
            note_id = items[0]["noteId"]
        note = client.call_tool("get_note", {"noteId": note_id})
        payload = {
            "note_id": note.get("id") or note_id,
            "title": note.get("title", ""),
            "version": note.get("version"),
            "tags": (note.get("properties") or {}).get("tags", []),
            "source_url": extract_source_url(note.get("content", "")),
            "content": note.get("content", ""),
        }
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(json.dumps({k: v for k, v in payload.items() if k != "content"}, ensure_ascii=False, indent=2))
    else:
        print(text)
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    in_path = Path(args.input)
    if not in_path.is_file():
        raise DistillError(f"输入文件不存在：{in_path}")
    content = in_path.read_text(encoding="utf-8")
    content = inject_provenance_if_needed(
        content,
        kind=args.kind,
        source_note_id=args.source_note_id,
        source_url=args.source_url,
    )
    tags = build_tags(args.kind, args.tags)
    folder = args.folder or default_calendar_folder()
    failures, warnings = validate_knowledge_note(args.title, content)

    if failures and not args.skip_gates:
        for msg in failures:
            print(f"校验失败：{msg}", file=sys.stderr)
        for msg in warnings:
            print(f"校验提示：{msg}", file=sys.stderr)
        return 1

    summary = {
        "title": args.title.strip(),
        "kind": args.kind,
        "chars": len(content),
        "tags": tags,
        "folder": folder,
        "gates": {"passed": not failures, "failures": failures, "warnings": warnings},
    }

    if args.dry_run:
        summary["action"] = "dry-run"
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    with McpStdioClient(args.mcp_entry) as client:
        parent_id = resolve_folder_id(client, folder)
        created = client.call_tool(
            "create_note",
            {
                "parentPlacementId": parent_id,
                "title": args.title.strip(),
                "content": content,
                "contentFormat": "markdown",
                "tags": tags,
            },
        )
    summary["action"] = "created"
    summary["note_id"] = created.get("id") if isinstance(created, dict) else None
    summary["version"] = created.get("version") if isinstance(created, dict) else None
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Distill technical articles or podcasts into Ygdria knowledge notes.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch an existing Ygdria note as source material.")
    grp = p_fetch.add_mutually_exclusive_group(required=True)
    grp.add_argument("--note-id", help="Exact Ygdria noteId.")
    grp.add_argument("--query", help="Search query to locate source note.")
    p_fetch.add_argument("--out", help="Optional output JSON file path.")
    p_fetch.add_argument("--mcp-entry", help="Override Ygdria MCP entry script.")

    p_pub = sub.add_parser("publish", help="Validate and publish a new distilled knowledge note to Ygdria.")
    p_pub.add_argument("--input", required=True, help="Markdown file of the distilled knowledge note.")
    p_pub.add_argument("--title", required=True, help="Title of the new knowledge note.")
    p_pub.add_argument("--kind", choices=["article", "podcast"], default="article", help="Source material kind.")
    p_pub.add_argument("--tags", default="", help="Comma-separated extra tags.")
    p_pub.add_argument("--source-note-id", help="Optional original Ygdria noteId for provenance.")
    p_pub.add_argument("--source-url", help="Optional original URL for provenance.")
    p_pub.add_argument("--folder", help="Target Ygdria folder path (defaults to today's calendar folder).")
    p_pub.add_argument("--dry-run", action="store_true", help="Validate without writing to Ygdria.")
    p_pub.add_argument("--skip-gates", action="store_true", help="Proceed even when validation fails.")
    p_pub.add_argument("--mcp-entry", help="Override Ygdria MCP entry script.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            return cmd_fetch(args)
        if args.command == "publish":
            return cmd_publish(args)
    except DistillError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
