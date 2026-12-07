from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .errors import TranscriptError

_TS_RE = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})$")
_VTT_CUE_TIME_RE = re.compile(
    r"^\s*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3})(?:\s+.*)?$"
)


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


def parse_timestamp(value: str) -> float:
    match = _TS_RE.match(value.strip())
    if not match:
        raise TranscriptError(f"无法解析字幕时间戳：{value}")
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4).ljust(3, "0")[:3])
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def parse_vtt(content: str) -> list[Cue]:
    lines = content.lstrip("\ufeff").splitlines()
    cues: list[Cue] = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")):
            if line.startswith(("NOTE", "STYLE", "REGION")):
                index += 1
                while index < len(lines) and lines[index].strip():
                    index += 1
            else:
                index += 1
            continue

        match = _VTT_CUE_TIME_RE.match(line)
        if not match:
            # Optional cue identifier line before timestamp line
            if index + 1 < len(lines) and _VTT_CUE_TIME_RE.match(lines[index + 1].strip()):
                index += 1
                continue
            index += 1
            continue

        start = parse_timestamp(match.group(1))
        end = parse_timestamp(match.group(2))
        index += 1
        text_lines: list[str] = []
        while index < len(lines) and lines[index].strip():
            text_lines.append(lines[index])
            index += 1
        raw_text = "\n".join(text_lines).strip()
        if raw_text:
            cues.append(Cue(start=start, end=end, text=raw_text))
    return cues


def parse_srt(content: str) -> list[Cue]:
    return parse_vtt(content)


def parse_json3(content: str) -> list[Cue]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise TranscriptError(f"JSON3 字幕解析失败：{exc}") from exc
    events = data.get("events")
    if not isinstance(events, list):
        raise TranscriptError("JSON3 字幕缺少 events 列表")
    cues: list[Cue] = []
    for event in events:
        if not isinstance(event, dict):
            continue
        segs = event.get("segs")
        if not isinstance(segs, list):
            continue
        text = "".join(str(seg.get("utf8") or "") for seg in segs if isinstance(seg, dict)).strip()
        if not text:
            continue
        start_ms = float(event.get("tStartMs") or 0)
        dur_ms = float(event.get("dDurationMs") or 0)
        cues.append(Cue(start=start_ms / 1000.0, end=(start_ms + dur_ms) / 1000.0, text=text))
    return cues


def parse_subtitles(content: str, fmt: str) -> list[Cue]:
    norm = fmt.lower().lstrip(".")
    if norm == "vtt":
        return parse_vtt(content)
    if norm == "srt":
        return parse_srt(content)
    if norm == "json3":
        return parse_json3(content)
    raise TranscriptError(f"不支持的字幕格式：{fmt}")
