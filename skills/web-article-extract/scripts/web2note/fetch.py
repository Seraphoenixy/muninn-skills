from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) muninn-skills/0.1"
)
from .errors import FetchError

MAX_BYTES = 8 * 1024 * 1024
TRACKING_PARAMS = {"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid"}


@dataclass(frozen=True)
class FetchResult:
    requested_url: str
    final_url: str
    canonical_url: str
    html: str
    content_type: str


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise FetchError(f"不是有效的网页地址：{url}")
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    query.sort()
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path or "/",
            parsed.params,
            urlencode(query, doseq=True),
            "",
        )
    )


def fetch_url(url: str, timeout: int = 25) -> FetchResult:
    canonical = canonicalize_url(url)
    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.8,zh-CN;q=0.6",
    }
    try:
        response = requests.get(
            canonical,
            headers=headers,
            timeout=timeout,
            allow_redirects=True,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise FetchError(f"抓取失败：{canonical}（{exc}）") from exc

    content_type = response.headers.get("content-type", "").lower()
    if content_type and "html" not in content_type and "xml" not in content_type:
        raise FetchError(f"目标不是 HTML 页面：{content_type or '未知类型'}")
    if len(response.content) > MAX_BYTES:
        raise FetchError(f"页面超过 {MAX_BYTES // (1024 * 1024)} MB，未处理")

    html = response.text
    if not html or not html.strip():
        raise FetchError(f"页面为空：{canonical}")
    return FetchResult(
        requested_url=url,
        final_url=response.url,
        canonical_url=canonicalize_url(response.url),
        html=html,
        content_type=content_type,
    )


def read_html_file(path: str | Path, url: str) -> FetchResult:
    file_path = Path(path)
    if not file_path.exists():
        raise FetchError(f"HTML 文件不存在：{file_path}")
    try:
        html = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise FetchError(f"HTML 文件读取失败：{file_path}（{exc}）") from exc
    canonical = canonicalize_url(url)
    return FetchResult(
        requested_url=url,
        final_url=url,
        canonical_url=canonical,
        html=html,
        content_type="text/html",
    )
