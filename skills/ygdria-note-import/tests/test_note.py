from __future__ import annotations

import dataclasses
import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.extract import Article
from web2note.note import build_note, suggested_filename


def make_article() -> Article:
    return Article(
        url="https://example.com/posts/test",
        canonical_url="https://example.com/posts/test",
        title="Original title",
        author="Alice",
        published="2026-01-02",
        site="Example",
        tags=["security", "翻译"],
        markdown="# Original title\n\nBody.\n",
        headings=[],
        code_blocks=[],
        links=[],
    )


class NoteTests(unittest.TestCase):
    def test_note_structure(self) -> None:
        article = make_article()
        draft = build_note(
            article,
            "中文标题",
            "# 中文标题\n\n" + "这是正文段落，长度足够用于生成笔记内容。" * 3,
        )
        self.assertEqual(draft.title, "中文标题")
        self.assertTrue(draft.content.startswith("> 原文：<https://example.com/posts/test>"))
        self.assertIn("> 原文标题：Original title", draft.content)
        self.assertIn("作者：Alice", draft.content)
        self.assertIn("发布：2026-01-02", draft.content)
        self.assertNotIn("站点", draft.content)
        self.assertNotIn("# 中文标题", draft.content)
        self.assertIn("这是正文段落", draft.content)

    def test_tags_are_deduplicated(self) -> None:
        draft = build_note(make_article(), "标题", "正文段落，长度足够用于生成笔记内容。" * 3)
        self.assertEqual(draft.tags[0], "翻译")
        self.assertEqual(draft.tags[1], "网页文章")
        self.assertEqual(draft.tags.count("翻译"), 1)
        self.assertIn("security", draft.tags)

    def test_empty_body_rejected(self) -> None:
        with self.assertRaises(Exception):
            build_note(make_article(), "标题", "短")

    def test_suggested_filename(self) -> None:
        self.assertEqual(suggested_filename(make_article()), "test.md")

    def test_preserves_native_footnotes(self) -> None:
        body = (
            "这是一个带有原生脚注的段落[^1]，长度足够用于生成笔记内容。\n\n"
            "这是第二段用于补充正文长度的文本内容，确保满足最小字符数要求。\n\n"
            "[^1]: 这是原生 GFM 脚注定义。"
        )
        draft = build_note(make_article(), "标题", body)
        self.assertIn("[^1]", draft.content)
        self.assertIn("[^1]: 这是原生 GFM 脚注定义。", draft.content)
        self.assertNotIn("<sup>[1]</sup>", draft.content)
        self.assertNotIn("> 注 [1]：", draft.content)

    def test_pdf_source_type_uses_pdf_tag_with_https_url(self) -> None:
        article = dataclasses.replace(
            make_article(),
            url="https://example.com/spec.pdf",
            canonical_url="https://example.com/spec.pdf",
            source_type="pdf",
        )
        draft = build_note(article, "规范标题", "正文段落，长度足够用于生成笔记内容。" * 3)
        self.assertEqual(draft.tags[:2], ["翻译", "PDF文献"])
        self.assertTrue(draft.content.startswith("> 原文：<https://example.com/spec.pdf>"))

    def test_merges_adjacent_tables_with_identical_header(self) -> None:
        body = (
            "## 章节\n\n"
            "| 编号 | 内容 |\n"
            "|---|---|\n"
            "| 1 | 第一行内容，长度足够用于生成笔记内容。 |\n\n"
            "| 编号 | 内容 |\n"
            "|---|---|\n"
            "| 2 | 第二行内容，长度足够用于生成笔记内容。 |\n"
        )
        draft = build_note(make_article(), "标题", body)
        self.assertEqual(draft.content.count("| 编号 | 内容 |"), 1)
        self.assertIn("| 1 | 第一行内容", draft.content)
        self.assertIn("| 2 | 第二行内容", draft.content)


if __name__ == "__main__":
    unittest.main()
