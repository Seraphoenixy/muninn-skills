from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .errors import StateError


class StateStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._data: dict = {"version": 1, "notes": {}}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"状态文件无法读取：{self.path}（{exc}）") from exc
        if not isinstance(data, dict) or not isinstance(data.get("notes"), dict):
            raise StateError(f"状态文件结构无效：{self.path}")
        self._data = data

    def get(self, canonical_url: str) -> dict | None:
        record = self._data.get("notes", {}).get(canonical_url)
        return dict(record) if isinstance(record, dict) else None

    def put(
        self,
        canonical_url: str,
        *,
        note_id: str,
        version: int,
        source_hash: str,
        content_hash: str,
        title: str,
        images_imported: bool = False,
    ) -> None:
        self._data.setdefault("version", 1)
        self._data.setdefault("notes", {})[canonical_url] = {
            "note_id": note_id,
            "version": version,
            "source_hash": source_hash,
            "content_hash": content_hash,
            "title": title,
            "images_imported": images_imported,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, ensure_ascii=False, indent=2, sort_keys=True)
        handle = None
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=self.path.name + ".",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temp_path = Path(handle.name)
                handle.write(payload)
            os.replace(temp_path, self.path)
        except OSError as exc:
            if temp_path and temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
            raise StateError(f"状态文件写入失败：{self.path}（{exc}）") from exc
