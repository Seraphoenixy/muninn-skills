from __future__ import annotations

import unittest
from types import SimpleNamespace

from _util import SKILL_DIR  # noqa: F401
from web2note.audit import cleanup_hints


def hints(markdown: str) -> list[dict]:
    return cleanup_hints([SimpleNamespace(index=0, markdown=markdown)])


class AuditTests(unittest.TestCase):
    def test_category_link_is_flagged(self) -> None:
        result = hints("[Commentary essays](https://example.com/commentary)\n")
        self.assertEqual([item["kind"] for item in result], ["link"])

    def test_meta_line_is_flagged(self) -> None:
        result = hints("Essay stable 23 Nov 2026 14 min read\n")
        self.assertEqual([item["kind"] for item in result], ["meta"])

    def test_related_prompt_is_flagged(self) -> None:
        result = hints("Keep reading [All essays](https://example.com/essays)\n")
        self.assertEqual([item["kind"] for item in result], ["section"])

    def test_chrome_image_is_flagged(self) -> None:
        result = hints("![icon](https://example.com/assets/icon.png)\n")
        self.assertEqual([item["kind"] for item in result], ["image"])

    def test_body_text_with_related_or_stable_is_not_flagged(self) -> None:
        markdown = (
            "Related work has shown that extractors benefit from per-site rules.\n\n"
            "Stable diffusion models are discussed in the next subsection.\n"
        )
        self.assertEqual(hints(markdown), [])

    def test_article_text_and_figure_are_not_flagged(self) -> None:
        markdown = (
            "The extractor keeps paragraphs with enough prose to describe the "
            "article's argument and citations.\n\n"
            "![System architecture](https://example.com/assets/architecture.png)\n"
        )
        self.assertEqual(hints(markdown), [])

    def test_leading_cover_image_is_flagged(self) -> None:
        markdown = (
            "# Article Title\n\n"
            "![Nova Reperta, c. 1600](https://example.com/assets/cover.webp)\n\n"
            "Body paragraph starts here.\n"
        )
        result = hints(markdown)
        self.assertEqual([item["kind"] for item in result], ["image"])

    def test_cover_credit_is_flagged(self) -> None:
        markdown = (
            "Body paragraph.\n\n"
            "Cover: Jan Collaert I, *Nova Reperta*, c. 1600. CC0, "
            "[source](https://example.com/cover).\n"
        )
        result = hints(markdown)
        self.assertEqual([item["kind"] for item in result], ["cover_credit"])


if __name__ == "__main__":
    unittest.main()
