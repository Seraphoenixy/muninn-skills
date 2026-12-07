from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .errors import ConfigError

APP_HOME = Path.home() / ".muninn-skills"
CONFIG_FILE = APP_HOME / "config.json"
DEFAULT_STATE_FILE = APP_HOME / "state.json"
DEFAULT_API_URL = "http://127.0.0.1:4318"
DEFAULT_TAGS = ("翻译", "网页文章")
_CALENDAR_MONTHS = (
    "一月",
    "二月",
    "三月",
    "四月",
    "五月",
    "六月",
    "七月",
    "八月",
    "九月",
    "十月",
    "十一月",
    "十二月",
)
_CALENDAR_WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def default_calendar_folder(today: date | None = None) -> str:
    """Return Ygdria calendar tree path for the given date (defaults to today)."""
    target = today or date.today()
    month_name = _CALENDAR_MONTHS[target.month - 1]
    weekday_name = _CALENDAR_WEEKDAYS[target.weekday()]
    return (
        f"日历/{target.year:04d}/"
        f"{target.month:02d} - {month_name}/"
        f"{target.day:02d} - {weekday_name}"
    )
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) muninn-skills/0.1"
)


@dataclass(frozen=True)
class YgdriaConfig:
    folder: str
    mcp_entry: Path | None
    state_file: Path
    timeout: int = 60
    api_url: str = DEFAULT_API_URL


def load_config_file(path: Path = CONFIG_FILE) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"配置文件无法读取：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件顶层必须是对象：{path}")
    return data


def _env(*names: str) -> str | None:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _nested(data: dict, section: str, key: str):
    value = data.get(section)
    if isinstance(value, dict):
        return value.get(key)
    return None


def default_mcp_entry() -> Path | None:
    configured = _env("MUNINN_YGDRIA_MCP")
    if configured:
        return Path(configured).expanduser()
    local_appdata = os.environ.get("LOCALAPPDATA")
    candidates = []
    if local_appdata:
        candidates.append(
            Path(local_appdata) / "Programs" / "@ygdriadesktop" / "resources" / "mcp" / "index.js"
        )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def ygdria_config(
    *,
    folder: str | None = None,
    mcp_entry: str | None = None,
    state_file: str | None = None,
    timeout: int | None = None,
    config: dict | None = None,
) -> YgdriaConfig:
    config = config if config is not None else load_config_file()
    configured_entry = (
        mcp_entry
        or _env("MUNINN_YGDRIA_MCP")
        or _nested(config, "ygdria", "mcp_entry")
    )
    entry = Path(configured_entry).expanduser() if configured_entry else default_mcp_entry()
    configured_state = (
        state_file
        or _env("MUNINN_STATE_FILE")
        or config.get("state_file")
        or DEFAULT_STATE_FILE
    )
    resolved_folder = (
        folder
        or _env("MUNINN_YGDRIA_FOLDER")
        or _nested(config, "ygdria", "folder")
        or default_calendar_folder()
    )
    resolved_timeout = timeout or int(
        _env("MUNINN_YGDRIA_TIMEOUT") or _nested(config, "ygdria", "timeout") or 60
    )
    resolved_api_url = (
        _env("MUNINN_YGDRIA_API_URL")
        or _nested(config, "ygdria", "api_url")
        or DEFAULT_API_URL
    ).rstrip("/")
    return YgdriaConfig(
        folder=resolved_folder,
        mcp_entry=entry,
        state_file=Path(configured_state).expanduser(),
        timeout=resolved_timeout,
        api_url=resolved_api_url,
    )
