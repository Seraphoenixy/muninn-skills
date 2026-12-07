from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR
from web2note.bundle import (
    bundle_payload,
    load_bundle,
    read_translations,
    write_bundle,
)
from web2note.errors import MuninnError, TranslationError
from web2note.extract import extract_article
from web2note.fetch import read_html_file
from web2note.segment import split_sections

FIXTURE = SKILL_DIR / "tests" / "fixtures" / "sample_article.html"
URL = "https://example.com/test"


def make_article():
    fetched = read_html_file(FIXTURE, URL)
    return extract_article(fetched.html, fetched.requested_url, fetched.final_url)


class BundleTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        article = make_article()
        sections = split_sections(article.markdown)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bundle.json"
            write_bundle(path, bundle_payload(article, sections))
            loaded, loaded_sections = load_bundle(path)
        self.assertEqual(loaded.title, article.title)
        self.assertEqual(loaded.canonical_url, article.canonical_url)
        self.assertEqual(loaded.markdown, article.markdown)
        self.assertEqual(len(loaded_sections), len(sections))
        self.assertEqual(
            [section.markdown for section in loaded_sections],
            [section.markdown for section in sections],
        )
        self.assertEqual(loaded_sections[1].heading_path, sections[1].heading_path)

    def test_rejects_unknown_version(self) -> None:
        article = make_article()
        payload = bundle_payload(article, split_sections(article.markdown))
        payload["bundle_version"] = 99
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bundle.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(MuninnError):
                load_bundle(path)

    def test_read_translations_orders_sections(self) -> None:
        article = make_article()
        sections = split_sections(article.markdown)
        reversed_items = [
            {"index": section.index, "markdown": f"译文 {section.index}"}
            for section in reversed(sections)
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "translations.json"
            path.write_text(
                json.dumps({"title": "中文标题", "sections": reversed_items}),
                encoding="utf-8",
            )
            title, texts = read_translations(path, sections)
        self.assertEqual(title, "中文标题")
        self.assertEqual(texts, [f"译文 {section.index}" for section in sections])

    def test_read_translations_rejects_missing_section(self) -> None:
        article = make_article()
        sections = split_sections(article.markdown)
        items = [
            {"index": section.index, "markdown": f"译文 {section.index}"}
            for section in sections[:-1]
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "translations.json"
            path.write_text(
                json.dumps({"title": "中文标题", "sections": items}),
                encoding="utf-8",
            )
            with self.assertRaises(TranslationError):
                read_translations(path, sections)


if __name__ == "__main__":
    unittest.main()
