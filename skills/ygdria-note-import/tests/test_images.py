from __future__ import annotations

import base64
import json
import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.images import ImageImporter, detect_mime

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class FakeResponse:
    def __init__(self, status_code: int = 200, content: bytes = b"", payload=None):
        self.status_code = status_code
        self.content = content
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, get_response: FakeResponse, post_response: FakeResponse | None = None):
        self.get_response = get_response
        self.post_response = post_response or FakeResponse(
            200, payload={"url": "/api/v1/attachments/1"}
        )
        self.get_calls: list[str] = []
        self.post_calls: list[dict] = []

    def get(self, url, **kwargs):
        self.get_calls.append(url)
        return self.get_response

    def post(self, url, **kwargs):
        self.post_calls.append({"url": url, **kwargs})
        return self.post_response


class ImageImporterTests(unittest.TestCase):
    def test_imports_and_rewrites(self) -> None:
        session = FakeSession(FakeResponse(200, PNG))
        importer = ImageImporter("http://127.0.0.1:4318", session=session)
        content = "![图](https://example.com/a/types-of-testing.png)"
        new_content, results = importer.import_images("note1", content)
        self.assertEqual(new_content, "![图](/api/v1/attachments/1)")
        self.assertEqual(len(results), 1)
        self.assertIsNone(results[0].error)
        self.assertEqual(session.get_calls, ["https://example.com/a/types-of-testing.png"])
        call = session.post_calls[0]
        self.assertEqual(call["url"], "http://127.0.0.1:4318/etapi/notes/note1/images")
        self.assertEqual(call["headers"]["X-Ygdria-External-Access"], "1")
        self.assertEqual(call["json"]["filename"], "types-of-testing.png")
        self.assertEqual(base64.b64decode(call["json"]["dataBase64"]), PNG)

    def test_deduplicates_urls(self) -> None:
        session = FakeSession(FakeResponse(200, PNG))
        importer = ImageImporter("http://127.0.0.1:4318", session=session)
        content = (
            "![a](https://example.com/a.png)\n\n![b](https://example.com/a.png)"
        )
        new_content, results = importer.import_images("note1", content)
        self.assertEqual(new_content.count("/api/v1/attachments/1"), 2)
        self.assertEqual(len(results), 1)
        self.assertEqual(len(session.get_calls), 1)
        self.assertEqual(len(session.post_calls), 1)

    def test_download_failure_keeps_url(self) -> None:
        session = FakeSession(FakeResponse(404, b""))
        importer = ImageImporter("http://127.0.0.1:4318", session=session)
        content = "![a](https://example.com/missing.png)"
        new_content, results = importer.import_images("note1", content)
        self.assertEqual(new_content, content)
        self.assertEqual(len(results), 1)
        self.assertIsNotNone(results[0].error)
        self.assertEqual(session.post_calls, [])

    def test_unsupported_type_is_rejected(self) -> None:
        session = FakeSession(FakeResponse(200, b"not an image"))
        importer = ImageImporter("http://127.0.0.1:4318", session=session)
        content = "![a](https://example.com/a.bin)"
        new_content, results = importer.import_images("note1", content)
        self.assertEqual(new_content, content)
        self.assertIn("不支持的图片格式", results[0].error)
        self.assertEqual(session.post_calls, [])

    def test_non_http_images_are_ignored(self) -> None:
        importer = ImageImporter("http://127.0.0.1:4318")
        self.assertEqual(
            importer.image_urls(
                "![a](data:image/png;base64,AAAA) ![b](https://example.com/b.png)"
            ),
            ["https://example.com/b.png"],
        )

    def test_detect_mime(self) -> None:
        self.assertEqual(detect_mime(PNG), "image/png")
        self.assertEqual(detect_mime(b"\xff\xd8\xff" + b"\x00" * 10), "image/jpeg")
        self.assertEqual(detect_mime(b"GIF89a" + b"\x00" * 10), "image/gif")
        self.assertEqual(
            detect_mime(b"RIFF" + b"\x00" * 4 + b"WEBP" + b"\x00" * 10),
            "image/webp",
        )
        self.assertEqual(
            detect_mime(b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg"/>'),
            "image/svg+xml",
        )


if __name__ == "__main__":
    unittest.main()
