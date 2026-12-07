from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR

CLI = SKILL_DIR / "scripts" / "cli.py"
FIXTURE = SKILL_DIR / "tests" / "fixtures" / "sample_article.html"
URL = "https://example.com/test"


class WebExtractCliTests(unittest.TestCase):
    def test_extract_writes_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp) / "sections.json"
            proc = subprocess.run(
                [sys.executable, str(CLI), URL, "--html-file", str(FIXTURE), "--output", str(bundle)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["title"], "Test Article")
            self.assertEqual(summary["language"], "en")
            self.assertEqual(summary["cleanup_hints"], [])
            data = json.loads(bundle.read_text(encoding="utf-8"))
            self.assertEqual(data["bundle_version"], 1)
            self.assertEqual(data["author"], "Alice")


if __name__ == "__main__":
    unittest.main()
