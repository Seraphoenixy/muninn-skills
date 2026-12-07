from __future__ import annotations

import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.markdown_utils import code_blocks
from web2note.segment import split_sections

DOCUMENT = """# Title

Intro paragraph.

## First

Paragraph one with some text.

```python
print("hello")
print("world")
```

### Nested

More text.

## Second

Last paragraph.
"""


class SegmentTests(unittest.TestCase):
    def test_sections_follow_headings(self) -> None:
        sections = split_sections(DOCUMENT, max_chars=1000)
        self.assertGreaterEqual(len(sections), 3)
        self.assertTrue(any("First" in section.heading_path for section in sections))
        self.assertTrue(any("Second" in section.heading_path for section in sections))

    def test_long_section_splits_without_breaking_code(self) -> None:
        paragraph = "word " * 80
        document = f"# Title\n\n## Section\n\n{paragraph}\n\n```bash\n{'echo x\n' * 20}```\n\n{paragraph}\n"
        sections = split_sections(document, max_chars=300)
        self.assertGreater(len(sections), 1)
        self.assertTrue(
            all(len(code_blocks(section.markdown)) <= 1 for section in sections)
        )
        code_texts = [
            block.text
            for section in sections
            for block in code_blocks(section.markdown)
        ]
        self.assertEqual(len(code_texts), 1)
        self.assertIn("echo x", code_texts[0])

    def test_empty_headings_fall_back_to_single_section(self) -> None:
        sections = split_sections("Only a paragraph.\n", max_chars=1000)
        self.assertEqual(len(sections), 1)


if __name__ == "__main__":
    unittest.main()
