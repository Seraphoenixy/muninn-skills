from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

from _util import SKILL_DIR

CLI = SKILL_DIR / "scripts" / "cli.py"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


class PdfCliTests(unittest.TestCase):
    def test_extract_and_render(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            pdf_path = tmp / "sample.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=600, height=800)
            page.insert_text((60, 80), "Offline PDF Test", fontsize=16)
            page.insert_text((60, 120), "This is a synthetic PDF document for offline CLI verification.", fontsize=11)
            doc.save(str(pdf_path))
            doc.close()

            bundle = tmp / "sections.json"
            proc = run_cli("extract", str(pdf_path), "--output", str(bundle))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary["language"], "en")
            self.assertEqual(summary["pages"], 1)
            self.assertTrue(bundle.exists())

            pages_dir = tmp / "pages"
            ren = run_cli("render", str(pdf_path), "--out", str(pages_dir), "--pages", "1", "--dpi", "100")
            self.assertEqual(ren.returncode, 0, ren.stderr)
            self.assertTrue((pages_dir / "page-001.png").exists())


if __name__ == "__main__":
    unittest.main()
