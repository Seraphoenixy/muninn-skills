from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

_LIGATURES = str.maketrans(
    {
        "\ufb00": "ff",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
        "\ufb05": "ft",
        "\ufb06": "st",
    }
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+){0,3}|[A-Z]\.\d+(?:\.\d+)*)\s+\S+"
)
_ROMAN_HEADING_RE = re.compile(
    r"^(?:I|II|III|IV|V|VI|VII|VIII|IX|X|XI|XII)\s+[A-Z][A-Z0-9\s\-:]+$"
)
_SUBSEC_LETTER_HEADING_RE = re.compile(
    r"^[A-G]\s+[A-Z][A-Za-z0-9\s\-:]+$"
)
_NAMED_HEADING_RE = re.compile(
    r"^(?:Abstract|Introduction|Background|Related Work|Overview|Methodology|"
    r"Evaluation|Experiments|Results|Discussion|Conclusion|Conclusions|"
    r"Future Work|Acknowledgments|Acknowledgements|References|Appendix(?:\s+[A-Z0-9]+)?)\b",
    re.IGNORECASE,
)
_MATH_FONT_RE = re.compile(
    r"(?:cmmi|cmsy|cmex|msam|msbm|mtmi|mtsy|symbol|cambriamath|stix|latinmodern-math|euler|rsfs)",
    re.IGNORECASE,
)
_MATH_CHAR_RE = re.compile(r"[∑∏∫√∞≤≥≠≈∈∉⊂⊆∪∩∀∃→⇒↔±×÷∂∇α-ωΑ-Ω]")
_TABLE_CAPTION_RE = re.compile(r"^(?:Table|TABLE|表)\s+\d+[a-z]?(?:[:.\s]|$)")
_AFFIL_OR_EMAIL_RE = re.compile(
    r"(?:@|university|institute|department|school|laboratory|lab\b|college|corp\.|"
    r"inc\.|gmbh|ab\b|usa\b|uk\b|germany|singapore|sweden|france|china|^\d{4,6}\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PdfSection:
    index: int
    heading_path: tuple[str, ...]
    markdown: str
    chars: int
    pages: tuple[int, ...] = ()
    has_formulas: bool = False
    has_tables: bool = False


@dataclass(frozen=True)
class ExtractedPdf:
    path: str
    title: str
    author: str | None
    pages: int
    language: str
    markdown: str
    sections: list[PdfSection]
    has_text_layer: bool
    image_count: int
    drawing_count: int
    formula_pages: tuple[int, ...] = ()
    table_pages: tuple[int, ...] = ()
    figures: tuple[dict, ...] = ()


def _clean_text(text: str) -> str:
    text = text.translate(_LIGATURES)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text


def detect_pdf_language(markdown: str) -> str:
    cjk_count = len(_CJK_RE.findall(markdown))
    latin_count = len(_LATIN_RE.findall(markdown))
    total = cjk_count + latin_count
    if cjk_count >= 20 and (total == 0 or cjk_count / total >= 0.2):
        return "zh"
    return "en"


def _normalize_hf_key(text: str) -> str:
    collapsed = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\d+", "#", collapsed)


def _find_repeated_headers_footers(doc: pymupdf.Document) -> set[str]:
    if len(doc) < 3:
        return set()
    counts: Counter[str] = Counter()
    threshold = max(3, len(doc) // 2)
    for page in doc:
        h = page.rect.height
        seen_on_page: set[str] = set()
        for block in page.get_text("blocks"):
            if block[6] != 0:
                continue
            y0, y1, text = block[1], block[3], block[4].strip()
            if not text:
                continue
            if y0 < h * 0.08 or y1 > h * 0.92:
                key = _normalize_hf_key(text)
                if len(key) <= 120:
                    seen_on_page.add(key)
        for key in seen_on_page:
            counts[key] += 1
    return {key for key, count in counts.items() if count >= threshold}


def _body_font_size(doc: pymupdf.Document) -> float:
    sizes: Counter[float] = Counter()
    sample_pages = min(len(doc), 8)
    for i in range(sample_pages):
        info = doc[i].get_text("dict")
        for block in info.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    text = span.get("text", "").strip()
                    if text:
                        sizes[round(float(span.get("size", 10.0)), 1)] += len(text)
    if not sizes:
        return 10.0
    return sizes.most_common(1)[0][0]


def _page_has_formulas_and_tables(page: pymupdf.Page, page_dict: dict) -> tuple[bool, bool]:
    math_spans = 0
    math_chars = 0
    has_table = False
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        block_text_parts: list[str] = []
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                t = span.get("text", "")
                if not t.strip():
                    continue
                block_text_parts.append(t)
                font = str(span.get("font", ""))
                if _MATH_FONT_RE.search(font):
                    math_spans += 1
                math_chars += len(_MATH_CHAR_RE.findall(t))
        joined = re.sub(r"\s+", " ", "".join(block_text_parts)).strip()
        if _TABLE_CAPTION_RE.match(joined):
            has_table = True
    return (math_spans >= 4 or math_chars >= 5), has_table


def _sort_blocks_column_aware(blocks: list[tuple], page_width: float) -> list[tuple]:
    """Order blocks respecting full-width bands and two-column regions."""
    if not blocks:
        return []

    def is_full_width(b: tuple) -> bool:
        x0, _, x1, _ = b[:4]
        width = x1 - x0
        return width >= page_width * 0.54 or (x0 < page_width * 0.44 and x1 > page_width * 0.56)

    sorted_y = sorted(blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))
    result: list[tuple] = []
    band: list[tuple] = []

    def flush_band(items: list[tuple]) -> None:
        if not items:
            return
        mid = page_width * 0.5
        left = [b for b in items if (b[0] + b[2]) / 2.0 <= mid]
        right = [b for b in items if (b[0] + b[2]) / 2.0 > mid]
        if left and right:
            result.extend(sorted(left, key=lambda b: (b[1], b[0])))
            result.extend(sorted(right, key=lambda b: (b[1], b[0])))
        else:
            result.extend(sorted(items, key=lambda b: (b[1], b[0])))

    for b in sorted_y:
        if is_full_width(b):
            flush_band(band)
            band = []
            result.append(b)
        else:
            band.append(b)
    flush_band(band)
    return result


def _block_max_font_size(page_dict: dict, bbox: tuple[float, float, float, float]) -> tuple[float, bool]:
    bx0, by0, bx1, by1 = bbox
    max_size = 0.0
    has_bold = False
    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        x0, y0, x1, y1 = block["bbox"]
        if x1 < bx0 - 2 or x0 > bx1 + 2 or y1 < by0 - 2 or y0 > by1 + 2:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip():
                    max_size = max(max_size, float(span.get("size", 0.0)))
                    flags = int(span.get("flags", 0))
                    font = str(span.get("font", "")).lower()
                    if (flags & 16) or "bold" in font or "bx" in font:
                        has_bold = True
    return max_size, has_bold


def _extract_page0_frontmatter(
    page: pymupdf.Page,
    page_dict: dict,
    body_size: float,
) -> tuple[str, str | None, set[int]]:
    """Extract multi-line title and author/affiliation blocks from page 1, returning block indices to skip."""
    h = page.rect.height
    raw_blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if not raw_blocks:
        return "", None, set()

    sized: list[tuple[int, tuple, float, str]] = []
    for idx, b in enumerate(raw_blocks):
        text = _clean_text(b[4]).strip()
        if re.fullmatch(r"\d{1,4}", text) and (b[1] < h * 0.08 or b[3] > h * 0.92):
            continue
        msize, _ = _block_max_font_size(page_dict, b[:4])
        sized.append((idx, b, msize, text))

    if not sized:
        return "", None, set()

    # Find title font size in top half of page 1
    top_candidates = [item for item in sized if item[1][1] < h * 0.55 and len(item[3]) >= 6]
    if not top_candidates:
        return "", None, set()
    max_size = max(item[2] for item in top_candidates)
    if max_size < body_size * 1.18:
        return "", None, set()

    title_items = [
        item for item in top_candidates
        if item[2] >= max_size * 0.96 and len(item[3]) <= 240
    ]
    title_items.sort(key=lambda item: (item[1][1], item[1][0]))
    title_parts = [re.sub(r"\s*\n\s*", " ", item[3]).rstrip("*∗ ").strip() for item in title_items]
    title = re.sub(r"\s{2,}", " ", " ".join(title_parts)).strip()
    title_y1 = max(item[1][3] for item in title_items)
    skip_indices = {item[0] for item in title_items}

    # Find Abstract / Introduction start y0 to bound author/affiliation zone
    abstract_y0 = h * 0.55
    for _, b, _, text in sized:
        if b[1] > title_y1 and re.match(
            r"^(?:Abstract|1\.?\s+Introduction|Introduction)\b",
            text,
            re.IGNORECASE,
        ):
            abstract_y0 = min(abstract_y0, b[1])

    author_lines: list[str] = []
    for idx, b, msize, text in sized:
        if idx in skip_indices:
            continue
        if b[1] >= title_y1 - 2 and b[3] <= abstract_y0 + 2 and msize < max_size * 0.90:
            # Skip obvious CCS/copyright/date footers at page bottom
            if b[1] > h * 0.75:
                continue
            skip_indices.add(idx)
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                if _AFFIL_OR_EMAIL_RE.search(line):
                    continue
                cleaned = re.sub(r"[\d*∗†‡§]+(?=,|\s|$)", "", line).strip(" ,;")
                if cleaned and len(cleaned) <= 120:
                    author_lines.append(cleaned)

    author = ", ".join(dict.fromkeys(author_lines)) if author_lines else None
    if author and len(author) > 220:
        author = author[:217] + "..."
    return title, author, skip_indices


def _format_block_text(text: str, max_size: float, has_bold: bool, body_size: float) -> str:
    cleaned = _clean_text(text).strip()
    if not cleaned:
        return ""
    single_line = re.sub(r"\s*\n\s*", " ", cleaned).strip()
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]

    if len(lines) <= 2 and len(single_line) <= 120 and not single_line.endswith("."):
        if _ROMAN_HEADING_RE.match(single_line) and len(single_line.split()) <= 10:
            return f"## {single_line}"
        if _SUBSEC_LETTER_HEADING_RE.match(single_line) and len(single_line.split()) <= 10:
            return f"### {single_line}"
        if max_size >= body_size * 1.15 and len(single_line) >= 5 and any(c.isupper() for c in single_line):
            return f"## {single_line}"
        if (
            (_NUMBERED_HEADING_RE.match(single_line) or _NAMED_HEADING_RE.match(single_line))
            and (has_bold or max_size >= body_size * 0.98)
            and len(single_line.split()) <= 14
        ):
            level = "###" if "." in single_line.split()[0] else "##"
            return f"{level} {single_line}"

    joined = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", cleaned)
    joined = re.sub(r"(?<!\n)\n(?!\n)", " ", joined)
    joined = re.sub(r" {2,}", " ", joined)
    return joined.strip()


