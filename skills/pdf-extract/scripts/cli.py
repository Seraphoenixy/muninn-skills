from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pdf2note import __version__  # noqa: E402
from pdf2note.backends import extract_with_backend  # noqa: E402
from pdf2note.bundle import bundle_payload, write_bundle  # noqa: E402
from pdf2note.extract_figures import (  # noqa: E402
    build_contact_sheet,
    extract_figures_from_manifest,
    survey_figures,
)
from pdf2note.render_pages import render_pdf_pages  # noqa: E402


def _cmd_extract(args: argparse.Namespace) -> int:
    fig_list: list[dict] = []
    extracted_figs: list[dict] = []
    if args.figures_dir:
        manifest = survey_figures(args.pdf)
        fig_dir = Path(args.figures_dir).expanduser().resolve()
        extracted_figs = extract_figures_from_manifest(
            args.pdf, manifest, fig_dir, fmt=args.figure_format
        )
        (fig_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        by_id = {item["id"]: item for item in extracted_figs}
        fig_list = [
            {"id": fid, "filename": by_id.get(fid, {}).get("filename", f"{fid}.png"), **entry}
            for fid, entry in manifest.get("figures", {}).items()
        ]

    pdf, used_backend = extract_with_backend(
        args.pdf,
        backend=args.backend,
        max_chars=args.max_chars,
        figures=fig_list or None,
    )
    out = Path(args.output).expanduser().resolve()
    write_bundle(out, bundle_payload(pdf))

    rendered_special: list[dict] = []
    if args.pages_dir:
        special = sorted(set(pdf.formula_pages) | set(pdf.table_pages))
        if special:
            spec = ",".join(str(p) for p in special)
            rendered_special = render_pdf_pages(args.pdf, args.pages_dir, pages=spec, dpi=150)

    print(
        json.dumps(
            {
                "path": pdf.path,
                "backend": used_backend,
                "title": pdf.title,
                "author": pdf.author,
                "pages": pdf.pages,
                "language": pdf.language,
                "has_text_layer": pdf.has_text_layer,
                "sections": len(pdf.sections),
                "chars": len(pdf.markdown),
                "images": pdf.image_count,
                "drawings": pdf.drawing_count,
                "formula_pages": list(pdf.formula_pages),
                "table_pages": list(pdf.table_pages),
                "extracted_figures": len(extracted_figs),
                "rendered_special_pages": len(rendered_special),
                "output": str(out),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_figures(args: argparse.Namespace) -> int:
    if args.manifest and Path(args.manifest).exists():
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    else:
        manifest = survey_figures(args.pdf)
        if args.manifest:
            m_path = Path(args.manifest).expanduser().resolve()
            m_path.parent.mkdir(parents=True, exist_ok=True)
            m_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    out_dir = Path(args.out).expanduser().resolve()
    only = {s.strip() for s in args.only.split(",") if s.strip()} if args.only else None
    results = extract_figures_from_manifest(
        args.pdf, manifest, out_dir, dpi=args.dpi, only=only, fmt=args.format
    )
    sheet_path = None
    if args.sheet and results:
        sheet_path = build_contact_sheet(out_dir, args.sheet, cols=args.cols)

    print(
        json.dumps(
            {
                "pdf": str(Path(args.pdf).resolve()),
                "figures": len(results),
                "out_dir": str(out_dir),
                "sheet": sheet_path,
                "items": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    results = render_pdf_pages(args.pdf, args.out, pages=args.pages, dpi=args.dpi)
    print(
        json.dumps(
            {
                "pdf": str(Path(args.pdf).resolve()),
                "rendered": len(results),
                "items": results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PDF 文本分段、图形提取与页面渲染工具")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("extract", help="抽取 PDF 文本与结构为分段包 JSON")
    p_ext.add_argument("pdf", help="PDF 文件路径")
    p_ext.add_argument("--output", required=True, help="分段包输出 JSON 路径")
    p_ext.add_argument("--figures-dir", help="可选：同时提取图表到该目录并嵌入分段")
    p_ext.add_argument(
        "--figure-format",
        choices=("png", "svg", "auto"),
        default="auto",
        help="图表导出格式：auto（矢量导出 SVG、位图导出 PNG）、png 或 svg",
    )
    p_ext.add_argument("--pages-dir", help="可选：自动渲染含公式或表格的页面 PNG 到该目录")
    p_ext.add_argument(
        "--backend",
        choices=("auto", "pymupdf", "marker", "mineru"),
        default="auto",
        help="版面与公式识别后端：auto（优先 marker/mineru，否则 pymupdf）",
    )
    p_ext.add_argument("--max-chars", type=int, default=6000, help="分段字符上限")

    p_fig = sub.add_parser("figures", help="侦察并提取 PDF 中的位图与矢量图表")
    p_fig.add_argument("pdf", help="PDF 文件路径")
    p_fig.add_argument("--out", required=True, help="图表 PNG 输出目录")
    p_fig.add_argument("--manifest", help="manifest JSON 路径（存在则读取，否则写入）")
    p_fig.add_argument("--sheet", help="可选：输出联系表 PDF 路径")
    p_fig.add_argument("--cols", type=int, default=3, help="联系表每行列数")
    p_fig.add_argument("--dpi", type=int, default=300, help="矢量图渲染 DPI")
    p_fig.add_argument(
        "--format",
        choices=("png", "svg", "auto"),
        default="auto",
        help="导出格式：auto（矢量导出 SVG、位图导出 PNG）、png 或 svg",
    )
    p_fig.add_argument("--only", help="仅提取指定图 ID，逗号分隔（如 figure-1,figure-2）")

    p_ren = sub.add_parser("render", help="将指定 PDF 页面渲染为 PNG 供目视核对公式/表格")
    p_ren.add_argument("pdf", help="PDF 文件路径")
    p_ren.add_argument("--out", required=True, help="页面 PNG 输出目录")
    p_ren.add_argument("--pages", help="页码范围（如 1,3-5）")
    p_ren.add_argument("--dpi", type=int, default=150, help="渲染 DPI")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "extract":
            return _cmd_extract(args)
        if args.command == "figures":
            return _cmd_figures(args)
        if args.command == "render":
            return _cmd_render(args)
        return 2
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
