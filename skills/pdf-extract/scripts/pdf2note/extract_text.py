from __future__ import annotations

import contextlib
import io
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
    r"^(?:\d+(?:\.\d+){0,3}\.?|[A-Z]\.\d+(?:\.\d+)*\.?)\s+\S+"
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
_TOC_HEADING_RE = re.compile(
    r"^(?:Table\s+of\s+Contents|Contents|List\s+of\s+Figures|List\s+of\s+Tables|目录|插图清单|表格清单)$",
    re.IGNORECASE,
)
_TOC_DOT_LEADER_RE = re.compile(r"(?:\.{4,}|…{2,})\s*\d*\s*$")
_TOC_HEADER_MARKER_RE = re.compile(r"--\s*TOC\b", re.IGNORECASE)
_PROSE_START_RE = re.compile(
    r"^(?:Abstract|Introduction|Preface|Foreword|1\.?\s+(?:Scope|Introduction)|P\.1\b|1\.1\b)",
    re.IGNORECASE,
)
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
            if y0 < h * 0.10 or y1 > h * 0.89:
                key = _normalize_hf_key(text)
                if len(key) <= 220:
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

    if len(lines) <= 2 and len(single_line) <= 140 and _TABLE_CAPTION_RE.match(single_line):
        html_cap = single_line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return f'<p style="text-align: center"><em>{html_cap}</em></p>'

    if (
        len(lines) <= 2
        and len(single_line) <= 120
        and not single_line.endswith((".", ":", ";"))
        and not re.search(r"\[[A-Z]+-\d+\]$", single_line)
    ):
        if (
            (_NUMBERED_HEADING_RE.match(single_line) or _NAMED_HEADING_RE.match(single_line))
            and (has_bold or max_size >= body_size * 1.12)
            and len(single_line.split()) <= 14
        ):
            if _NUMBERED_HEADING_RE.match(single_line):
                depth = len(single_line.split()[0].rstrip(".").split("."))
                level = "##" if depth == 1 else ("###" if depth == 2 else "####")
            else:
                level = "##"
            return f"{level} {single_line}"
        if _ROMAN_HEADING_RE.match(single_line) and len(single_line.split()) <= 10:
            return f"## {single_line}"
        if _SUBSEC_LETTER_HEADING_RE.match(single_line) and len(single_line.split()) <= 10:
            return f"### {single_line}"
        if max_size >= body_size * 1.15 and len(single_line) >= 5 and any(c.isupper() for c in single_line):
            return f"## {single_line}"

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


def _is_toc_page(page: pymupdf.Page) -> bool:
    """Return True if the page is a Table of Contents, List of Figures, or List of Tables."""
    h = page.rect.height
    raw_blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if not raw_blocks:
        return False

    has_toc_heading = False
    dot_leaders = 0
    for b in raw_blocks:
        y0, y1, text = b[1], b[3], _clean_text(b[4]).strip()
        if (y0 < h * 0.10 or y1 > h * 0.89) and _TOC_HEADER_MARKER_RE.search(text):
            return True
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if _TOC_HEADING_RE.match(s):
                has_toc_heading = True
            if _TOC_DOT_LEADER_RE.search(s):
                dot_leaders += 1

    if dot_leaders >= 3:
        return True
    if has_toc_heading and dot_leaders >= 1:
        return True
    if has_toc_heading:
        all_lines = [ln.strip() for b in raw_blocks for ln in b[4].splitlines() if ln.strip()]
        if len(all_lines) <= 25 and not any(len(ln) > 160 for ln in all_lines):
            return True
    return False


def _detect_skip_front_pages(doc: pymupdf.Document) -> set[int]:
    """Identify 0-based page indices for TOC/List-of-Figures/Cover pages to skip."""
    n = len(doc)
    if n < 3:
        return set()

    toc_pages: set[int] = set()
    scan_limit = min(n, 15)
    for i in range(scan_limit):
        if _is_toc_page(doc[i]):
            toc_pages.add(i)

    skip: set[int] = set(toc_pages)
    if toc_pages:
        first_toc = min(toc_pages)
        # Skip cover-only pages before the first TOC page if they lack prose sections
        for i in range(first_toc):
            blocks = [b for b in doc[i].get_text("blocks") if b[6] == 0 and b[4].strip()]
            texts = [_clean_text(b[4]).strip() for b in blocks]
            has_prose = any(len(t) >= 200 for t in texts)
            has_start = any(_PROSE_START_RE.match(t) for t in texts)
            if not has_prose and not has_start:
                skip.add(i)
    return skip


