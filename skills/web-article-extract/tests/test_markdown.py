from __future__ import annotations

import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.markdown_utils import (
    code_blocks,
    headings,
    inline_codes,
    links,
    normalize_markdown,
    split_blocks,
    strip_leading_h1,
    strip_outer_fence,
)

SAMPLE = """# Title

Intro with `inline` and [link](https://example.com).

```bash
echo "# not a heading"
[not a link](https://example.com/code)
```

## Section

Text.
"""


class MarkdownUtilsTests(unittest.TestCase):
    def test_code_is_not_scanned(self) -> None:
        self.assertEqual(len(code_blocks(SAMPLE)), 1)
        self.assertEqual([item.level for item in headings(SAMPLE)], [1, 2])
        self.assertEqual([item.url for item in links(SAMPLE)], ["https://example.com"])
        self.assertEqual(inline_codes(SAMPLE), ["inline"])

    def test_split_blocks(self) -> None:
        blocks = split_blocks(SAMPLE)
        self.assertEqual([block.kind for block in blocks], ["text", "code", "text"])

    def test_strip_leading_h1(self) -> None:
        result = strip_leading_h1(SAMPLE)
        self.assertNotIn("# Title", result)
        self.assertIn("## Section", result)
        self.assertIn("echo", result)

    def test_strip_outer_fence(self) -> None:
        self.assertEqual(strip_outer_fence("```markdown\nhello\n```"), "hello")
        self.assertEqual(strip_outer_fence("plain"), "plain")

    def test_normalize(self) -> None:
        self.assertEqual(normalize_markdown("a\r\n\r\n\r\nb  "), "a\n\nb\n")


if __name__ == "__main__":
    unittest.main()
