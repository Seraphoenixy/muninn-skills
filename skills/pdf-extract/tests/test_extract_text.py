from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf

import _util  # noqa: F401
from pdf2note.extract_text import _clean_cell, extract_pdf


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
            self.assertIn('<p style="text-align: center"><em>Table 1: Summary of results.</em></p>', extracted.markdown)
            self.assertIn("![Fig. 1: Sample diagram.](figure-1.png)", extracted.markdown)

    def test_toc_filtering_and_multipage_table_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "standard.pdf"
            doc = pymupdf.open()

            # Page 1: Cover
            p0 = doc.new_page(width=600, height=800)
            p0.insert_text((60, 120), "NASA Technical Standard", fontsize=18)
            p0.insert_text((60, 160), "DO NOT USE PRIOR TO APPROVAL", fontsize=10)

            # Page 2: TOC
            p1 = doc.new_page(width=600, height=800)
            p1.insert_text((60, 70), "TABLE OF CONTENTS", fontsize=14)
            p1.insert_text((60, 120), "1. Scope .............................................. 3", fontsize=10)
            p1.insert_text((60, 140), "2. Matrix ............................................. 3", fontsize=10)
            p1.insert_text((60, 160), "3. Summary ............................................ 4", fontsize=10)

            def draw_table(page, top_y, rows):
                col_x = [50, 170, 550]
                row_h = 28
                for r_idx, row in enumerate(rows):
                    y0 = top_y + r_idx * row_h
                    y1 = y0 + row_h
                    for c_idx, val in enumerate(row):
                        rect = pymupdf.Rect(col_x[c_idx], y0, col_x[c_idx + 1], y1)
                        page.draw_rect(rect, width=1)
                        page.insert_text((col_x[c_idx] + 6, y0 + 18), val, fontsize=10)

            # Page 3: Scope + Table start
            p2 = doc.new_page(width=600, height=800)
            p2.insert_text((50, 70), "1. Scope", fontsize=13)
            p2.insert_text((50, 95), "This standard defines software requirements.", fontsize=10)
            draw_table(p2, 120, [["ID", "Requirement"], ["SWE-001", "First item"], ["SWE-002", "Second item"]])

            # Page 4: Table continuation without repeated header
            p3 = doc.new_page(width=600, height=800)
            draw_table(p3, 50, [["SWE-003", "Third item"], ["SWE-004", "Fourth item"]])

            doc.save(str(pdf_path))
            doc.close()

            extracted = extract_pdf(pdf_path)
            self.assertNotIn("DO NOT USE PRIOR TO APPROVAL", extracted.markdown)
            self.assertNotIn("TABLE OF CONTENTS", extracted.markdown)
            self.assertIn("1. Scope", extracted.markdown)
            self.assertIn("| ID | Requirement |", extracted.markdown)
            self.assertIn("| SWE-001 | First item |", extracted.markdown)
            self.assertIn("| SWE-003 | Third item |", extracted.markdown)
            # Cross-page table should be merged into a single Markdown table
            self.assertEqual(extracted.markdown.count("| ID | Requirement |"), 1)
            self.assertEqual(
                _clean_cell("1. First item\nwraps here\n2. Second item"),
                "1. First item wraps here<br>2. Second item",
            )

    def test_numbered_requirement_sentence_is_not_heading(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pdf_path = Path(temp) / "req.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=600, height=800)
            page.insert_text((50, 45), "NPR 7150.2D Document", fontsize=18)
            page.insert_text((50, 80), "1. Introduction", fontsize=14)
            page.insert_text((50, 110), "3.11 Software Cybersecurity", fontsize=13)
            page.insert_text((50, 130), "3.11.1 Overview of Cybersecurity", fontsize=12)
            page.insert_text(
                (50, 155),
                "3.11.6 The project manager shall identify, record, and implement secure coding practices. [SWE-207]",
                fontsize=10,
            )
            page.insert_text(
                (50, 185),
                "3.11.7 Body text to establish normal body font size for this document.",
                fontsize=10,
            )
            doc.save(str(pdf_path))
            doc.close()

            extracted = extract_pdf(pdf_path)
            self.assertIn("## 1. Introduction", extracted.markdown)
            self.assertIn("### 3.11 Software Cybersecurity", extracted.markdown)
            self.assertIn("#### 3.11.1 Overview of Cybersecurity", extracted.markdown)
            self.assertNotIn("### 3.11.6", extracted.markdown)
            self.assertNotIn("#### 3.11.6", extracted.markdown)
            self.assertIn("3.11.6 The project manager shall identify", extracted.markdown)


if __name__ == "__main__":
    unittest.main()
