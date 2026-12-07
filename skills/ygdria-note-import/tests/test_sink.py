from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from _util import SKILL_DIR  # noqa: F401
from web2note.errors import ToolError, WriteError
from web2note.images import ImportedImage
from web2note.note import NoteDraft
from web2note.sink import YgdriaSink
from web2note.state import StateStore

URL = "https://example.com/article"


class FakeClient:
    def __init__(self, *, conflict: bool = False):
        self.conflict = conflict
        self.calls: list[tuple[str, dict]] = []
        self.created: dict | None = None
        self.version = 0

    def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, dict(arguments)))
        if name == "list_tree_roots":
            return {"items": [{"placementId": "root", "title": "译藏"}]}
        if name == "list_tree_children":
            if arguments["placementId"] == "root":
                return {"items": [{"placementId": "p1", "title": "网页文章"}]}
            return {"items": []}
        if name == "search_notes":
            return {"items": []}
        if name == "create_note":
            self.created = dict(arguments)
            self.version = 1
            return {"id": "n1", "version": 1}
        if name == "update_note":
            if self.conflict:
                raise ToolError(
                    "update_note",
                    "conflict",
                    {"error": "version_conflict", "latest": {"id": "n1", "version": 2}},
                )
            self.created = {
                "title": arguments["title"],
                "content": arguments["content"],
                "tags": arguments["tags"],
            }
            self.version += 1
            return {"id": "n1", "version": self.version}
        if name == "get_note":
            if self.created is None:
                raise ToolError("get_note", "missing", {"status": 404})
            return {
                "id": "n1",
                "title": self.created["title"],
                "content": self.created["content"],
                "version": self.version,
            }
        raise AssertionError(f"unexpected tool {name}")


def make_draft(title: str = "中文标题") -> NoteDraft:
    body = "这是正文段落，长度足够用于回读校验。" * 3
    return NoteDraft(
        title=title,
        content=f"> 原文：<{URL}>\n\n{body}\n",
        tags=["翻译", "网页文章"],
    )


def make_image_draft() -> NoteDraft:
    body = (
        "这是正文段落，包含图片：![图](https://example.com/a.png)，"
        "长度足够用于回读校验。"
    ) * 3
    return NoteDraft(
        title="中文标题",
        content=f"> 原文：<{URL}>\n\n{body}\n",
        tags=["翻译", "网页文章"],
    )


class FakeImages:
    def __init__(self) -> None:
        self.calls = 0

    def image_urls(self, content: str) -> list[str]:
        return (
            ["https://example.com/a.png"]
            if "https://example.com/a.png" in content
            else []
        )

    def import_images(self, note_id: str, content: str):
        self.calls += 1
        return (
            content.replace("https://example.com/a.png", "/api/v1/attachments/1"),
            [
                ImportedImage(
                    "https://example.com/a.png", "/api/v1/attachments/1"
                )
            ],
        )


class SinkTests(unittest.TestCase):
    def test_resolve_nested_folder(self) -> None:
        sink = YgdriaSink(FakeClient())
        self.assertEqual(sink.resolve_folder("译藏/网页文章"), "p1")

    def test_ambiguous_folder(self) -> None:
        class Ambiguous(FakeClient):
            def call_tool(self, name: str, arguments: dict):
                if name == "list_tree_roots":
                    return {
                        "items": [
                            {"placementId": "a", "title": "译藏"},
                            {"placementId": "b", "title": "译藏"},
                        ]
                    }
                return super().call_tool(name, arguments)

        sink = YgdriaSink(Ambiguous())
        with self.assertRaises(WriteError):
            sink.resolve_folder("译藏")

    def test_create_then_skip_then_update(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            client = FakeClient()
            sink = YgdriaSink(client)
            state = StateStore(Path(temp) / "state.json")
            draft = make_draft()
            result = sink.write(
                draft,
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s1",
                content_hash="c1",
            )
            self.assertEqual(result.action, "created")
            self.assertEqual(result.note_id, "n1")
            self.assertEqual(state.get(URL)["note_id"], "n1")

            calls_before = len(client.calls)
            result = sink.write(
                draft,
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s1",
                content_hash="c1",
            )
            self.assertEqual(result.action, "skipped")
            self.assertEqual(len(client.calls), calls_before)

            result = sink.write(
                draft,
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s2",
                content_hash="c2",
            )
            self.assertEqual(result.action, "updated")
            self.assertEqual(state.get(URL)["source_hash"], "s2")

    def test_conflict_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            client = FakeClient(conflict=True)
            client.created = {
                "title": "旧标题",
                "content": f"> 原文：<{URL}>\n\n旧正文内容，长度足够用于回读校验。" * 3,
                "tags": [],
            }
            client.version = 2
            sink = YgdriaSink(client)
            state = StateStore(Path(temp) / "state.json")
            state.put(
                URL,
                note_id="n1",
                version=1,
                source_hash="s1",
                content_hash="c1",
                title="旧标题",
            )
            with self.assertRaises(WriteError):
                sink.write(
                    make_draft(),
                    "译藏/网页文章",
                    state,
                    canonical_url=URL,
                    source_hash="s2",
                    content_hash="c2",
                )

    def test_images_are_imported_after_create(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            client = FakeClient()
            images = FakeImages()
            sink = YgdriaSink(client, images=images)
            state = StateStore(Path(temp) / "state.json")
            result = sink.write(
                make_image_draft(),
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s1",
                content_hash="c1",
            )
            self.assertEqual(result.action, "created")
            self.assertEqual(result.images[0].attachment_url, "/api/v1/attachments/1")
            self.assertIn("/api/v1/attachments/1", client.created["content"])
            self.assertNotIn("https://example.com/a.png", client.created["content"])
            self.assertTrue(state.get(URL)["images_imported"])
            self.assertEqual(images.calls, 1)

            result = sink.write(
                make_image_draft(),
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s1",
                content_hash="c1",
            )
            self.assertEqual(result.action, "skipped")
            self.assertEqual(images.calls, 1)

    def test_existing_note_imports_missing_images(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            client = FakeClient()
            draft = make_image_draft()
            client.created = {
                "title": draft.title,
                "content": draft.content,
                "tags": list(draft.tags),
            }
            client.version = 1
            state = StateStore(Path(temp) / "state.json")
            state.put(
                URL,
                note_id="n1",
                version=1,
                source_hash="s1",
                content_hash="c1",
                title=draft.title,
            )
            images = FakeImages()
            sink = YgdriaSink(client, images=images)
            result = sink.write(
                draft,
                "译藏/网页文章",
                state,
                canonical_url=URL,
                source_hash="s1",
                content_hash="c1",
            )
            self.assertEqual(result.action, "updated")
            self.assertIn("/api/v1/attachments/1", client.created["content"])
            self.assertTrue(state.get(URL)["images_imported"])


if __name__ == "__main__":
    unittest.main()
