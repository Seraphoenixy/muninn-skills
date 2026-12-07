from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

import requests

from .config import DEFAULT_USER_AGENT
from .errors import ImageError

IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((\S+?)(?:\s+\"[^\"]*\")?\)")
MAX_BYTES = 20 * 1024 * 1024
ALLOWED_MIME = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml")
EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
}


@dataclass(frozen=True)
class ImportedImage:
    source_url: str
    attachment_url: str | None
    error: str | None = None


def detect_mime(data: bytes) -> str | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    text = data[: 64 * 1024].decode("utf-8", errors="replace").lstrip("﻿")
    while True:
        previous = text
        text = re.sub(r"^\s*<\?[^?]*\?>\s*", "", text)
        text = re.sub(r"^\s*<!--[\s\S]*?-->\s*", "", text)
        text = re.sub(r"^\s*<!DOCTYPE\s+svg[^>]*>\s*", "", text, flags=re.IGNORECASE)
        if text == previous:
            break
    if re.match(r"^\s*<svg(?:\s|>)", text, flags=re.IGNORECASE):
        return "image/svg+xml"
    return None


def _filename_for(url: str, mime: str) -> str:
    name = unquote(urlparse(url).path.rsplit("/", 1)[-1])
    name = re.sub(r"[\\/\x00-\x1f]", "-", name).strip() or "image"
    if len(name) > 255:
        stem, dot, suffix = name.rpartition(".")
        name = (stem[: 250] + dot + suffix[:4]) if dot else name[:255]
    if "." not in name:
        name += EXTENSIONS.get(mime, "")
    return name


class ImageImporter:
    def __init__(
        self,
        base_url: str,
        *,
        session: requests.Session | None = None,
        timeout: int = 30,
        local_dir: Path | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.timeout = timeout
        self.local_dir = local_dir

    def image_urls(self, content: str) -> list[str]:
        urls: list[str] = []
        for match in IMAGE_RE.finditer(content):
            ref = match.group(2)
            if ref.lower().startswith(("http://", "https://")):
                urls.append(ref)
            elif self.local_dir is not None and not ref.startswith(("/", "api/", "etapi/")):
                candidate = (self.local_dir / ref).resolve()
                if candidate.is_file():
                    urls.append(ref)
        return urls

    def import_images(
        self, note_id: str, content: str
    ) -> tuple[str, list[ImportedImage]]:
        results: list[ImportedImage] = []
        mapping: dict[str, str] = {}
        for url in dict.fromkeys(self.image_urls(content)):
            try:
                filename, data = self._download(url)
                mapping[url] = self._upload(note_id, filename, data)
                results.append(ImportedImage(url, mapping[url]))
            except (ImageError, requests.RequestException) as exc:
                results.append(ImportedImage(url, None, str(exc)))
            except Exception as exc:  # noqa: BLE001 - report per-image failures
                results.append(ImportedImage(url, None, str(exc)))
        if not mapping:
            return content, results

        def replace(match: re.Match) -> str:
            url = match.group(2)
            return f"![{match.group(1)}]({mapping.get(url, url)})"

        return IMAGE_RE.sub(replace, content), results

    def _download(self, url: str) -> tuple[str, bytes]:
        if self.local_dir is not None and not url.lower().startswith(("http://", "https://")):
            local_file = (self.local_dir / url).resolve()
            if not local_file.is_file():
                raise ImageError(f"本地图片不存在：{local_file}")
            data = local_file.read_bytes()
            if not data:
                raise ImageError(f"图片为空：{url}")
            if len(data) > MAX_BYTES:
                raise ImageError(f"图片超过 20 MiB：{url}")
            mime = detect_mime(data)
            if mime not in ALLOWED_MIME:
                raise ImageError(f"不支持的图片格式：{url}（{mime or '未知'}）")
            return local_file.name, data
        response = self.session.get(
            url,
            timeout=self.timeout,
            headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "image/*"},
            allow_redirects=True,
        )
        if response.status_code >= 400:
            raise ImageError(f"下载图片失败：{url}（HTTP {response.status_code}）")
        data = response.content
        if not data:
            raise ImageError(f"图片为空：{url}")
        if len(data) > MAX_BYTES:
            raise ImageError(f"图片超过 20 MiB：{url}")
        mime = detect_mime(data)
        if mime not in ALLOWED_MIME:
            raise ImageError(f"不支持的图片格式：{url}（{mime or '未知'}）")
        return _filename_for(url, mime), data

    def _upload(self, note_id: str, filename: str, data: bytes) -> str:
        url = f"{self.base_url}/etapi/notes/{note_id}/images"
        response = self.session.post(
            url,
            json={
                "filename": filename,
                "dataBase64": base64.b64encode(data).decode("ascii"),
            },
            headers={
                "Content-Type": "application/json",
                "X-Ygdria-External-Access": "1",
            },
            timeout=self.timeout,
        )
        if response.status_code in {401, 403}:
            raise ImageError(
                "Ygdria 外部访问不可用：请在桌面设置中开启 AI 与外部访问"
            )
        if response.status_code >= 400:
            detail = response.text[:200]
            raise ImageError(
                f"上传图片失败：{filename}（HTTP {response.status_code}：{detail}）"
            )
        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("url"):
            raise ImageError(f"上传图片未返回地址：{filename}")
        return str(payload["url"])
