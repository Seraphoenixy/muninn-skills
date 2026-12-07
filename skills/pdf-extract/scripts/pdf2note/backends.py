from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .extract_text import (
    ExtractedPdf,
    PdfSection,
    attach_figures_to_sections,
    detect_pdf_language,
    extract_pdf,
    split_page_blocks_into_sections,
)


def detect_available_backend() -> str:
    if shutil.which("marker_single"):
        return "marker"
    if shutil.which("mineru") or shutil.which("magic-pdf"):
        return "mineru"
    return "pymupdf"


def _markdown_to_sections(markdown: str, *, max_chars: int) -> list[PdfSection]:
    blocks = [(1, block.strip()) for block in markdown.split("\n\n") if block.strip()]
    return split_page_blocks_into_sections(blocks, max_chars=max_chars)


def _run_marker(pdf_path: Path, *, max_chars: int, figures: list[dict] | None) -> ExtractedPdf:
    exe = shutil.which("marker_single")
    if not exe:
        raise RuntimeError("未找到 marker_single，请先安装：pip install marker-pdf")
    base = extract_pdf(pdf_path, max_chars=max_chars)
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        proc = subprocess.run(
            [exe, str(pdf_path), "--output_dir", str(out_dir), "--output_format", "markdown"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=600,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"marker_single 执行失败：{proc.stderr.strip() or proc.stdout.strip()}")
        md_files = list(out_dir.rglob("*.md"))
        if not md_files:
            raise RuntimeError("marker_single 未生成 Markdown 文件")
        md_text = md_files[0].read_text(encoding="utf-8", errors="replace").strip()

    sections = _markdown_to_sections(md_text, max_chars=max_chars)
    anchored: tuple[dict, ...] = ()
    if figures:
        sections, anchored = attach_figures_to_sections(sections, figures)
    final_md = "\n\n".join(s.markdown for s in sections).strip()
    return ExtractedPdf(
        path=base.path,
        title=base.title,
        author=base.author,
        pages=base.pages,
        language=detect_pdf_language(final_md),
        markdown=final_md,
        sections=sections,
        has_text_layer=True,
        image_count=base.image_count,
        drawing_count=base.drawing_count,
        formula_pages=base.formula_pages,
        table_pages=base.table_pages,
        figures=anchored,
    )


def _run_mineru(pdf_path: Path, *, max_chars: int, figures: list[dict] | None) -> ExtractedPdf:
    exe = shutil.which("mineru") or shutil.which("magic-pdf")
    if not exe:
        raise RuntimeError("未找到 mineru / magic-pdf，请先安装 MinerU（magic-pdf）")
    base = extract_pdf(pdf_path, max_chars=max_chars)
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        proc = subprocess.run(
            [exe, "-p", str(pdf_path), "-o", str(out_dir)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=600,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"{Path(exe).name} 执行失败：{proc.stderr.strip() or proc.stdout.strip()}")
        md_files = list(out_dir.rglob("*.md"))
        if not md_files:
            raise RuntimeError(f"{Path(exe).name} 未生成 Markdown 文件")
        md_text = md_files[0].read_text(encoding="utf-8", errors="replace").strip()

    sections = _markdown_to_sections(md_text, max_chars=max_chars)
    anchored: tuple[dict, ...] = ()
    if figures:
        sections, anchored = attach_figures_to_sections(sections, figures)
    final_md = "\n\n".join(s.markdown for s in sections).strip()
    return ExtractedPdf(
        path=base.path,
        title=base.title,
        author=base.author,
        pages=base.pages,
        language=detect_pdf_language(final_md),
        markdown=final_md,
        sections=sections,
        has_text_layer=True,
        image_count=base.image_count,
        drawing_count=base.drawing_count,
        formula_pages=base.formula_pages,
        table_pages=base.table_pages,
        figures=anchored,
    )


def extract_with_backend(
    pdf_path: str | Path,
    *,
    backend: str = "auto",
    max_chars: int = 6000,
    figures: list[dict] | None = None,
) -> tuple[ExtractedPdf, str]:
    chosen = detect_available_backend() if backend == "auto" else backend
    path = Path(pdf_path).expanduser().resolve()
    if chosen == "marker":
        return _run_marker(path, max_chars=max_chars, figures=figures), "marker"
    if chosen == "mineru":
        return _run_mineru(path, max_chars=max_chars, figures=figures), "mineru"
    if chosen == "pymupdf":
        return extract_pdf(path, max_chars=max_chars, figures=figures), "pymupdf"
    raise ValueError(f"不支持的后端：{backend}")
