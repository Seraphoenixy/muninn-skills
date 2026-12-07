from __future__ import annotations

import re
from dataclasses import dataclass

from .clean import Paragraph

MAX_SECTION_CHARS = 6000
_DESC_CHAPTER_RE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:\[)?((?:\d+:)?\d{1,2}:\d{2})(?:\])?(?:\([^)]+\))?\s+(.+?)\s*$"
)


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str


@dataclass(frozen=True)
class Section:
    index: int
    heading_path: tuple[str, ...]
    markdown: str
    char_count: int


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _parse_short_ts(ts: str) -> float:
    parts = [int(p) for p in ts.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0] * 3600 + parts[1] * 60 + parts[2]


def extract_chapters(info: dict | None) -> list[Chapter]:
    if not info:
        return []
    raw_chapters = info.get("chapters")
    if isinstance(raw_chapters, list) and raw_chapters:
        chapters: list[Chapter] = []
        for item in raw_chapters:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            start = item.get("start_time")
            if title and start is not None:
                chapters.append(Chapter(start=float(start), title=title))
        if chapters:
            return sorted(chapters, key=lambda c: c.start)

    description = str(info.get("description") or "")
    parsed: list[Chapter] = []
    for line in description.splitlines():
        match = _DESC_CHAPTER_RE.match(line)
        if not match:
            continue
        start = _parse_short_ts(match.group(1))
        title = match.group(2).strip(" -–—:")
        if title:
            parsed.append(Chapter(start=start, title=title))
    if len(parsed) >= 2:
        return sorted(parsed, key=lambda c: c.start)
    return []


def _split_paragraphs_by_size(
    heading: str | None,
    heading_path: tuple[str, ...],
    paras: list[str],
    max_chars: int,
) -> list[tuple[tuple[str, ...], str]]:
    if not paras:
        return []
    chunks: list[tuple[tuple[str, ...], str]] = []
    current: list[str] = [heading] if heading else []
    for para in paras:
        candidate = "\n\n".join(current + [para])
        if len(current) > (1 if heading and len(chunks) == 0 else 0) and len(candidate) > max_chars:
            chunks.append((heading_path, "\n\n".join(current) + "\n"))
            current = [para]
        else:
            current.append(para)
    if current:
        chunks.append((heading_path, "\n\n".join(current) + "\n"))
    return chunks


def build_sections(
    paragraphs: list[Paragraph],
    chapters: list[Chapter],
    *,
    video_title: str,
    max_chars: int = MAX_SECTION_CHARS,
) -> list[Section]:
    if not paragraphs:
        return []
    raw_chunks: list[tuple[tuple[str, ...], str]] = []

    if not chapters:
        raw_chunks.extend(
            _split_paragraphs_by_size(
                None,
                (video_title,),
                [p.text for p in paragraphs],
                max_chars,
            )
        )
    else:
        intro: list[str] = []
        grouped: list[list[str]] = [[] for _ in chapters]
        for para in paragraphs:
            if para.start < chapters[0].start:
                intro.append(para.text)
                continue
            target_idx = 0
            for idx, ch in enumerate(chapters):
                if para.start >= ch.start:
                    target_idx = idx
                else:
                    break
            grouped[target_idx].append(para.text)

        if intro:
            raw_chunks.extend(
                _split_paragraphs_by_size(
                    "## 开场",
                    (video_title, "开场"),
                    intro,
                    max_chars,
                )
            )
        for ch, paras in zip(chapters, grouped):
            if not paras:
                continue
            label = f"{format_timestamp(ch.start)} {ch.title}"
            raw_chunks.extend(
                _split_paragraphs_by_size(
                    f"## {label}",
                    (video_title, label),
                    paras,
                    max_chars,
                )
            )

    return [
        Section(index=idx, heading_path=path, markdown=md, char_count=len(md))
        for idx, (path, md) in enumerate(raw_chunks)
    ]
