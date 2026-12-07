from __future__ import annotations

import dataclasses
import hashlib
import re
from dataclasses import dataclass

from .errors import ToolError, WriteError
from .images import ImageImporter, ImportedImage
from .mcp_client import McpStdioClient
from .note import NoteDraft
from .state import StateStore


@dataclass(frozen=True)
class WriteResult:
    action: str
    note_id: str | None
    version: int | None
    message: str
    images: tuple[ImportedImage, ...] = ()


class YgdriaSink:
    def __init__(
        self,
        client: McpStdioClient,
        images: ImageImporter | None = None,
    ):
        self.client = client
        self.images = images

    def call(self, name: str, arguments: dict):
        return self.client.call_tool(name, arguments)

    @staticmethod
    def _items(payload) -> list:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("items", "nodes"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
        return []

    def _all_pages(self, tool: str, arguments: dict) -> list:
        items: list = []
        cursor = None
        for _ in range(50):
            params = dict(arguments)
            params.setdefault("limit", 100)
            if cursor:
                params["cursor"] = cursor
            payload = self.call(tool, params)
            items.extend(self._items(payload))
            cursor = payload.get("nextCursor") if isinstance(payload, dict) else None
            if not cursor:
                break
        return items

    @staticmethod
    def _match_title(nodes: list, title: str, where: str) -> dict:
        exact = [
            node
            for node in nodes
            if str(node.get("title", "")).strip() == title
        ]
        if not exact:
            exact = [
                node
                for node in nodes
                if str(node.get("title", "")).strip().lower() == title.lower()
            ]
        if len(exact) == 1:
            if not exact[0].get("placementId"):
                raise WriteError(f"{where}中的「{title}」缺少 placementId")
            return exact[0]
        if len(exact) > 1:
            raise WriteError(
                f"{where}中存在多个同名节点「{title}」，请改用唯一名称："
                + "、".join(str(node.get("placementId")) for node in exact[:5])
            )
        available = "、".join(
            str(node.get("title")) for node in nodes[:10] if node.get("title")
        ) or "（无）"
        raise WriteError(f"{where}中未找到「{title}」。现有节点：{available}")

    def resolve_folder(self, folder: str) -> str:
        parts = [part.strip() for part in re.split(r"[\\/]+", folder) if part.strip()]
        if not parts:
            raise WriteError("目标文件夹为空")
        roots = self._all_pages("list_tree_roots", {})
        node = self._match_title(roots, parts[0], "根节点")
        for part in parts[1:]:
            children = self._all_pages(
                "list_tree_children", {"placementId": node["placementId"]}
            )
            node = self._match_title(children, part, f"「{node.get('title')}」的子节点")
        return str(node["placementId"])

    def _get_note(self, note_id: str) -> dict:
        note = self.call("get_note", {"noteId": note_id, "format": "markdown"})
        if not isinstance(note, dict) or not note.get("id"):
            raise WriteError(f"读取笔记失败：{note_id}")
        return note

    def find_existing(
        self, canonical_url: str, parent_placement_id: str
    ) -> dict | None:
        payload = self.call(
            "search_notes",
            {"query": canonical_url, "placementId": parent_placement_id},
        )
        for item in self._items(payload):
            note_id = item.get("noteId")
            if not note_id:
                continue
            note = self._get_note(str(note_id))
            if canonical_url in str(note.get("content", "")):
                return note
        return None

    @staticmethod
    def _is_conflict(error: ToolError) -> bool:
        payload = error.payload
        if isinstance(payload, dict):
            if payload.get("error") == "version_conflict":
                return True
            if payload.get("status") == 409:
                return True
        return "conflict" in str(error).lower()

    @staticmethod
    def _verify(note: dict, draft: NoteDraft, canonical_url: str) -> None:
        if str(note.get("title", "")).strip() != draft.title.strip():
            raise WriteError(
                f"回读标题不一致：写入「{draft.title}」，读取「{note.get('title')}」"
            )
        content = str(note.get("content", ""))
        marker = (
            canonical_url.rsplit("/", 1)[-1]
            if canonical_url.startswith("pdf://")
            else canonical_url
        )
        if marker not in content:
            raise WriteError("回读正文缺少原文链接标记")
        if len(content) < len(draft.content) * 0.5:
            raise WriteError("回读正文长度明显小于待写入内容")

    def write(
        self,
        draft: NoteDraft,
        folder: str,
        state: StateStore,
        *,
        canonical_url: str,
        source_hash: str,
        content_hash: str,
        force: bool = False,
    ) -> WriteResult:
        record = state.get(canonical_url)
        needs_images = self._needs_images(draft.content)
        if (
            record
            and record.get("source_hash") == source_hash
            and not force
            and (not needs_images or record.get("images_imported"))
        ):
            return WriteResult(
                "skipped",
                record.get("note_id"),
                record.get("version"),
                "原文与上次处理一致，跳过",
            )

        parent_id = self.resolve_folder(folder)
        existing = None
        note_id = record.get("note_id") if record else None
        if note_id:
            try:
                existing = self._get_note(str(note_id))
            except ToolError as error:
                if isinstance(error.payload, dict) and error.payload.get("status") == 404:
                    existing = None
                else:
                    raise
        if existing is None:
            existing = self.find_existing(canonical_url, parent_id)

        if existing is not None:
            note_id = str(existing["id"])
            if (
                not force
                and record
                and record.get("content_hash") == content_hash
                and (not needs_images or record.get("images_imported"))
            ):
                state.put(
                    canonical_url,
                    note_id=note_id,
                    version=int(existing.get("version") or 0),
                    source_hash=source_hash,
                    content_hash=content_hash,
                    title=draft.title,
                    images_imported=bool(record.get("images_imported"))
                    or not needs_images,
                )
                return WriteResult(
                    "skipped",
                    note_id,
                    int(existing.get("version") or 0),
                    "译文未变化，跳过",
                )
            version = int(existing.get("version") or 0)
            final_content, image_results = (
                self._import_images(note_id, draft.content)
                if needs_images
                else (draft.content, ())
            )
            final_draft = dataclasses.replace(draft, content=final_content)
            try:
                self.call(
                    "update_note",
                    {
                        "noteId": note_id,
                        "expectedVersion": version,
                        "title": draft.title,
                        "content": final_content,
                        "tags": draft.tags,
                    },
                )
            except ToolError as error:
                if self._is_conflict(error):
                    raise WriteError(
                        "笔记版本冲突：该笔记在读取后被修改。重新运行以读取最新版本；"
                        "需要覆盖时使用 --force。"
                    ) from error
                raise
            note = self._get_note(note_id)
            self._verify(note, final_draft, canonical_url)
            current_version = int(note.get("version") or version)
            state.put(
                canonical_url,
                note_id=note_id,
                version=current_version,
                source_hash=source_hash,
                content_hash=content_hash,
                title=draft.title,
                images_imported=self._images_imported(needs_images, image_results),
            )
            return WriteResult(
                "updated",
                note_id,
                current_version,
                "已更新现有笔记",
                image_results,
            )

        idem_suffix = f":{content_hash[:12]}" if force else ""
        idempotency_key = hashlib.sha256(
            f"muninn:web2note:v1:{parent_id}:{canonical_url}{idem_suffix}".encode("utf-8")
        ).hexdigest()
        receipt = self.call(
            "create_note",
            {
                "title": draft.title,
                "parentPlacementId": parent_id,
                "type": "text",
                "content": draft.content,
                "tags": draft.tags,
                "idempotencyKey": idempotency_key,
            },
        )
        if not isinstance(receipt, dict) or not receipt.get("id"):
            raise WriteError(f"创建笔记未返回 id：{receipt}")
        note_id = str(receipt["id"])
        final_content, image_results = (
            self._import_images(note_id, draft.content)
            if needs_images
            else (draft.content, ())
        )
        if final_content != draft.content:
            current = self._get_note(note_id)
            version = int(current.get("version") or receipt.get("version") or 0)
            self.call(
                "update_note",
                {
                    "noteId": note_id,
                    "expectedVersion": version,
                    "title": draft.title,
                    "content": final_content,
                    "tags": draft.tags,
                },
            )
        final_draft = dataclasses.replace(draft, content=final_content)
        note = self._get_note(note_id)
        self._verify(note, final_draft, canonical_url)
        current_version = int(note.get("version") or receipt.get("version") or 0)
        state.put(
            canonical_url,
            note_id=note_id,
            version=current_version,
            source_hash=source_hash,
            content_hash=content_hash,
            title=draft.title,
            images_imported=self._images_imported(needs_images, image_results),
        )
        return WriteResult(
            "created", note_id, current_version, "已创建笔记", image_results
        )

    def _needs_images(self, content: str) -> bool:
        return self.images is not None and bool(self.images.image_urls(content))

    def _import_images(
        self, note_id: str, content: str
    ) -> tuple[str, tuple[ImportedImage, ...]]:
        if self.images is None:
            return content, ()
        new_content, results = self.images.import_images(note_id, content)
        return new_content, tuple(results)

    @staticmethod
    def _images_imported(
        needs_images: bool, results: tuple[ImportedImage, ...]
    ) -> bool:
        if not needs_images:
            return True
        return bool(results) and all(item.error is None for item in results)
