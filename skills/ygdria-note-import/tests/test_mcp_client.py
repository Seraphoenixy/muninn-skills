from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR  # noqa: F401
from web2note.errors import McpError, ToolError
from web2note.mcp_client import McpStdioClient

FAKE = SKILL_DIR / "tests" / "fake_mcp_server.py"


class McpClientTests(unittest.TestCase):
    def test_initialize_and_call(self) -> None:
        client = McpStdioClient(
            command=[sys.executable, str(FAKE)],
            timeout=10,
        )
        client.start()
        try:
            self.assertEqual(client.call_tool("echo", {"value": 1}), {"value": 1})
        finally:
            client.close()

    def test_tool_error_payload(self) -> None:
        client = McpStdioClient(command=[sys.executable, str(FAKE)], timeout=10)
        client.start()
        try:
            with self.assertRaises(ToolError) as caught:
                client.call_tool("fail", {})
            self.assertEqual(caught.exception.payload["status"], 403)
            self.assertIn("enable access", str(caught.exception))
        finally:
            client.close()

    def test_unknown_method(self) -> None:
        client = McpStdioClient(command=[sys.executable, str(FAKE)], timeout=10)
        client.start()
        try:
            with self.assertRaises(McpError):
                client.request("bogus")
        finally:
            client.close()

    def test_missing_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            client = McpStdioClient(entry=Path(temp) / "missing.js", timeout=5)
            with self.assertRaises(McpError):
                client.start()


if __name__ == "__main__":
    unittest.main()