def split_page_blocks_into_sections(
    page_blocks: list[tuple[int, str]],
    *,
    max_chars: int = 6000,
    formula_pages: set[int] = frozenset(),
    table_pages: set[int] = frozenset(),
) -> list[PdfSection]:
    raw_groups: list[tuple[tuple[str, ...], list[tuple[int, str]]]] = []
    heading_stack: list[tuple[int, str]] = []
    current_path: tuple[str, ...] = ()
    current_items: list[tuple[int, str]] = []

    for page_num, block_text in page_blocks:
        m = re.match(r"^(#{2,4})\s+(.+)$", block_text)
        if m:
            if current_items:
                raw_groups.append((current_path, current_items))
            level = len(m.group(1))
            title = m.group(2).strip()
            heading_stack = [item for item in heading_stack if item[0] < level]
            heading_stack.append((level, title))
            current_path = tuple(item[1] for item in heading_stack)
            current_items = [(page_num, block_text)]
        else:
            current_items.append((page_num, block_text))

    if current_items:
        raw_groups.append((current_path, current_items))
    if not raw_groups:
        raw_groups = [((), page_blocks)]

    sections: list[PdfSection] = []
    for path, items in raw_groups:
        chunk: list[str] = []
        chunk_pages: list[int] = []
        chunk_len = 0
        for page_num, text in items:
            add_len = len(text) + 2
            if chunk and chunk_len + add_len > max_chars:
                joined = "\n\n".join(chunk).strip()
                if joined:
                    pset = tuple(dict.fromkeys(chunk_pages))
                    sections.append(
                        PdfSection(
                            len(sections),
                            path,
                            joined,
                            len(joined),
                            pages=pset,
                            has_formulas=any(p in formula_pages for p in pset),
                            has_tables=any(p in table_pages for p in pset),
                        )
                    )
                chunk = [text]
                chunk_pages = [page_num]
                chunk_len = add_len
            else:
                chunk.append(text)
                chunk_pages.append(page_num)
                chunk_len += add_len
        if chunk:
            joined = "\n\n".join(chunk).strip()
            if joined:
                pset = tuple(dict.fromkeys(chunk_pages))
                sections.append(
                    PdfSection(
                        len(sections),
                        path,
                        joined,
                        len(joined),
                        pages=pset,
                        has_formulas=any(p in formula_pages for p in pset),
                        has_tables=any(p in table_pages for p in pset),
                    )
                )
    return sections


