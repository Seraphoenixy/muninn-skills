from __future__ import annotations

import io
import json
import math
import re
from pathlib import Path

import pymupdf
from PIL import Image

DEFAULT_CAPTION_RE = (
    r"^(?:Fig\.?|Figure|FIG\.?|Table|TABLE|图|表)\s+(\d+[a-z]?)(?:[:.\s]|$)"
)
_MONO_FONT_RE = re.compile(
    r"(?:courier|consolas|monaco|menlo|mono|cmtt|txtt|nimbusmon|inconsolata|fira|sourcecode)",
    re.IGNORECASE,
)
PROSE_REF_RE = re.compile(
    r"^(?:Fig\.?|Figure|FIG\.?|Table|TABLE)\s+\d+[a-z]?\s+"
    r"(?:shows?|illustrates?|presents?|depicts?|summarizes?|lists?|gives?|compares?|demonstrates?|"
    r"is|are|was|were|has|have|can|will|may|in|on|and)\b",
    re.IGNORECASE,
)


def _num_key(label: str) -> tuple[int, str]:
    m = re.match(r"(\d+)([a-z]?)", str(label))
    return (int(m.group(1)) if m else 10**6, m.group(2) if m else "")


def _is_link_border(rect: pymupdf.Rect, text_boxes: list[tuple[pymupdf.Rect, str]]) -> bool:
    if rect.width > 65 or rect.height > 24:
        return False
    for t_rect, text in text_boxes:
        if rect.intersects(t_rect):
            if re.search(r"\b(?:Section|Figure|Fig\.?|Table|Appendix|Eq\.?)\s+\d", text, re.I):
                return True
            if len(text) > 120:
                return True
    return False


def _page_text_boxes(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, str]]:
    """Return tight union rects of non-empty text lines per block, avoiding phantom line-gap padding."""
    boxes: list[tuple[pymupdf.Rect, str]] = []
    info = page.get_text("dict")
    for block in info.get("blocks", []):
        if block.get("type") != 0:
            continue
        line_texts: list[str] = []
        rect: pymupdf.Rect | None = None
        for line in block.get("lines", []):
            txt = "".join(str(span.get("text", "")) for span in line.get("spans", []))
            if not txt.strip():
                continue
            line_texts.append(txt.strip())
            lr = pymupdf.Rect(line["bbox"])
            rect = lr if rect is None else (rect | lr)
        if rect is not None and line_texts:
            boxes.append((rect, "\n".join(line_texts)))
    return boxes


def _find_captions(
    page: pymupdf.Page,
    caption_re: re.Pattern[str],
    text_boxes: list[tuple[pymupdf.Rect, str]] | None = None,
) -> list[dict]:
    found: list[dict] = []
    for rect, raw_text in (text_boxes if text_boxes is not None else _page_text_boxes(page)):
        text = re.sub(r"\s+", " ", raw_text).strip()
        if not text:
            continue
        m = caption_re.match(text)
        if not m:
            continue
        if PROSE_REF_RE.match(text):
            continue
        kind = "table" if text.lower().startswith(("table", "表")) else "figure"
        found.append(
            {
                "kind": kind,
                "num": m.group(1),
                "id": f"{kind}-{m.group(1)}",
                "bbox": [round(float(v), 2) for v in (rect.x0, rect.y0, rect.x1, rect.y1)],
                "caption": text[:200],
            }
        )
    found.sort(key=lambda item: item["bbox"][1])
    return found


def _page_image_blocks(page: pymupdf.Page) -> list[dict]:
    items: list[dict] = []
    info = page.get_text("dict")
    for block in info.get("blocks", []):
        if block.get("type") != 1:
            continue
        bbox = [round(float(v), 2) for v in block["bbox"]]
        if bbox[2] - bbox[0] < 20 or bbox[3] - bbox[1] < 20:
            continue
        items.append({"bbox": bbox, "xref": block.get("xref")})
    return items


