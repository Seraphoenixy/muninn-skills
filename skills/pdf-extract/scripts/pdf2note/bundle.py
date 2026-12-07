from __future__ import annotations

import json
from pathlib import Path

from .extract_text import ExtractedPdf, PdfSection, detect_pdf_language

BUNDLE_VERSION = 1


def bundle_payload(pdf: ExtractedPdf) -> dict:
    return {
        "bundle_version": BUNDLE_VERSION,
        "source_type": "pdf",
        "path": pdf.path,
        "title": pdf.title,
        "author": pdf.author,
        "pages": pdf.pages,
        "language": pdf.language,
        "has_text_layer": pdf.has_text_layer,
        "image_count": pdf.image_count,
        "drawing_count": pdf.drawing_count,
        "formula_pages": list(pdf.formula_pages),
        "table_pages": list(pdf.table_pages),
        "figures": list(pdf.figures),
        "markdown": pdf.markdown,
        "sections": [
            {
                "index": s.index,
                "heading_path": list(s.heading_path),
                "pages": list(s.pages),
                "has_formulas": s.has_formulas,
                "has_tables": s.has_tables,
                "markdown": s.markdown,
            }
            for s in pdf.sections
        ],
    }


def write_bundle(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def load_bundle(path: Path) -> ExtractedPdf:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("bundle_version") != BUNDLE_VERSION:
        raise ValueError(f"不支持的分段包版本：{data.get('bundle_version')}")
    sections = [
        PdfSection(
            index=int(item["index"]),
            heading_path=tuple(str(p) for p in item.get("heading_path") or []),
            markdown=str(item["markdown"]),
            chars=len(str(item["markdown"])),
        )
        for item in data["sections"]
    ]
    markdown = str(data.get("markdown") or "")
    lang = str(data.get("language") or "").strip().lower()
    if lang not in {"zh", "en"}:
        lang = detect_pdf_language(markdown)
    return ExtractedPdf(
        path=str(data.get("path") or ""),
        title=str(data.get("title") or "Untitled PDF"),
        author=data.get("author"),
        pages=int(data.get("pages") or 0),
        language=lang,
        markdown=markdown,
        sections=sections,
        has_text_layer=bool(data.get("has_text_layer", True)),
        image_count=int(data.get("image_count") or 0),
        drawing_count=int(data.get("drawing_count") or 0),
    )


def read_translations(path: Path, sections: list[PdfSection]) -> tuple[str, list[str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    title = str(data.get("title") or "").strip()
    if not title:
        raise ValueError("译文缺少 title")
    items = data.get("sections")
    if not isinstance(items, list) or len(items) != len(sections):
        raise ValueError(
            f"译文段数与分段包不一致：期望 {len(sections)} 段，实际 {len(items) if isinstance(items, list) else 0} 段"
        )
    by_index: dict[int, str] = {}
    for item in items:
        idx = item.get("index")
        text = str(item.get("markdown") or "").strip()
        if not isinstance(idx, int) or not text:
            raise ValueError("译文 sections 必须包含有效 index 与非空 markdown")
        by_index[idx] = text
    ordered = [by_index[s.index] for s in sections]
    return title, ordered
