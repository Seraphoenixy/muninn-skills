from __future__ import annotations

import html
import re
from dataclasses import dataclass

from .parse import Cue

_INLINE_TAG_RE = re.compile(r"<(?:\d{1,2}:\d{2}(?::\d{2})?\.\d{1,3}|/?[a-zA-Z][^>]*)>")
_SOUND_EFFECT_RE = re.compile(
    r"^(?:\[(?:music|applause|laughter|cheering|silence|inaudible|音乐|掌声|笑声)\]|"
    r"\((?:music|applause|laughter|cheering|silence|inaudible)\))$",
    re.IGNORECASE,
)
_SENTENCE_END_RE = re.compile(r"[.!?。？！][\"”’\)\]]*$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")


@dataclass(frozen=True)
class Paragraph:
    start: float
    end: float
    text: str


def clean_cue_text(raw_text: str) -> str:
    text = html.unescape(raw_text)
    text = _INLINE_TAG_RE.sub("", text)
    lines: list[str] = []
    for line in text.splitlines():
        stripped = re.sub(r"\s+", " ", line).strip()
        if not stripped or _SOUND_EFFECT_RE.match(stripped):
            continue
        lines.append(stripped)
    return " ".join(lines).strip()


def _dedupe_line_pair(prev_lines: list[str], curr_lines: list[str]) -> list[str]:
    """Return only the new lines/suffix from curr_lines not already in prev_lines."""
    if not prev_lines:
        return curr_lines
    prev_joined = " ".join(prev_lines)
    curr_joined = " ".join(curr_lines)
    if curr_joined == prev_joined or prev_joined.endswith(curr_joined):
        return []
    if curr_joined.startswith(prev_joined):
        tail = curr_joined[len(prev_joined) :].strip()
        return [tail] if tail else []

    # Check line-level overlap (e.g. rolling 2-line YouTube VTT captions)
    max_overlap = min(len(prev_lines), len(curr_lines))
    for k in range(max_overlap, 0, -1):
        if prev_lines[-k:] == curr_lines[:k]:
            return curr_lines[k:]

    # Check word-level suffix/prefix overlap
    prev_words = prev_joined.split()
    curr_words = curr_joined.split()
    max_w = min(len(prev_words), len(curr_words), 12)
    for k in range(max_w, 2, -1):
        if prev_words[-k:] == curr_words[:k]:
            tail = " ".join(curr_words[k:]).strip()
            return [tail] if tail else []

    return curr_lines


def deduplicate_cues(cues: list[Cue]) -> list[Cue]:
    """Clean inline tags and remove rolling duplicate lines across consecutive cues."""
    cleaned: list[Cue] = []
    prev_lines: list[str] = []
    for cue in cues:
        raw_lines = []
        for line in html.unescape(_INLINE_TAG_RE.sub("", cue.text)).splitlines():
            s = re.sub(r"\s+", " ", line).strip()
            if s and not _SOUND_EFFECT_RE.match(s):
                raw_lines.append(s)
        if not raw_lines:
            continue
        novel_lines = _dedupe_line_pair(prev_lines, raw_lines)
        prev_lines = raw_lines
        novel_text = " ".join(novel_lines).strip()
        if novel_text:
            cleaned.append(Cue(start=cue.start, end=cue.end, text=novel_text))
    return cleaned


def merge_paragraphs(
    cues: list[Cue],
    *,
    gap_seconds: float = 2.5,
    min_chars: int = 240,
    max_chars: int = 650,
) -> list[Paragraph]:
    """Merge consecutive deduplicated cues into readable paragraphs."""
    if not cues:
        return []
    paragraphs: list[Paragraph] = []
    buf_parts: list[str] = []
    para_start = cues[0].start
    para_end = cues[0].end
    prev_end = cues[0].end

    def flush() -> None:
        nonlocal buf_parts
        if buf_parts:
            text = re.sub(r"\s+", " ", " ".join(buf_parts)).strip()
            if text:
                paragraphs.append(Paragraph(start=para_start, end=para_end, text=text))
            buf_parts = []

    for idx, cue in enumerate(cues):
        text = cue.text.strip()
        if not text:
            continue
        speaker_break = text.startswith(">>")
        if speaker_break:
            text = text.lstrip(">").strip()
            if not text:
                continue
        gap_break = idx > 0 and (cue.start - prev_end) >= gap_seconds

        if buf_parts and (speaker_break or gap_break):
            flush()
            para_start = cue.start

        if not buf_parts:
            para_start = cue.start
        buf_parts.append(text)
        para_end = cue.end
        prev_end = cue.end

        joined_len = sum(len(p) for p in buf_parts) + max(0, len(buf_parts) - 1)
        if joined_len >= max_chars or (
            joined_len >= min_chars and _SENTENCE_END_RE.search(text)
        ):
            flush()

    flush()
    return paragraphs


def detect_language(text: str) -> str:
    cjk_count = len(_CJK_RE.findall(text))
    latin_count = len(_LATIN_RE.findall(text))
    total = cjk_count + latin_count
    if cjk_count >= 20 and (total == 0 or cjk_count / total >= 0.2):
        return "zh"
    return "en"
