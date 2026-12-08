from __future__ import annotations

import json
from pathlib import Path

from .errors import MuninnError, TranslationError
from .extract import Article, detect_language
from .markdown_utils import code_blocks, headings, links
from .segment import Section

BUNDLE_VERSION = 1


def _opt_text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def bundle_payload(article: Article, sections: list[Section]) -> dict:
    return {
        "bundle_version": BUNDLE_VERSION,
        "url": article.url,
        "canonical_url": article.canonical_url,
        "title": article.title,
        "author": article.author,
        "published": article.published,
        "site": article.site,
        "language": article.language,
        "tags": list(article.tags),
        "markdown": article.markdown,
        "sections": [
            {
                "index": section.index,
                "heading_path": list(section.heading_path),
                "markdown": section.markdown,
            }
            for section in sections
        ],
    }


def write_bundle(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_bundle(path: Path) -> tuple[Article, list[Section]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MuninnError(f"分段包无法读取：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise MuninnError("分段包顶层必须是对象")
    if data.get("bundle_version") != BUNDLE_VERSION:
        raise MuninnError(
            f"不支持的分段包版本：{data.get('bundle_version')}（需要 {BUNDLE_VERSION}）"
        )

    title = str(data.get("title") or "").strip()
    markdown = str(data.get("markdown") or "")
    source_type = str(data.get("source_type") or "web").strip().lower()
    raw_url = str(data.get("canonical_url") or data.get("url") or "").strip()
    if not raw_url and source_type == "pdf":
        pdf_path = str(data.get("path") or "").strip()
        if pdf_path:
            import hashlib
            digest = hashlib.sha256(pdf_path.encode("utf-8")).hexdigest()[:12]
            raw_url = f"pdf://{digest}/{Path(pdf_path).name}"
    canonical_url = raw_url
    if not title or not markdown.strip() or not canonical_url:
        raise MuninnError("分段包缺少标题、正文或原文地址")

    items = data.get("sections")
    if not isinstance(items, list) or not items:
        raise MuninnError("分段包没有分段")

    sections: list[Section] = []
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            raise MuninnError("分段包的 sections 项必须是对象")
        text = item.get("markdown")
        if not isinstance(text, str) or not text.strip():
            raise MuninnError(f"分段包第 {position} 段内容为空")
        index = item.get("index", position)
        if not isinstance(index, int) or index != position:
            raise MuninnError("分段索引必须从 0 连续递增")
        heading_path = item.get("heading_path") or []
        if not isinstance(heading_path, list):
            raise MuninnError("分段包的 heading_path 必须是数组")
        sections.append(
            Section(
                index,
                tuple(str(part) for part in heading_path),
                text,
                len(text),
            )
        )

    tags = data.get("tags") or []
    if not isinstance(tags, list):
        raise MuninnError("分段包的 tags 必须是数组")

    raw_lang = str(data.get("language") or "").strip().lower()
    language = raw_lang if raw_lang in {"zh", "en"} else detect_language(markdown)

    article = Article(
        url=str(data.get("url") or canonical_url),
        canonical_url=canonical_url,
        title=title,
        author=_opt_text(data.get("author")),
        published=_opt_text(data.get("published")),
        site=_opt_text(data.get("site")) or (
            f"{Path(str(data.get('path') or '')).name}（共 {data.get('pages')} 页）"
            if source_type == "pdf" and data.get("path")
            else None
        ),
        tags=[str(tag) for tag in tags],
        markdown=markdown,
        headings=headings(markdown),
        code_blocks=code_blocks(markdown),
        links=links(markdown),
        language=language,
        source_type=source_type,
    )
    return article, sections


def read_translations(path: Path, sections: list[Section]) -> tuple[str, list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TranslationError(f"译文文件无法读取：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise TranslationError("译文文件顶层必须是对象")

    title = str(data.get("title") or "").strip()
    if not title:
        raise TranslationError("译文缺少标题")

    items = data.get("sections")
    if not isinstance(items, list):
        raise TranslationError("译文缺少 sections 数组")
    if len(items) != len(sections):
        raise TranslationError(
            f"译文段数与分段包不一致：分段包 {len(sections)} 段，译文 {len(items)} 段"
        )

    by_index: dict[int, str] = {}
    for item in items:
        if not isinstance(item, dict):
            raise TranslationError("译文的 sections 项必须是对象")
        index = item.get("index")
        text = item.get("markdown")
        if not isinstance(index, int) or not 0 <= index < len(sections):
            raise TranslationError(f"译文分段索引无效：{index!r}")
        if index in by_index:
            raise TranslationError(f"译文分段索引重复：{index}")
        if not isinstance(text, str) or not text.strip():
            raise TranslationError(f"译文分段 {index} 为空")
        by_index[index] = text

    missing = [index for index in range(len(sections)) if index not in by_index]
    if missing:
        raise TranslationError(
            "译文缺少分段：" + ", ".join(str(index) for index in missing)
        )
    return title, [by_index[section.index].strip() for section in sections]
