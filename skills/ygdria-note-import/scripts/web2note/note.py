from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from .config import DEFAULT_TAGS
from .errors import WriteError
from .extract import Article
from .markdown_utils import normalize_markdown, strip_leading_h1


@dataclass(frozen=True)
class NoteDraft:
    title: str
    content: str
    tags: list[str]


def _tag_list(
    article: Article,
    extra_tags: tuple[str, ...] | list[str],
    *,
    translated: bool = True,
) -> list[str]:
    is_pdf = str(article.canonical_url or "").startswith("pdf://")
    kind_tag = "PDF文献" if is_pdf else "网页文章"
    base_tags = ["翻译", kind_tag] if translated else [kind_tag]
    result: list[str] = []
    for value in base_tags + list(extra_tags) + list(article.tags):
        value = str(value).strip()
        if value and value not in result:
            result.append(value)
    return result[:12]


def _source_block(article: Article) -> str:
    ref = article.canonical_url or article.url
    if ref.startswith("pdf://"):
        lines = [f"> 来源 PDF：{article.site or ref}"]
    else:
        lines = [f"> 原文：<{ref}>"]
    if article.title:
        lines.append(f"> 原文标题：{article.title}")
    details = []
    if article.author:
        details.append(f"作者：{article.author}")
    if article.published:
        details.append(f"发布：{article.published}")
    if details:
        lines.append("> " + " ｜ ".join(details))
    return "\n".join(lines)


def _normalize_ygdria_syntax(text: str) -> str:
    """Fix flanking bold+punctuation and bold+math spans for Ygdria's Markdown parser."""
    # Fix **...** containing $...$ or ending with punctuation followed by CJK/word char
    def _fix_bold(match: re.Match) -> str:
        inner = match.group(1)
        after = match.group(2)
        if "$" in inner:
            # Split bold around $...$ math spans so KaTeX parses cleanly
            parts = re.split(r"(\$\$?[^$]+\$\$?)", inner)
            rebuilt = "".join(
                p if p.startswith("$") else (f"<strong>{p}</strong>" if p else "")
                for p in parts
            )
            return rebuilt + after
        if inner and inner[-1] in "）)”」』].,;:!?":
            return f"<strong>{inner}</strong>{after}"
        return match.group(0)

    text = re.sub(r"\*\*([^*\n]+?)\*\*([^\s\n,.;:!?，。；：！？、）)”」』\]])", _fix_bold, text)
    text = re.sub(
        r"\*\*([^*\n]*\$[^*\n]+?)\*\*([\s\n,.;:!?，。；：！？、）)”」』\]]|$)",
        lambda m: _fix_bold(m),
        text,
    )
    return text


def build_note(
    article: Article,
    translated_title: str,
    translated_body: str,
    extra_tags: tuple[str, ...] | list[str] = (),
    *,
    translated: bool = True,
) -> NoteDraft:
    title = (translated_title or article.title).strip()
    if not title:
        raise WriteError("笔记标题为空")
    body = normalize_markdown(_normalize_ygdria_syntax(strip_leading_h1(translated_body)))
    if len(re.sub(r"\s+", "", body)) < 50:
        raise WriteError("译文正文过短，未生成笔记")
    content = normalize_markdown(f"{_source_block(article)}\n\n{body}")
    return NoteDraft(
        title=title,
        content=content,
        tags=_tag_list(article, extra_tags, translated=translated),
    )


def suggested_filename(article: Article) -> str:
    path = urlparse(article.canonical_url or article.url).path.rstrip("/")
    name = path.rsplit("/", 1)[-1] if path else urlparse(article.url).netloc
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-") or "article"
    return f"{name}.md"
