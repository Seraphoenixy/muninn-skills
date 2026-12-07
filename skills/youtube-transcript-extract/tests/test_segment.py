from __future__ import annotations

import json
import unittest

from _util import FIXTURES_DIR  # noqa: F401
from yt2note.clean import Paragraph
from yt2note.segment import build_sections, extract_chapters


class SegmentTests(unittest.TestCase):
    def test_extract_chapters_from_description(self) -> None:
        info = {
            "description": "Topics:\n- 7:17 AI mania\n- 1:04:49 Agents don't have agency\n"
        }
        chapters = extract_chapters(info)
        self.assertEqual(len(chapters), 2)
        self.assertAlmostEqual(chapters[0].start, 7 * 60 + 17)
        self.assertAlmostEqual(chapters[1].start, 3600 + 4 * 60 + 49)

    def test_build_sections_with_chapters(self) -> None:
        info = json.loads((FIXTURES_DIR / "sample.info.json").read_text(encoding="utf-8"))
        chapters = extract_chapters(info)
        paras = [
            Paragraph(start=3.5, end=9.0, text="Welcome back to the show."),
            Paragraph(start=15.0, end=22.0, text="Let's start with what changed this year."),
        ]
        sections = build_sections(paras, chapters, video_title=info["title"])
        self.assertEqual(len(sections), 2)
        self.assertTrue(sections[0].markdown.startswith("## 0:00 Intro"))
        self.assertTrue(sections[1].markdown.startswith("## 0:15 What changed"))


if __name__ == "__main__":
    unittest.main()
