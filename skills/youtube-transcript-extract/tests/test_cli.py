from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _util import FIXTURES_DIR  # noqa: F401
from cli import main


class CliTests(unittest.TestCase):
    def test_offline_cli_produces_bundle_v1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "yt-sections.json"
            rc = main(
                [
                    "https://youtu.be/izuAcwXLDso",
                    "--subtitle-file",
                    str(FIXTURES_DIR / "sample.vtt"),
                    "--info-json",
                    str(FIXTURES_DIR / "sample.info.json"),
                    "--output",
                    str(out),
                ]
            )
            self.assertEqual(rc, 0)
            bundle = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(bundle["bundle_version"], 1)
            self.assertEqual(bundle["url"], "https://www.youtube.com/watch?v=izuAcwXLDso")
            self.assertEqual(bundle["site"], "YouTube")
            self.assertEqual(bundle["published"], "2026-11-29")
            self.assertEqual(bundle["author"], "Lenny's Podcast")
            self.assertEqual(len(bundle["sections"]), 2)
            self.assertEqual(bundle["cleanup_hints"], [])


if __name__ == "__main__":
    unittest.main()
