from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf

import _util  # noqa: F401
from pdf2note.extract_text import extract_pdf


class ExtractTextTests(unittest.TestCase):
    def test_two_column_order_hyphenation_and_header_removal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "two_col.pdf"
            doc = pymupdf.open()
            for pno in range(3):
                page = doc.new_page(width=600, height=800)
                page.insert_text((40, 28), f"IEEE Real-Time Systems  Page {pno + 1}", fontsize=9)
                if pno == 0:
                    page.insert_text((60, 75), "Sample Two-Column Paper", fontsize=16)
                    page.insert_text((60, 120), "1. Introduction", fontsize=12)
                    page.insert_text((60, 145), "Left column first para-\ngraph text continues here.", fontsize=10)
                    page.insert_text((320, 120), "Right column text starts\nafter left column.", fontsize=10)
                else:
                    page.insert_text((60, 120), f"Body on page {pno + 1}.", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            extracted = extract_pdf(pdf_path)
            self.assertEqual(extracted.pages, 3)
            self.assertEqual(extracted.language, "en")
            self.assertTrue(extracted.has_text_layer)
            self.assertNotIn("IEEE Real-Time Systems", extracted.markdown)
            self.assertIn("paragraph text continues", extracted.markdown)
            left_idx = extracted.markdown.index("Left column")
            right_idx = extracted.markdown.index("Right column")
            self.assertLess(left_idx, right_idx)

    def test_multiline_title_author_formula_detection_and_figure_anchoring(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "paper.pdf"
            doc = pymupdf.open()
            doc.set_metadata({"author": "jol", "title": "untitled"})
            page = doc.new_page(width=600, height=800)
            page.insert_text((60, 60), "A Multi-Line Academic Paper", fontsize=16)
            page.insert_text((60, 82), "Title For Testing", fontsize=16)
            page.insert_text((60, 112), "Alice Smith, Bob Jones", fontsize=11)
            page.insert_text((60, 128), "Department of Computer Science, University of X", fontsize=9)
            page.insert_text((60, 160), "Abstract", fontsize=12)
            page.insert_text((60, 185), "We analyze formulas and Table 1 results.", fontsize=10)
            page.insert_text((60, 200), "a", fontsize=10, fontname="symb")
            page.insert_text((72, 200), "+", fontsize=10, fontname="symb")
            page.insert_text((84, 200), "b", fontsize=10, fontname="symb")
            page.insert_text((96, 200), "=", fontsize=10, fontname="symb")
            page.insert_text((108, 200), "c", fontsize=10, fontname="symb")
            page.insert_text((60, 220), "Table 1: Summary of results.", fontsize=10)
            page.insert_text((60, 260), "Fig. 1: Sample diagram.", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            extracted = extract_pdf(
                pdf_path,
                figures=[{"id": "figure-1", "page": 1, "caption": "Fig. 1: Sample diagram."}],
            )
            self.assertEqual(extracted.title, "A Multi-Line Academic Paper Title For Testing")
            self.assertEqual(extracted.author, "Alice Smith, Bob Jones")
            self.assertNotIn("Alice Smith", extracted.markdown)
            self.assertIn(1, extracted.formula_pages)
            self.assertIn(1, extracted.table_pages)
            self.assertIn("![Fig. 1: Sample diagram.](figure-1.png)", extracted.markdown)


if __name__ == "__main__":
    unittest.main()
