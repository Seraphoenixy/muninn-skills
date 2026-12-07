from __future__ import annotations

import re
from typing import Iterable

from .extract import GENERIC_IMAGE_ALT, NON_CONTENT_IMAGE
from .markdown_utils import LINK_RE, paragraphs

META_LINE = re.compile(
    r"(?:"
    r"\bmin(?:ute)?s?\s+read\b"
    r"|^\s*(?:(?:essay|article|post|note)\s+)?(?:stable|draft)\s+\d"
    r"|^\s*(?:published|updated)\b[^\n]{0,40}\d"
    r"|^\s*by\s+[A-Z][\w .'-]+$"
    r")",
    re.IGNORECASE,
)
RELATED_LINE = re.compile(
    r"^(?:keep reading|related(?: posts?| articles?)?|recommended(?: posts?| articles?)?|"
    r"read next|more posts|more stories|you might also like)\b",
    re.IGNORECASE,
)
IMAGE_ONLY = re.compile(r"^(?:\s*!\[[^\]]*\]\([^)]+\)\s*)+$")
COVER_CREDIT_LINE = re.compile(
    r"^(?:cover(?:\s+image)?|header\s+image|hero\s+image|封面(?:图(?:片)?|来源)?)\s*[:：]",
    re.IGNORECASE,
)


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _section_hints(markdown: str, *, section_index: int = 0) -> list[dict]:
    hints: list[dict] = []
    seen_body_prose = False
    for paragraph in paragraphs(markdown):
        text = _compact(paragraph)
        if not text:
            continue
        if text.startswith("#"):
            continue
        if COVER_CREDIT_LINE.match(text) and len(text) <= 400:
            hints.append(
                {
                    "kind": "cover_credit",
                    "text": text[:160],
                    "reason": "封面图注或封面图片来源，按规则应移除",
                }
            )
            continue
        related = RELATED_LINE.match(text)
        if related:
            rest = LINK_RE.sub(" ", text[related.end() :])
            rest = re.sub(r"[\s:：\-–—,.;!?，。；：！？、]+", "", rest)
            if not rest:
                hints.append(
                    {
                        "kind": "section",
                        "text": text[:160],
                        "reason": "标题或提示语只指向相关阅读、推荐或继续阅读",
                    }
                )
                continue
        if META_LINE.search(text) and len(text) <= 120:
            hints.append(
                {
                    "kind": "meta",
                    "text": text[:160],
                    "reason": "疑似分类、状态、发布日期、作者或阅读时长等页面元信息",
                }
            )
            continue
        if IMAGE_ONLY.match(text):
            flagged = False
            for match in re.finditer(r"!\[([^\]]*)\]\(([^)\s]+)", text):
                alt, url = match.group(1), match.group(2)
                if NON_CONTENT_IMAGE.search(url) or NON_CONTENT_IMAGE.search(alt):
                    hints.append(
                        {
                            "kind": "image",
                            "text": text[:160],
                            "reason": "图片地址或替代文字指向图标、头像、徽标、追踪像素等非正文图片",
                        }
                    )
                    flagged = True
                    break
                if alt.strip().lower() in GENERIC_IMAGE_ALT:
                    hints.append(
                        {
                            "kind": "image",
                            "text": text[:160],
                            "reason": "图片替代文字为空或笼统，需确认是否为正文插图",
                        }
                    )
                    flagged = True
                    break
            if not flagged and section_index == 0 and not seen_body_prose:
                hints.append(
                    {
                        "kind": "image",
                        "text": text[:160],
                        "reason": "位于正文开头的独立图片，疑似封面图或头图，按规则应移除",
                    }
                )
            continue
        seen_body_prose = True
        links = list(LINK_RE.finditer(text))
        if links:
            remainder = LINK_RE.sub(" ", text)
            remainder = re.sub(r"[!\[\]()\s\-–—,.;:，。；：、]+", "", remainder)
            if not remainder:
                hints.append(
                    {
                        "kind": "link",
                        "text": text[:160],
                        "reason": "段落只含链接，疑似分类、导航或相关阅读入口",
                    }
                )
    return hints


def cleanup_hints(sections: Iterable) -> list[dict]:
    """Return conservative, review-only hints for non-body leftovers."""
    hints: list[dict] = []
    for section in sections:
        for hint in _section_hints(section.markdown, section_index=section.index):
            hints.append({"section": section.index, **hint})
    return hints
