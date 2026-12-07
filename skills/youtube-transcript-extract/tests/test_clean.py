from __future__ import annotations

import unittest

from _util import FIXTURES_DIR  # noqa: F401
from yt2note.clean import deduplicate_cues, detect_language, merge_paragraphs
from yt2note.parse import parse_vtt


class CleanTests(unittest.TestCase):
    def test_deduplicate_rolling_captions_and_sound_effects(self) -> None:
        vtt = (FIXTURES_DIR / "sample.vtt").read_text(encoding="utf-8")
        cleaned = deduplicate_cues(parse_vtt(vtt))
        texts = [c.text for c in cleaned]
        self.assertNotIn("[Music]", texts)
        self.assertEqual(texts[0], "Welcome back to the show.")
        self.assertEqual(texts[1], "Today we talk about coding agents.")

    def test_merge_paragraphs_splits_on_speaker_and_gap(self) -> None:
        vtt = (FIXTURES_DIR / "sample.vtt").read_text(encoding="utf-8")
        cleaned = deduplicate_cues(parse_vtt(vtt))
        paras = merge_paragraphs(cleaned)
        self.assertEqual(len(paras), 2)
        self.assertIn("Today we talk about coding agents.", paras[0].text)
        self.assertTrue(paras[1].text.startswith("Let's start"))

    def test_detect_language(self) -> None:
        self.assertEqual(detect_language("This is an English podcast transcript."), "en")
        self.assertEqual(detect_language("这是一段关于软件工程与人工智能的中文转写文本内容。"), "zh")


if __name__ == "__main__":
    unittest.main()
