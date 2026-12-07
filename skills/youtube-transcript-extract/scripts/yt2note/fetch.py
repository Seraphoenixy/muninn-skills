from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .errors import TranscriptError

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_video_id(url: str) -> str | None:
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/", 1)[0]
        return vid if _VIDEO_ID_RE.match(vid) else None
    if host in {"youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            vid = (parse_qs(parsed.query).get("v") or [""])[0]
            return vid if _VIDEO_ID_RE.match(vid) else None
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) >= 2 and parts[0] in {"shorts", "live", "embed", "v"}:
            vid = parts[1]
            return vid if _VIDEO_ID_RE.match(vid) else None
    return None


def canonical_youtube_url(url: str) -> str:
    vid = extract_video_id(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return url.strip()


def _ytdlp_command() -> list[str]:
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    return [sys.executable, "-m", "yt_dlp"]


def _pick_subtitle_file(directory: Path, langs: tuple[str, ...]) -> Path | None:
    exts = (".vtt", ".srt", ".json3")
    candidates = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in exts]
    if not candidates:
        return None
    for lang in langs:
        token = f".{lang.lower()}."
        for ext in exts:
            for cand in candidates:
                name_lower = cand.name.lower()
                if token in name_lower and cand.suffix.lower() == ext:
                    return cand
    return sorted(candidates)[0]


def fetch_with_ytdlp(
    url: str,
    *,
    langs: tuple[str, ...] = ("en", "en-US", "en-GB", "zh-Hans", "zh-CN", "zh"),
    cookies_from_browser: str | None = None,
    cookies_file: Path | None = None,
    work_dir: Path,
) -> tuple[dict, Path]:
    browser = cookies_from_browser or os.environ.get("MUNINN_YT_COOKIES_FROM_BROWSER", "").strip() or None
    cookies = cookies_file or (
        Path(os.environ["MUNINN_YT_COOKIES"]).expanduser()
        if os.environ.get("MUNINN_YT_COOKIES", "").strip()
        else None
    )

    cmd = [
        *_ytdlp_command(),
        "--skip-download",
        "--ignore-no-formats-error",
        "--write-info-json",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        ",".join(langs),
        "--sub-format",
        "vtt/srt/json3",
        "--output",
        str(work_dir / "%(id)s.%(ext)s"),
    ]
    if shutil.which("node"):
        cmd.extend(["--js-runtimes", "node"])
    if browser:
        cmd.extend(["--cookies-from-browser", browser])
    if cookies:
        cmd.extend(["--cookies", str(cookies)])
    cmd.append(url)

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as exc:
        raise TranscriptError(f"无法启动 yt-dlp：{exc}") from exc

    stderr = (proc.stderr or "").strip()
    if proc.returncode != 0:
        if "Sign in to confirm" in stderr or "cookies" in stderr.lower():
            raise TranscriptError(
                "YouTube 要求登录或人机验证，请传入 --cookies-from-browser <浏览器>、"
                "--cookies <cookies.txt>，或改用 --subtitle-file 离线处理本地字幕。"
            )
        raise TranscriptError(f"yt-dlp 执行失败：{stderr or proc.stdout}")

    info_files = list(work_dir.glob("*.info.json"))
    if not info_files:
        raise TranscriptError("yt-dlp 未生成视频元数据文件（.info.json）")
    info = json.loads(info_files[0].read_text(encoding="utf-8"))

    sub_file = _pick_subtitle_file(work_dir, langs)
    if sub_file is None:
        raise TranscriptError("该视频未提供可用的字幕或自动转写文稿")
    return info, sub_file
