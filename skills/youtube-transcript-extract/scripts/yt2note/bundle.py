from __future__ import annotations

import json
from pathlib import Path

from .segment import Section

BUNDLE_VERSION = 1


def _format_upload_date(raw: str | None) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def build_bundle(
    *,
    url: str,
    canonical_url: str,
    title: str,
    author: str | None,
    published: str | None,
    language: str,
    tags: list[str],
    sections: list[Section],
) -> dict:
    full_markdown = "\n\n".join(s.markdown.strip() for s in sections if s.markdown.strip()) + "\n"
    return {
        "bundle_version": BUNDLE_VERSION,
        "url": url,
        "canonical_url": canonical_url,
        "title": title,
        "author": author,
        "published": _format_upload_date(published),
        "site": "YouTube",
        "language": language,
        "tags": tags[:8],
        "markdown": full_markdown,
        "sections": [
            {
                "index": s.index,
                "heading_path": list(s.heading_path),
                "markdown": s.markdown,
            }
            for s in sections
        ],
        "cleanup_hints": [],
    }


def write_bundle(bundle: dict, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
