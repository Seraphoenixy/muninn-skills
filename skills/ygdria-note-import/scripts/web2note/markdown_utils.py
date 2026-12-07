from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
INLINE_CODE_RE = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")


@dataclass(frozen=True)
class Block:
    kind: str
    text: str
    info: str = ""


@dataclass(frozen=True)
class CodeBlock:
    info: str
    text: str


@dataclass(frozen=True)
class LinkRef:
    text: str
    url: str
    image: bool


@dataclass(frozen=True)
class Heading:
    level: int
    text: str


def split_blocks(markdown: str) -> list[Block]:
    lines = markdown.splitlines()
    blocks: list[Block] = []
    text_lines: list[str] = []
    index = 0

    def flush_text() -> None:
        if text_lines:
            blocks.append(Block("text", "\n".join(text_lines)))
            text_lines.clear()

    while index < len(lines):
        match = FENCE_RE.match(lines[index])
        if not match:
            text_lines.append(lines[index])
            index += 1
            continue

        flush_text()
        fence = match.group(1)
        info = match.group(2).strip()
        index += 1
        code_lines: list[str] = []
        while index < len(lines):
            closing = FENCE_RE.match(lines[index])
            if (
                closing
                and closing.group(1)[0] == fence[0]
                and len(closing.group(1)) >= len(fence)
                and not closing.group(2).strip()
            ):
                index += 1
                break
            code_lines.append(lines[index])
            index += 1
        blocks.append(Block("code", "\n".join(code_lines), info))

    flush_text()
    return blocks


def code_blocks(markdown: str) -> list[CodeBlock]:
    return [CodeBlock(block.info, block.text) for block in split_blocks(markdown) if block.kind == "code"]


def headings(markdown: str) -> list[Heading]:
    result: list[Heading] = []
    for block in split_blocks(markdown):
        if block.kind != "text":
            continue
        for line in block.text.splitlines():
            match = HEADING_RE.match(line)
            if match:
                result.append(Heading(len(match.group(1)), match.group(2).strip()))
    return result


def links(markdown: str) -> list[LinkRef]:
    result: list[LinkRef] = []
    for block in split_blocks(markdown):
        if block.kind != "text":
            continue
        for match in LINK_RE.finditer(block.text):
            result.append(
                LinkRef(
                    text=match.group(2),
                    url=match.group(3),
                    image=bool(match.group(1)),
                )
            )
    return result


def inline_codes(markdown: str) -> list[str]:
    result: list[str] = []
    for block in split_blocks(markdown):
        if block.kind != "text":
            continue
        result.extend(match.group(1) for match in INLINE_CODE_RE.finditer(block.text))
    return result


def paragraphs(markdown: str) -> list[str]:
    result: list[str] = []
    for block in split_blocks(markdown):
        if block.kind != "text":
            continue
        chunk: list[str] = []
        for line in block.text.splitlines() + [""]:
            if line.strip():
                chunk.append(line)
                continue
            if chunk:
                text = "\n".join(chunk).strip()
                if text and not all(HEADING_RE.match(item) for item in chunk):
                    result.append(text)
                chunk = []
    return result


def normalize_markdown(markdown: str) -> str:
    text = markdown.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def strip_leading_h1(markdown: str) -> str:
    blocks = split_blocks(markdown)
    if not blocks or blocks[0].kind != "text":
        return markdown
    lines = blocks[0].text.splitlines()
    first = next((index for index, line in enumerate(lines) if line.strip()), None)
    if first is None or not re.match(r"^#\s+", lines[first]):
        return markdown
    del lines[first]
    rebuilt = "\n".join(lines)
    rest = blocks[1:]
    pieces = [rebuilt] if rebuilt.strip() else []
    for block in rest:
        if block.kind == "code":
            fence = "```"
            pieces.append(f"{fence}{block.info}\n{block.text}\n{fence}")
        else:
            pieces.append(block.text)
    return normalize_markdown("\n\n".join(pieces))


def strip_outer_fence(text: str) -> str:
    blocks = split_blocks(text)
    if len(blocks) == 1 and blocks[0].kind == "code":
        return blocks[0].text.strip()
    return text.strip()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def has_cjk(text: str) -> bool:
    return any("一" <= char <= "鿿" for char in text)