def attach_figures_to_sections(
    sections: list[PdfSection], figures: list[dict]
) -> tuple[list[PdfSection], tuple[dict, ...]]:
    """Anchor extracted figure markdown references into matching sections near captions."""
    if not figures or not sections:
        return sections, ()

    sec_texts = [s.markdown for s in sections]
    anchored: list[dict] = []

    for fig in figures:
        fig_id = fig["id"]
        fig_page = int(fig["page"])
        caption = str(fig.get("caption") or fig_id).strip()
        filename = str(fig.get("filename") or f"{fig_id}.png")
        safe_alt = caption.replace("[", "\\[").replace("]", "\\]")
        html_cap = caption.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        img_md = f'![{safe_alt}]({filename})\n\n<p style="text-align: center"><em>{html_cap}</em></p>'

        target_idx = None
        # Prefer section on the same page that contains the caption prefix
        prefix = caption[:28]
        for idx, sec in enumerate(sections):
            if fig_page in sec.pages and prefix and prefix in sec_texts[idx]:
                target_idx = idx
                break
        if target_idx is None:
            for idx, sec in enumerate(sections):
                if fig_page in sec.pages:
                    target_idx = idx
                    break
        if target_idx is None:
            target_idx = len(sections) - 1

        sec_texts[target_idx] = sec_texts[target_idx] + f"\n\n{img_md}"
        anchored.append({**fig, "section_index": target_idx})

    updated = [
        PdfSection(
            index=s.index,
            heading_path=s.heading_path,
            markdown=sec_texts[i],
            chars=len(sec_texts[i]),
            pages=s.pages,
            has_formulas=s.has_formulas,
            has_tables=s.has_tables,
        )
        for i, s in enumerate(sections)
    ]
    return updated, tuple(anchored)


