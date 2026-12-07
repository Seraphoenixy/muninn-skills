from __future__ import annotations

import json
import unittest

from _util import FIXTURES_DIR  # noqa: F401
from yt2note.parse import parse_json3, parse_srt, parse_vtt


class ParseTests(unittest.TestCase):
    def test_parse_vtt(self) -> None:
        vtt = (FIXTURES_DIR / "sample.vtt").read_text(encoding="utf-8")
        cues = parse_vtt(vtt)
        self.assertEqual(len(cues), 5)
        self.assertAlmostEqual(cues[0].start, 1.0)
        self.assertIn("<c>", cues[1].text)

    def test_parse_srt(self) -> None:
        srt = "1\n00:00:01,000 --> 00:00:03,500\nHello world.\n\n2\n00:00:04,000 --> 00:00:06,000\nSecond line.\n"
        cues = parse_srt(srt)
        self.assertEqual([c.text for c in cues], ["Hello world.", "Second line."])
        self.assertAlmostEqual(cues[0].end, 3.5)

    def test_parse_json3(self) -> None:
        payload = {
            "events": [
                {"tStartMs": 1000, "dDurationMs": 2000, "segs": [{"utf8": "Hello "}, {"utf8": "world"}]},
                {"tStartMs": 3000, "dDurationMs": 1000, "segs": [{"utf8": "\n"}]},
            ]
        }
        cues = parse_json3(json.dumps(payload))
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].text, "Hello world")
        self.assertAlmostEqual(cues[0].start, 1.0)


if __name__ == "__main__":
    unittest.main()