def _page_mono_code_blocks(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Return bounding rects of contiguous monospace (e.g. Courier) code-figure blocks."""
    rects: list[pymupdf.Rect] = []
    info = page.get_text("dict")
    for block in info.get("blocks", []):
        if block.get("type") != 0:
            continue
        mono_chars = 0
        total_chars = 0
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = re.sub(r"\s+", "", span.get("text", ""))
                if not text:
                    continue
                total_chars += len(text)
                if _MONO_FONT_RE.search(str(span.get("font", ""))):
                    mono_chars += len(text)
        if total_chars >= 4 and mono_chars / total_chars >= 0.70:
            r = pymupdf.Rect(block["bbox"])
            if r.width >= 16 and r.height >= 9:
                rects.append(r)
    return rects


def _same_column_band(a: pymupdf.Rect, b: pymupdf.Rect, page_mid: float) -> bool:
    a_left = a.x1 <= page_mid + 12
    a_right = a.x0 >= page_mid - 12
    b_left = b.x1 <= page_mid + 12
    b_right = b.x0 >= page_mid - 12
    return not ((a_left and b_right) or (a_right and b_left))


def _crosses_caption_barrier(
    a: pymupdf.Rect,
    b: pymupdf.Rect,
    caption_rects: list[pymupdf.Rect],
    page_mid: float,
) -> bool:
    if not caption_rects:
        return False
    upper_y1 = min(a.y1, b.y1)
    lower_y0 = max(a.y0, b.y0)
    if lower_y0 <= upper_y1:
        return False
    for cap_r in caption_rects:
        if cap_r.y0 >= upper_y1 - 2 and cap_r.y1 <= lower_y0 + 2:
            if _same_column_band(a, cap_r, page_mid) and _same_column_band(b, cap_r, page_mid):
                return True
    return False


def _upper_caption_floor(cap_rect: pymupdf.Rect, captions: list[dict], page_mid: float) -> float:
    floor_y = 0.0
    for other in captions:
        other_rect = pymupdf.Rect(other["bbox"])
        if other_rect == cap_rect:
            continue
        if other_rect.y1 <= cap_rect.y0 + 2 and _same_column_band(cap_rect, other_rect, page_mid):
            floor_y = max(floor_y, float(other_rect.y1))
    return floor_y


def _can_merge_cluster(
    a: pymupdf.Rect,
    a_mono: bool,
    b: pymupdf.Rect,
    b_mono: bool,
    page_mid: float,
    caption_rects: list[pymupdf.Rect] | None = None,
) -> bool:
    a_left = a.x1 <= page_mid + 4
    a_right = a.x0 >= page_mid - 4
    b_left = b.x1 <= page_mid + 4
    b_right = b.x0 >= page_mid - 4
    if (a_left and b_right) or (a_right and b_left):
        return False
    if caption_rects and _crosses_caption_barrier(a, b, caption_rects, page_mid):
        return False
    y_overlap = min(a.y1, b.y1) - max(a.y0, b.y0) > -16
    x_pad = 55 if (y_overlap and (a_mono or b_mono)) else (10 if y_overlap else 16)
    expanded = pymupdf.Rect(a.x0 - x_pad, a.y0 - 30, a.x1 + x_pad, a.y1 + 30)
    return expanded.intersects(b)


def _is_prose_text_block(rect: pymupdf.Rect, text: str, fig_rect: pymupdf.Rect) -> bool:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return True
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(normalized) >= 80 and len(lines) >= 2 and rect.width >= 150:
        return True
    if rect.y0 < fig_rect.y0 - 2 and normalized.endswith((".", ",", ";", ":")) and (len(normalized) >= 20 or rect.width >= 100):
        return True
    return False


def _page_drawing_clusters(
    page: pymupdf.Page,
    image_rects: list[pymupdf.Rect],
    text_boxes: list[tuple[pymupdf.Rect, str]],
    caption_rects: list[pymupdf.Rect] | None = None,
) -> list[pymupdf.Rect]:
    items: list[tuple[pymupdf.Rect, bool]] = [(r, True) for r in _page_mono_code_blocks(page)]
    page_area = page.rect.width * page.rect.height
    for d in page.get_drawings():
        r = pymupdf.Rect(d["rect"])
        if r.x1 < r.x0 or r.y1 < r.y0:
            continue
        # Skip isolated thin horizontal rules (e.g. equation fraction bars / footnote rules)
        if d.get("type") == "f" and r.height <= 1.5 and r.width < 80 and len(d.get("items", [])) <= 1:
            continue
        if r.width < 1.0:
            r.x1 = r.x0 + 1.0
        if r.height < 1.0:
            r.y1 = r.y0 + 1.0
        if r.width * r.height > page_area * 0.85:
            continue
        if any(abs(r.x0 - ir.x0) < 3 and abs(r.y0 - ir.y0) < 3 and abs(r.x1 - ir.x1) < 3 and abs(r.y1 - ir.y1) < 3 for ir in image_rects):
            continue
        if _is_link_border(r, text_boxes):
            continue
        items.append((r, False))

    if not items:
        return []

    page_mid = page.rect.width * 0.5
    # Merge nearby drawing/code rectangles into figure clusters without crossing the column gutter.
    # Allow wider horizontal gap (55pt) only when vertically overlapping with a monospace code block.
    clusters: list[tuple[pymupdf.Rect, bool]] = []
    for r, r_mono in sorted(items, key=lambda item: (item[0].y0, item[0].x0)):
        merged = False
        for i, (c, c_mono) in enumerate(clusters):
            if _can_merge_cluster(c, c_mono, r, r_mono, page_mid, caption_rects):
                clusters[i] = (c | r, c_mono or r_mono)
                merged = True
                break
        if not merged:
            clusters.append((r, r_mono))

    # Second pass merge in case bridge rects appeared later
    changed = True
    while changed:
        changed = False
        out: list[tuple[pymupdf.Rect, bool]] = []
        for c, c_mono in clusters:
            merged = False
            for i, (existing, ex_mono) in enumerate(out):
                if _can_merge_cluster(existing, ex_mono, c, c_mono, page_mid, caption_rects):
                    out[i] = (existing | c, ex_mono or c_mono)
                    merged = True
                    changed = True
                    break
            if not merged:
                out.append((c, c_mono))
        clusters = out

    return [c for c, _ in clusters if c.width >= 50 and c.height >= 24]


def survey_figures(
    pdf_path: str | Path,
    *,
    caption_pattern: str = DEFAULT_CAPTION_RE,
) -> dict:
    path = Path(pdf_path).expanduser().resolve()
    caption_re = re.compile(caption_pattern)
    doc = pymupdf.open(str(path))
    entries: dict[str, dict] = {}
    try:
        for page_idx, page in enumerate(doc):
            page_num = page_idx + 1
            text_boxes = _page_text_boxes(page)
            captions = _find_captions(page, caption_re, text_boxes)
            if not captions:
                continue
            img_blocks = _page_image_blocks(page)
            img_rects = [pymupdf.Rect(ib["bbox"]) for ib in img_blocks]
            caption_rects = [pymupdf.Rect(c["bbox"]) for c in captions]
            draw_clusters = _page_drawing_clusters(page, img_rects, text_boxes, caption_rects)
            page_mid = page.rect.width * 0.5

            for cap in captions:
                if cap["kind"] != "figure":
                    continue
                cap_rect = pymupdf.Rect(cap["bbox"])
                key = cap["id"]
                if key in entries:
                    continue

                # Prefer bitmap or vector cluster immediately above caption (bounded by any earlier caption in the same column)
                best_rect: pymupdf.Rect | None = None
                fig_class = "fallback"
                xrefs: list[int] = []
                min_y = _upper_caption_floor(cap_rect, captions, page_mid)
                cap_left = cap_rect.x1 <= page_mid + 12
                cap_right = cap_rect.x0 >= page_mid - 12

                matching_imgs = [
                    ib for ib in img_blocks
                    if ib["bbox"][3] <= cap_rect.y0 + 10
                    and ib["bbox"][1] >= max(min_y - 2.0, cap_rect.y0 - 450)
                    and not (cap_left and (ib["bbox"][0] + ib["bbox"][2]) * 0.5 > page_mid + 12)
                    and not (cap_right and (ib["bbox"][0] + ib["bbox"][2]) * 0.5 < page_mid - 12)
                ]
                if matching_imgs:
                    union = pymupdf.Rect(matching_imgs[0]["bbox"])
                    for ib in matching_imgs[1:]:
                        union |= pymupdf.Rect(ib["bbox"])
                    best_rect = union
                    fig_class = "bitmap"
                    xrefs = [int(ib["xref"]) for ib in matching_imgs if ib.get("xref")]
                else:
                    above_clusters = [
                        c for c in draw_clusters
                        if c.y1 <= cap_rect.y0 + 12
                        and c.y0 >= max(min_y - 2.0, cap_rect.y0 - 480)
                        and not (c.x1 < cap_rect.x0 - 10 or c.x0 > cap_rect.x1 + 10)
                        and not (cap_left and (c.x0 + c.x1) * 0.5 > page_mid + 12)
                        and not (cap_right and (c.x0 + c.x1) * 0.5 < page_mid - 12)
                    ]
                    if above_clusters:
                        # Pick closest cluster above caption
                        above_clusters.sort(key=lambda c: cap_rect.y0 - c.y1)
                        best_rect = above_clusters[0]
                        fig_class = "vector"
                        # Expand only for text labels tightly inside/adjacent to the vector figure
                        for t_rect, t_text in text_boxes:
                            if t_rect == cap_rect:
                                continue
                            if _is_prose_text_block(t_rect, t_text, best_rect):
                                continue
                            expanded = pymupdf.Rect(
                                best_rect.x0 - 6,
                                best_rect.y0 - 4,
                                best_rect.x1 + 6,
                                min(cap_rect.y0 - 2, best_rect.y1 + 10),
                            )
                            if expanded.intersects(t_rect) and t_rect.y1 <= cap_rect.y0 - 1:
                                best_rect |= t_rect

                if best_rect is None:
                    # No bitmap or vector cluster found (e.g. text/code-listing figure); skip image crop
                    continue

                # Tight crop around figure bounds; avoid extra left/top/right whitespace
                region = [
                    round(max(0.0, best_rect.x0 - 0.5), 2),
                    round(max(0.0, best_rect.y0 - 0.5), 2),
                    round(min(page.rect.width, best_rect.x1 + 0.5), 2),
                    round(min(cap_rect.y0 - 1, best_rect.y1 + 1.0), 2),
                ]
                if region[3] <= region[1] + 10:
                    region[1] = round(max(0.0, region[3] - 180), 2)

                entries[key] = {
                    "page": page_num,
                    "class": fig_class,
                    "region": region,
                    "xrefs": xrefs,
                    "caption": cap["caption"],
                }

        ordered = dict(sorted(entries.items(), key=lambda kv: _num_key(kv[0].replace("figure-", ""))))
        return {
            "pdf": str(path),
            "pages": len(doc),
            "figures": ordered,
        }
    finally:
        doc.close()


def _extract_native_bitmap(doc: pymupdf.Document, xref: int) -> Image.Image | None:
    info = doc.extract_image(xref)
    if not info or not info.get("image"):
        return None
    img = Image.open(io.BytesIO(info["image"]))
    smask = info.get("smask") or 0
    if smask:
        mask_info = doc.extract_image(int(smask))
        if mask_info and mask_info.get("image"):
            alpha = Image.open(io.BytesIO(mask_info["image"])).convert("L").resize(img.size)
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img.convert("RGB"), mask=alpha)
            return bg
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        return bg
    return img.convert("RGB")


def _export_clipped_svg(
    doc: pymupdf.Document,
    page_idx: int,
    clip: pymupdf.Rect,
    out_file: Path,
    *,
    target_min_width: float = 560.0,
    target_max_width: float = 760.0,
) -> None:
    tmp_doc = pymupdf.open()
    try:
        tmp_page = tmp_doc.new_page(width=clip.width, height=clip.height)
        tmp_page.show_pdf_page(tmp_page.rect, doc, page_idx, clip=clip)
        svg_text = tmp_page.get_svg_image(text_as_path=True)
        scale = max(2.2, target_min_width / max(clip.width, 1.0))
        out_w = min(target_max_width, round(clip.width * scale, 2))
        out_h = round(clip.height * (out_w / max(clip.width, 1.0)), 2)
        svg_text = re.sub(
            r'(<svg\b[^>]*?)\bwidth="[^"]*"',
            rf'\1width="{out_w}"',
            svg_text,
            count=1,
        )
        svg_text = re.sub(
            r'(<svg\b[^>]*?)\bheight="[^"]*"',
            rf'\1height="{out_h}"',
            svg_text,
            count=1,
        )
        out_file.write_text(svg_text, encoding="utf-8")
    finally:
        tmp_doc.close()


def extract_figures_from_manifest(
    pdf_path: str | Path,
    manifest: dict,
    out_dir: str | Path,
    *,
    dpi: int = 300,
    only: set[str] | None = None,
    fmt: str = "png",
) -> list[dict]:
    path = Path(pdf_path).expanduser().resolve()
    target_dir = Path(out_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(path))
    outputs: list[dict] = []
    try:
        for fig_id, entry in manifest.get("figures", {}).items():
            if only and fig_id not in only:
                continue
            page_idx = int(entry["page"]) - 1
            page = doc[page_idx]
            fig_class = entry.get("class")

            use_svg = (fmt == "svg" and fig_class != "bitmap") or (
                fmt == "auto" and fig_class == "vector"
            )
            if use_svg:
                out_file = target_dir / f"{fig_id}.svg"
                clip = pymupdf.Rect(entry["region"])
                _export_clipped_svg(doc, page_idx, clip, out_file)
                outputs.append(
                    {
                        "id": fig_id,
                        "filename": out_file.name,
                        "file": str(out_file),
                        "size": [round(clip.width, 1), round(clip.height, 1)],
                        "mode": "vector-svg",
                    }
                )
                continue

            out_file = target_dir / f"{fig_id}.png"
            if fig_class == "bitmap" and len(entry.get("xrefs") or []) == 1:
                native = _extract_native_bitmap(doc, int(entry["xrefs"][0]))
                if native is not None:
                    native.save(out_file, format="PNG")
                    outputs.append(
                        {
                            "id": fig_id,
                            "filename": out_file.name,
                            "file": str(out_file),
                            "size": list(native.size),
                            "mode": "native-bitmap",
                        }
                    )
                    continue

            clip = pymupdf.Rect(entry["region"])
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            pix.save(str(out_file))
            outputs.append(
                {
                    "id": fig_id,
                    "filename": out_file.name,
                    "file": str(out_file),
                    "size": [pix.width, pix.height],
                    "mode": f"clip-{dpi}dpi",
                }
            )
        return outputs
    finally:
        doc.close()


def build_contact_sheet(image_dir: str | Path, out_pdf: str | Path, *, cols: int = 3) -> str:
    src_dir = Path(image_dir).expanduser().resolve()
    images = sorted(src_dir.glob("*.png"))
    if not images:
        raise FileNotFoundError(f"目录中无 PNG 图片：{src_dir}")

    out = pymupdf.open()
    page_w, page_h = 595.0, 842.0
    margin = 24.0
    cell_w = (page_w - margin * (cols + 1)) / cols
    cell_h = 220.0
    rows_per_page = max(1, int((page_h - margin) // (cell_h + margin)))
    per_page = cols * rows_per_page

    for idx, img_path in enumerate(images):
        if idx % per_page == 0:
            page = out.new_page(width=page_w, height=page_h)
        slot = idx % per_page
        r = slot // cols
        c = slot % cols
        x0 = margin + c * (cell_w + margin)
        y0 = margin + r * (cell_h + margin)
        rect = pymupdf.Rect(x0, y0 + 16, x0 + cell_w, y0 + cell_h)
        page.insert_text((x0, y0 + 12), img_path.name, fontsize=9, color=(0.8, 0.1, 0.1))
        page.insert_image(rect, filename=str(img_path), keep_proportion=True)
        page.draw_rect(rect, color=(0.85, 0.2, 0.2), width=0.6)

    dest = Path(out_pdf).expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.save(str(dest))
    out.close()
    return str(dest)
