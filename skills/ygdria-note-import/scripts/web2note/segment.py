from __future__ import annotations

import re
from dataclasses import dataclass

from .markdown_utils import FENCE_RE, HEADING_RE, normalize_markdown

MAX_SECTION_CHARS = 6000


@dataclass(frozen=True)
class Section:
    index: int
    heading_path: tuple[str, ...]
    markdown: str
    char_count: int


def _split_long(lines: list[str], max_chars: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    buffer: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        match = FENCE_RE.match(line)
        if match:
            fence = match.group(1)
            block = [line]
            index += 1
            while index < len(lines):
                block.append(lines[index])
                closing = FENCE_RE.match(lines[index])
                if (
                    closing
                    and closing.group(1)[0] == fence[0]
                    and len(closing.group(1)) >= len(fence)
                    and not closing.group(2).strip()
                ):
                    index += 1
                    break
                index += 1
            candidate = "\n".join(buffer + block)
            if buffer and len(candidate) > max_chars:
                chunks.append(buffer)
                buffer = []
            buffer.extend(block)
            if len("\n".join(buffer)) > max_chars:
                chunks.append(buffer)
                buffer = []
            continue

        buffer.append(line)
        index += 1
        if not line.strip() and len("\n".join(buffer)) > max_chars:
            chunks.append(buffer)
            buffer = []

    if buffer:
        chunks.append(buffer)
    return chunks


def split_sections(markdown: str, max_chars: int = MAX_SECTION_CHARS) -> list[Section]:
    markdown = normalize_markdown(markdown)
    lines = markdown.splitlines()

    sections: list[tuple[tuple[str, ...], list[str]]] = []
    current: list[str] = []
    heading_stack: dict[int, str] = {}
    h1_title: str | None = None
    fenced = False
    fence_char = ""

    def path_for(level: int) -> tuple[str, ...]:
        return tuple(heading_stack[key] for key in sorted(heading_stack) if key <= level)

    def flush() -> None:
        nonlocal current
        if any(line.strip() for line in current):
            sections.append((path_for(6), current))
        current = []

    index = 0
    while index < len(lines):
        line = lines[index]
        fence_match = FENCE_RE.match(line)
        if fence_match:
            if not fenced:
                fenced = True
                fence_char = fence_match.group(1)[0]
            elif fence_match.group(1)[0] == fence_char and not fence_match.group(2).strip():
                fenced = False
            current.append(line)
            index += 1
            continue

        heading = None if fenced else HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if level == 1:
                h1_title = title
                heading_stack = {1: title}
                if any(item.strip() and not HEADING_RE.match(item) for item in current):
                    flush()
                current = [line]
            elif level == 2:
                flush()
                heading_stack = {key: value for key, value in heading_stack.items() if key < 2}
                heading_stack[2] = title
                current = [line]
            else:
                heading_stack = {key: value for key, value in heading_stack.items() if key < level}
                heading_stack[level] = title
                current.append(line)
            index += 1
            continue

        current.append(line)
        index += 1

    flush()

    if not sections:
        return [Section(0, (), markdown, len(markdown))]

    result: list[Section] = []
    for path, section_lines in sections:
        text = normalize_markdown("\n".join(section_lines))
        if not text.strip():
            continue
        if len(text) <= max_chars:
            result.append(Section(len(result), path, text, len(text)))
            continue
        for chunk in _split_long(section_lines, max_chars):
            chunk_text = normalize_markdown("\n".join(chunk))
            if chunk_text.strip():
                result.append(Section(len(result), path, chunk_text, len(chunk_text)))
    return result