def _clean_cell(cell: str | None) -> str:
    if not cell:
        return ""
    cleaned = _clean_text(str(cell)).strip()
    cleaned = re.sub(r"([A-Za-z])-\n([a-z])", r"\1\2", cleaned)
    # Preserve list-item line breaks inside table cells as <br>
    cleaned = re.sub(r"\s*\n+\s*(?=(?:\d{1,2}\.|[a-z]\.|\(\d{1,2}\)|•|-)\s+\S)", "<br>", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.replace("|", "\\|")


def _normalize_table_rows(
    raw_rows: list[list[str | None]],
    keep_cols: list[int] | None = None,
) -> tuple[list[list[str]], list[int]]:
    cleaned = [[_clean_cell(c) for c in row] for row in raw_rows]
    cleaned = [row for row in cleaned if any(c for c in row)]
    if not cleaned:
        return [], []
    ncols = max(len(r) for r in cleaned)
    padded = [r + [""] * (ncols - len(r)) for r in cleaned]
    if keep_cols is None:
        keep_cols = [c for c in range(ncols) if any(row[c] for row in padded)]
    else:
        keep_cols = [c for c in keep_cols if c < ncols]
    if len(keep_cols) < 2:
        return [], []
    return [[row[c] for c in keep_cols] for row in padded], keep_cols


def _coalesce_sparse_header_cols(
    header: list[str], data_rows: list[list[str]]
) -> tuple[list[str], list[list[str]]]:
    """Merge adjacent columns when one holds only the header and its neighbor holds only data."""
    if not data_rows or len(header) < 2:
        return header, data_rows
    c = 0
    while c < len(header) - 1:
        left_h, right_h = header[c], header[c + 1]
        left_empty_data = all(not r[c] for r in data_rows)
        right_empty_data = all(not r[c + 1] for r in data_rows)
        if not left_h and right_h and right_empty_data:
            header = header[:c] + [right_h] + header[c + 2 :]
            data_rows = [r[:c] + [r[c]] + r[c + 2 :] for r in data_rows]
            continue
        if left_h and not right_h and left_empty_data:
            header = header[:c] + [left_h] + header[c + 2 :]
            data_rows = [r[:c] + [r[c + 1]] + r[c + 2 :] for r in data_rows]
            continue
        c += 1
    return header, data_rows


def _merge_multiline_header(rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    """Merge multi-row wrapped table headers (e.g. 'NPR' / '7150.2' / 'Section') into one row."""
    header = list(rows[0])
    rest = list(rows[1:])
    while rest:
        r_next = rest[0]
        empty_in_next = sum(1 for c in r_next if not c)
        if (
            empty_in_next >= 1
            and all(len(c) <= 35 for c in r_next)
            and not any(re.match(r"^\d+(?:\.\d+)?$", c) for c in r_next if c)
            and not any(re.match(r"^\d+\.\d+", c) for c in r_next if c)
        ):
            header = [
                f"{a} {b}".strip() if (a and b) else (a or b)
                for a, b in zip(header, r_next)
            ]
            rest = rest[1:]
        else:
            break
    return header, rest


def _rows_to_markdown(header: list[str], data_rows: list[list[str]]) -> str:
    if not header or not data_rows:
        return ""
    ncols = len(header)
    lines = [
        "| " + " | ".join(h or " " for h in header) + " |",
        "| " + " | ".join("---" for _ in range(ncols)) + " |",
    ]
    for row in data_rows:
        padded = (row + [""] * ncols)[:ncols]
        lines.append("| " + " | ".join(c or " " for c in padded) + " |")
    return "\n".join(lines)


def _extract_page_tables(
    page: pymupdf.Page,
) -> list[tuple[tuple[float, float, float, float], list[list[str | None]]]]:
    """Extract raw table cells and bounding boxes from a PDF page."""
    if not hasattr(page, "find_tables") or not page.get_drawings():
        return []
    h = page.rect.height
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            finder = page.find_tables(strategy="lines_strict")
    except Exception:
        return []
    results: list[tuple[tuple[float, float, float, float], list[list[str | None]]]] = []
    for tbl in finder.tables:
        bbox = tuple(float(v) for v in tbl.bbox)
        if bbox[3] < h * 0.08 or bbox[1] > h * 0.92:
            continue
        raw = tbl.extract()
        if raw and len(raw) >= 2:
            results.append((bbox, raw))
    results.sort(key=lambda item: (item[0][1], item[0][0]))
    return results


def _block_in_bboxes(
    block_bbox: tuple[float, float, float, float],
    table_bboxes: list[tuple[float, float, float, float]],
) -> bool:
    bx0, by0, bx1, by1 = block_bbox
    cx = (bx0 + bx1) * 0.5
    cy = (by0 + by1) * 0.5
    for tx0, ty0, tx1, ty1 in table_bboxes:
        if tx0 - 2 <= cx <= tx1 + 2 and ty0 - 2 <= cy <= ty1 + 2:
            return True
    return False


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
        skip_front = _detect_skip_front_pages(doc)

        page_blocks: list[tuple[int, str]] = []
        formula_pages: list[int] = []
        table_pages: list[int] = []
        p0_title = ""
        p0_author: str | None = None
        pending_table: dict | None = None

        def flush_pending_table() -> None:
            nonlocal pending_table
            if pending_table is None:
                return
            md_table = _rows_to_markdown(pending_table["header"], pending_table["rows"])
            if md_table:
                page_blocks.insert(
                    pending_table["insert_idx"],
                    (pending_table["start_page"], md_table),
                )
            pending_table = None

        def _is_split_row_continuation(prev_row: list[str], next_row: list[str]) -> bool:
            if not prev_row or not next_row or len(prev_row) != len(next_row):
                return False
            # First column (usually Section/ID/Area) is empty on the continuation row
            return not next_row[0] and any(c for c in next_row[1:])

        for page_index, page in enumerate(doc):
            page_num = page_index + 1
            h = page.rect.height
            w = page.rect.width
            page_dict = page.get_text("dict")

            raw_blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
            skip_indices: set[int] = set()
            if page_index == 0:
                p0_title, p0_author, skip_indices = _extract_page0_frontmatter(
                    page, page_dict, body_size
                )

            if page_index in skip_front:
                continue

            page_tables = _extract_page_tables(page)
            has_f, has_t = _page_has_formulas_and_tables(page, page_dict)
            if page_tables:
                has_t = True
            if has_f:
                formula_pages.append(page_num)
            if has_t:
                table_pages.append(page_num)

            table_bboxes = [bbox for bbox, _ in page_tables]
            filtered_blocks = [
                b
                for idx, b in enumerate(raw_blocks)
                if idx not in skip_indices and not _block_in_bboxes(b[:4], table_bboxes)
            ]
            ordered = _sort_blocks_column_aware(filtered_blocks, w)

            # Build text items in column-aware order
            text_items: list[tuple[float, str]] = []
            for b in ordered:
                x0, y0, x1, y1, raw_text = b[0], b[1], b[2], b[3], b[4]
                stripped = raw_text.strip()
                if re.fullmatch(r"\d{1,4}", stripped) and (y0 < h * 0.10 or y1 > h * 0.89):
                    continue
                if (y0 < h * 0.10 or y1 > h * 0.89) and (
                    _normalize_hf_key(stripped) in repeated_hf
                    or re.search(r"\bPage\s+\d+\s+of\s+\d+\b", stripped)
                ):
                    continue

                max_size, has_bold = _block_max_font_size(page_dict, (x0, y0, x1, y1))
                formatted = _format_block_text(raw_text, max_size, has_bold, body_size)
                if formatted:
                    text_items.append((y0, formatted))

            if not page_tables:
                flush_pending_table()
                for _, text in text_items:
                    page_blocks.append((page_num, text))
                continue

            # Interleave text items and tables while stitching cross-page continuations
            ti = 0
            for by0, text in text_items:
                while ti < len(page_tables) and page_tables[ti][0][1] <= by0:
                    bbox, raw_rows = page_tables[ti]
                    ti += 1
                    raw_ncols = max((len(r) for r in raw_rows), default=0)
                    is_cont = (
                        pending_table is not None
                        and pending_table["last_page"] == page_num - 1
                        and pending_table["raw_ncols"] == raw_ncols
                        and pending_table["keep_cols"] is not None
                        and bbox[1] < h * 0.22
                        and not any(ty < bbox[1] for ty, _ in text_items)
                    )
                    if is_cont and pending_table is not None:
                        rows, _ = _normalize_table_rows(
                            raw_rows, keep_cols=pending_table["keep_cols"]
                        )
                        if not rows:
                            continue
                        merged_h, rest = _merge_multiline_header(rows)
                        merged_h, rest = _coalesce_sparse_header_cols(merged_h, rest)
                        if [c.lower() for c in merged_h] == [
                            c.lower() for c in pending_table["header"]
                        ]:
                            data_rows = rest
                        elif [c.lower() for c in rows[0]] == [
                            c.lower() for c in pending_table["header"]
                        ]:
                            data_rows = rows[1:]
                        else:
                            if len(rows[0]) > len(pending_table["header"]):
                                rows = [
                                    [r[0] or r[1]] + r[2:] if len(r) >= 2 else r
                                    for r in rows
                                ]
                            data_rows = rows
                        if data_rows and _is_split_row_continuation(
                            pending_table["rows"][-1], data_rows[0]
                        ):
                            prev = pending_table["rows"][-1]
                            cont = data_rows[0]
                            pending_table["rows"][-1] = [
                                f"{a} {b}".strip() if (a and b) else (a or b)
                                for a, b in zip(prev, cont)
                            ]
                            data_rows = data_rows[1:]
                        pending_table["rows"].extend(data_rows)
                        pending_table["last_page"] = page_num
                    else:
                        flush_pending_table()
                        rows, keep_cols = _normalize_table_rows(raw_rows)
                        if not rows:
                            continue
                        header, data_rows = _merge_multiline_header(rows)
                        header, data_rows = _coalesce_sparse_header_cols(header, data_rows)
                        if data_rows:
                            pending_table = {
                                "header": header,
                                "rows": list(data_rows),
                                "raw_ncols": raw_ncols,
                                "keep_cols": keep_cols,
                                "start_page": page_num,
                                "last_page": page_num,
                                "insert_idx": len(page_blocks),
                            }
                flush_pending_table()
                page_blocks.append((page_num, text))

            while ti < len(page_tables):
                bbox, raw_rows = page_tables[ti]
                ti += 1
                raw_ncols = max((len(r) for r in raw_rows), default=0)
                is_cont = (
                    pending_table is not None
                    and pending_table["last_page"] == page_num - 1
                    and pending_table["raw_ncols"] == raw_ncols
                    and pending_table["keep_cols"] is not None
                    and bbox[1] < h * 0.22
                    and not any(ty < bbox[1] for ty, _ in text_items)
                )
                if is_cont and pending_table is not None:
                    rows, _ = _normalize_table_rows(
                        raw_rows, keep_cols=pending_table["keep_cols"]
                    )
                    if not rows:
                        continue
                    merged_h, rest = _merge_multiline_header(rows)
                    merged_h, rest = _coalesce_sparse_header_cols(merged_h, rest)
                    if [c.lower() for c in merged_h] == [
                        c.lower() for c in pending_table["header"]
                    ]:
                        data_rows = rest
                    elif [c.lower() for c in rows[0]] == [
                        c.lower() for c in pending_table["header"]
                    ]:
                        data_rows = rows[1:]
                    else:
                        if len(rows[0]) > len(pending_table["header"]):
                            rows = [
                                [r[0] or r[1]] + r[2:] if len(r) >= 2 else r
                                for r in rows
                            ]
                        data_rows = rows
                    if data_rows and _is_split_row_continuation(
                        pending_table["rows"][-1], data_rows[0]
                    ):
                        prev = pending_table["rows"][-1]
                        cont = data_rows[0]
                        pending_table["rows"][-1] = [
                            f"{a} {b}".strip() if (a and b) else (a or b)
                            for a, b in zip(prev, cont)
                        ]
                        data_rows = data_rows[1:]
                    pending_table["rows"].extend(data_rows)
                    pending_table["last_page"] = page_num
                else:
                    flush_pending_table()
                    rows, keep_cols = _normalize_table_rows(raw_rows)
                    if not rows:
                        continue
                    header, data_rows = _merge_multiline_header(rows)
                    header, data_rows = _coalesce_sparse_header_cols(header, data_rows)
                    if data_rows:
                        pending_table = {
                            "header": header,
                            "rows": list(data_rows),
                            "raw_ncols": raw_ncols,
                            "keep_cols": keep_cols,
                            "start_page": page_num,
                            "last_page": page_num,
                            "insert_idx": len(page_blocks),
                        }

        flush_pending_table()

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