def extract_pdf(
    pdf_path: str | Path,
    *,
    max_chars: int = 6000,
    figures: list[dict] | None = None,
) -> ExtractedPdf:
    path = Path(pdf_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"PDF 文件不存在：{path}")

    doc = pymupdf.open(str(path))
    try:
        total_chars = sum(len(page.get_text("text").strip()) for page in doc)
        has_text_layer = total_chars >= 50
        image_count = sum(len(page.get_images()) for page in doc)
        drawing_count = sum(len(page.get_drawings()) for page in doc)

        meta_title = str(doc.metadata.get("title") or "").strip()
        meta_author = str(doc.metadata.get("author") or "").strip() or None
        if meta_title.lower() in {"untitled", ""}:
            meta_title = ""
        if meta_author and len(meta_author.split()) == 1 and meta_author.islower():
            # Reject single lowercase compile-machine usernames like "jol"
            meta_author = None

        repeated_hf = _find_repeated_headers_footers(doc)
        body_size = _body_font_size(doc)

        page_blocks: list[tuple[int, str]] = []
        formula_pages: list[int] = []
        table_pages: list[int] = []
        p0_title = ""
        p0_author: str | None = None

        for page_index, page in enumerate(doc):
            page_num = page_index + 1
            h = page.rect.height
            w = page.rect.width
            page_dict = page.get_text("dict")

            has_f, has_t = _page_has_formulas_and_tables(page, page_dict)
            if has_f:
                formula_pages.append(page_num)
            if has_t:
                table_pages.append(page_num)

            raw_blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
            skip_indices: set[int] = set()
            if page_index == 0:
                p0_title, p0_author, skip_indices = _extract_page0_frontmatter(
                    page, page_dict, body_size
                )

            filtered_blocks = [
                b for idx, b in enumerate(raw_blocks) if idx not in skip_indices
            ]
            ordered = _sort_blocks_column_aware(filtered_blocks, w)

            for b in ordered:
                x0, y0, x1, y1, raw_text = b[0], b[1], b[2], b[3], b[4]
                stripped = raw_text.strip()
                if re.fullmatch(r"\d{1,4}", stripped) and (y0 < h * 0.08 or y1 > h * 0.92):
                    continue
                if (y0 < h * 0.08 or y1 > h * 0.92) and _normalize_hf_key(stripped) in repeated_hf:
                    continue

                max_size, has_bold = _block_max_font_size(page_dict, (x0, y0, x1, y1))
                formatted = _format_block_text(raw_text, max_size, has_bold, body_size)
                if formatted:
                    page_blocks.append((page_num, formatted))

        title = p0_title or meta_title or path.stem
        author = p0_author or meta_author

        sections = split_page_blocks_into_sections(
            page_blocks,
            max_chars=max_chars,
            formula_pages=set(formula_pages),
            table_pages=set(table_pages),
        )
        anchored_figures: tuple[dict, ...] = ()
        if figures:
            sections, anchored_figures = attach_figures_to_sections(sections, figures)

        markdown = "\n\n".join(s.markdown for s in sections).strip()
        markdown = re.sub(r"\n{3,}", "\n\n", markdown)
        language = detect_pdf_language(markdown)

        return ExtractedPdf(
            path=str(path),
            title=title,
            author=author,
            pages=len(doc),
            language=language,
            markdown=markdown,
            sections=sections,
            has_text_layer=has_text_layer,
            image_count=image_count,
            drawing_count=drawing_count,
            formula_pages=tuple(formula_pages),
            table_pages=tuple(table_pages),
            figures=anchored_figures,
        )
    finally:
        doc.close()
