from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR  # noqa: F401
from web2note.errors import StateError
from web2note.state import StateStore


class StateTests(unittest.TestCase):
    def test_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.json"
            store = StateStore(path)
            store.put(
                "https://example.com/a",
                note_id="n1",
                version=2,
                source_hash="s",
                content_hash="c",
                title="标题",
            )
            record = StateStore(path).get("https://example.com/a")
            self.assertEqual(record["note_id"], "n1")
            self.assertEqual(record["version"], 2)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["version"], 1)

    def test_missing_file_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            store = StateStore(Path(temp) / "missing.json")
            self.assertIsNone(store.get("https://example.com"))

    def test_invalid_file_raises(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "state.json"
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(StateError):
                StateStore(path)


if __name__ == "__main__":
    unittest.main()
