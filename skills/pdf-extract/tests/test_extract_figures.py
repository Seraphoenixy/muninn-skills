from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf

import _util  # noqa: F401
from pdf2note.extract_figures import (
    build_contact_sheet,
    extract_figures_from_manifest,
    survey_figures,
)


class ExtractFiguresTests(unittest.TestCase):
    def test_survey_extract_and_contact_sheet_for_vector_figure(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            pdf_path = tmp / "vec.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=600, height=800)
            # Draw vector boxes (e.g., flowchart)
            page.draw_rect(pymupdf.Rect(100, 120, 220, 180), color=(0, 0, 0), width=1.2)
            page.draw_rect(pymupdf.Rect(280, 120, 400, 180), color=(0, 0, 0), width=1.2)
            page.draw_line((220, 150), (280, 150), color=(0, 0, 0), width=1.2)
            page.insert_text((135, 155), "Stage A", fontsize=10)
            page.insert_text((315, 155), "Stage B", fontsize=10)
            page.insert_text((100, 205), "Fig. 1: Sample vector pipeline.", fontsize=10)
            # Prose mention that should not be treated as a caption
            page.insert_text((100, 260), "Figure 1 shows the pipeline stages.", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            manifest = survey_figures(pdf_path)
            self.assertIn("figure-1", manifest["figures"])
            self.assertEqual(manifest["figures"]["figure-1"]["class"], "vector")
            self.assertEqual(len(manifest["figures"]), 1)

            fig_dir = tmp / "figs"
            extracted = extract_figures_from_manifest(pdf_path, manifest, fig_dir, dpi=150, fmt="png")
            self.assertEqual(len(extracted), 1)
            self.assertTrue((fig_dir / "figure-1.png").exists())

            svg_dir = tmp / "figs-svg"
            extracted_svg = extract_figures_from_manifest(pdf_path, manifest, svg_dir, fmt="auto")
            self.assertEqual(len(extracted_svg), 1)
            svg_path = svg_dir / "figure-1.svg"
            self.assertTrue(svg_path.exists())
            self.assertIn("<svg", svg_path.read_text(encoding="utf-8"))

            sheet = build_contact_sheet(fig_dir, tmp / "contact.pdf", cols=2)
            self.assertTrue(Path(sheet).exists())

    def test_monospace_code_block_figure_is_captured(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "code_fig.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=600, height=800)
            page.insert_text((60, 120), "int check_data() {", fontsize=10, fontname="cour")
            page.insert_text((60, 134), "  if (data[i] < 0) return 0;", fontsize=10, fontname="cour")
            page.insert_text((60, 148), "  return 1;", fontsize=10, fontname="cour")
            page.insert_text((60, 162), "}", fontsize=10, fontname="cour")
            page.insert_text((60, 188), "Fig. 6: Caller and callee code example.", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            manifest = survey_figures(pdf_path)
            self.assertIn("figure-6", manifest["figures"])
            self.assertEqual(manifest["figures"]["figure-6"]["class"], "vector")

    def test_vector_figure_excludes_adjacent_prose_and_opposite_column(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "two_col.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=612, height=792)
            # Prose paragraph sitting 3pt above the left-column chart
            page.insert_textbox(
                pymupdf.Rect(72, 118, 290, 157),
                "This prose paragraph describes typical commercial real-time systems and sits immediately above the chart.",
                fontsize=10,
            )
            page.draw_rect(pymupdf.Rect(72, 160, 290, 260), color=(0, 0, 0), width=1.2)
            page.insert_text((72, 276), "Figure 1: Left column chart.", fontsize=10)

            # Right-column chart separated by a 15pt column gutter across page_mid=306
            page.draw_rect(pymupdf.Rect(315, 160, 540, 260), color=(0, 0, 0), width=1.2)
            page.insert_text((315, 292), "Figure 2: Right column chart.", fontsize=10)

            doc.save(str(pdf_path))
            doc.close()

            manifest = survey_figures(pdf_path)
            fig1 = manifest["figures"]["figure-1"]
            fig2 = manifest["figures"]["figure-2"]
            self.assertGreaterEqual(fig1["region"][1], 154.0)
            self.assertLessEqual(fig1["region"][2], 306.0)
            self.assertGreaterEqual(fig2["region"][0], 306.0)

    def test_tight_bounds_and_xaxis_labels_above_caption(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "xaxis.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=612, height=792)
            page.draw_rect(pymupdf.Rect(100, 120, 300, 220), color=(0, 0, 0), width=1.0)
            page.insert_text((150, 232), "X-Axis Label", fontsize=9)
            page.insert_text((150, 248), "Figure 1", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            manifest = survey_figures(pdf_path)
            region = manifest["figures"]["figure-1"]["region"]
            # Tight left/top/right bounds (<= 1pt margin) and full X-axis label included
            self.assertGreaterEqual(region[0], 99.0)
            self.assertGreaterEqual(region[1], 119.0)
            self.assertLessEqual(region[2], 301.0)
            self.assertGreaterEqual(region[3], 233.0)


if __name__ == "__main__":
    unittest.main()
