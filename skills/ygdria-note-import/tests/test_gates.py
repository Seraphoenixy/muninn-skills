from __future__ import annotations

import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.gates import check_translation

SOURCE = """# Title

Intro paragraph with `code` and [link](https://example.com).

## Section

More text.

```bash
echo hi
```
"""

TRANSLATED = """# 标题

这是介绍段落，包含 `code` 和 [链接](https://example.com)。

## 章节

更多文本。

```bash
echo hi
```
"""


class GateTests(unittest.TestCase):
    def test_clean_translation_passes(self) -> None:
        report = check_translation(SOURCE, TRANSLATED)
        self.assertTrue(report.passed, report.failures)
        self.assertEqual(report.failures, [])

    def test_changed_code_fails(self) -> None:
        report = check_translation(SOURCE, TRANSLATED.replace("echo hi", "echo bye"))
        self.assertFalse(report.passed)
        self.assertTrue(any("代码块" in item for item in report.failures))

    def test_changed_link_fails(self) -> None:
        report = check_translation(
            SOURCE, TRANSLATED.replace("https://example.com", "https://example.org")
        )
        self.assertFalse(report.passed)
        self.assertTrue(any("链接" in item for item in report.failures))

    def test_changed_inline_code_fails(self) -> None:
        report = check_translation(SOURCE, TRANSLATED.replace("`code`", "`密码`"))
        self.assertFalse(report.passed)
        self.assertTrue(any("行内代码" in item for item in report.failures))

    def test_missing_heading_fails(self) -> None:
        report = check_translation(SOURCE, TRANSLATED.replace("## 章节\n", ""))
        self.assertFalse(report.passed)
        self.assertTrue(any("标题" in item for item in report.failures))

    def test_changed_formula_fails(self) -> None:
        source = "# 标题\n\n公式 $x + y$ 保持原样。\n"
        translated = "# 标题\n\n公式 $x - y$ 保持原样。\n"
        report = check_translation(source, translated)
        self.assertFalse(report.passed)
        self.assertTrue(any("数学公式" in item for item in report.failures))

    def test_display_formula_change_fails(self) -> None:
        source = "# 标题\n\n$$\na = b\n$$\n\n正文段落。\n"
        translated = "# 标题\n\n$$\na = c\n$$\n\n正文段落。\n"
        report = check_translation(source, translated)
        self.assertFalse(report.passed)
        self.assertTrue(any("数学公式" in item for item in report.failures))

    def test_currency_amounts_are_not_math(self) -> None:
        source = "# 标题\n\n成本增加 $3.4 万亿美元，赤字为 $404 亿美元。\n"
        translated = "# 标题\n\n成本增加 3.4 万亿美元，赤字为 4040 亿美元。\n"
        report = check_translation(source, translated)
        self.assertTrue(report.passed, report.failures)

    def test_currency_next_to_formula(self) -> None:
        source = "# 标题\n\n成本为 $5 million，公式 $x + y$ 保持原样。\n"
        translated = "# 标题\n\n成本为 500 万美元，公式 $x + y$ 保持原样。\n"
        report = check_translation(source, translated)
        self.assertTrue(report.passed, report.failures)

    def test_untranslated_paragraph_warns(self) -> None:
        text = "This paragraph remains in English and should be reviewed by the operator."
        report = check_translation(SOURCE, TRANSLATED.replace("更多文本。", text))
        self.assertTrue(report.passed)
        self.assertTrue(any("未翻译" in item for item in report.warnings))


if __name__ == "__main__":
    unittest.main()
