from __future__ import annotations

from pathlib import Path

import pymupdf


def parse_page_ranges(spec: str | None, total_pages: int) -> list[int]:
    if not spec:
        return list(range(1, total_pages + 1))
    pages: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start = max(1, int(start_s))
            end = min(total_pages, int(end_s))
            pages.extend(range(start, end + 1))
        else:
            p = int(part)
            if 1 <= p <= total_pages:
                pages.append(p)
    seen: set[int] = set()
    return [p for p in pages if not (p in seen or seen.add(p))]


def render_pdf_pages(
    pdf_path: str | Path,
    out_dir: str | Path,
    *,
    pages: str | None = None,
    dpi: int = 150,
) -> list[dict]:
    path = Path(pdf_path).expanduser().resolve()
    target = Path(out_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(path))
    rendered: list[dict] = []
    try:
        for page_num in parse_page_ranges(pages, len(doc)):
            page = doc[page_num - 1]
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            out_file = target / f"page-{page_num:03d}.png"
            pix.save(str(out_file))
            rendered.append(
                {
                    "page": page_num,
                    "file": str(out_file),
                    "size": [pix.width, pix.height],
                }
            )
        return rendered
    finally:
        doc.close()
