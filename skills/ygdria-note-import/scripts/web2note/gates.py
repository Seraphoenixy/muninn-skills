from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .markdown_utils import (
    code_blocks,
    has_cjk,
    headings,
    inline_codes,
    links,
    paragraphs,
    split_blocks,
)

CURRENCY_RE = re.compile(
    r"(?<!\\)\$\d[\d,]*(?:\.\d+)?"
    r"(?:"
    r"\s*(?:million|billion|trillion|thousand|bn|mn|m|b|k)\b"
    r"|(?=\s+(?:[A-Za-z]|[一-鿿]))"
    r"|(?=,(?!\d))"
    r"|(?=[.;:)](?!\d))"
    r"|(?=[，。；：）])"
    r")",
    re.IGNORECASE,
)
MATH_RE = re.compile(
    r"(?<!\\)\$\$[\s\S]+?(?<!\\)\$\$|(?<!\\)\$[^$\n]+?(?<!\\)\$"
)


@dataclass
class GateReport:
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures


def _normalize_code(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).strip("\n")


def _ascii_letter_ratio(text: str) -> float:
    compact = re.sub(r"\s+", "", text)
    if not compact:
        return 0.0
    letters = sum(1 for char in compact if char.isascii() and char.isalpha())
    return letters / len(compact)


def _math_spans(markdown: str) -> list[str]:
    spans: list[str] = []
    for block in split_blocks(markdown):
        if block.kind != "text":
            continue
        # Currency amounts use the same delimiter as inline math; replace them
        # before pairing dollars so "$15 million ... $22 million" is not a formula.
        text = CURRENCY_RE.sub("CUR", block.text)
        spans.extend(match.group(0) for match in MATH_RE.finditer(text))
    return spans


def check_translation(source: str, translated: str, *, is_pdf: bool = False) -> GateReport:
    report = GateReport()

    source_headings = [(item.level, item.text) for item in headings(source)]
    translated_headings = [(item.level, item.text) for item in headings(translated)]
    if not is_pdf:
        if len(source_headings) != len(translated_headings):
            report.failures.append(
                f"标题数量不一致：原文 {len(source_headings)}，译文 {len(translated_headings)}"
            )
        else:
            source_levels = [level for level, _ in source_headings]
            translated_levels = [level for level, _ in translated_headings]
            if source_levels != translated_levels:
                report.failures.append("标题层级序列与原文不一致")
    elif len(translated_headings) < len(source_headings):
        report.warnings.append(
            f"译文标题数量少于原文：原文 {len(source_headings)}，译文 {len(translated_headings)}"
        )

    source_codes = [_normalize_code(block.text) for block in code_blocks(source)]
    translated_codes = [_normalize_code(block.text) for block in code_blocks(translated)]
    if len(source_codes) != len(translated_codes):
        report.failures.append(
            f"代码块数量不一致：原文 {len(source_codes)}，译文 {len(translated_codes)}"
        )
    else:
        for index, (left, right) in enumerate(zip(source_codes, translated_codes), start=1):
            if left != right:
                report.failures.append(f"第 {index} 个代码块内容被修改")

    source_links = Counter(item.url for item in links(source))
    translated_links = Counter(item.url for item in links(translated))
    if source_links != translated_links:
        missing = source_links - translated_links
        extra = translated_links - source_links
        details = []
        if missing:
            details.append("缺失 " + ", ".join(sorted(missing.elements())[:5]))
        if extra:
            details.append("新增 " + ", ".join(sorted(extra.elements())[:5]))
        report.failures.append("链接目标不一致：" + "；".join(details))

    if not is_pdf:
        source_inline = Counter(inline_codes(source))
        translated_inline = Counter(inline_codes(translated))
        if source_inline != translated_inline:
            missing = source_inline - translated_inline
            extra = translated_inline - source_inline
            details = []
            if missing:
                details.append("缺失 " + ", ".join(sorted(missing.elements())[:5]))
            if extra:
                details.append("新增 " + ", ".join(sorted(extra.elements())[:5]))
            report.failures.append("行内代码不一致：" + "；".join(details))

        source_math = Counter(_math_spans(source))
        translated_math = Counter(_math_spans(translated))
        if source_math != translated_math:
            missing = source_math - translated_math
            extra = translated_math - source_math
            details = []
            if missing:
                details.append("缺失 " + ", ".join(sorted(missing.elements())[:5]))
            if extra:
                details.append("新增 " + ", ".join(sorted(extra.elements())[:5]))
            report.failures.append("数学公式不一致：" + "；".join(details))

    source_paragraphs = [item for item in paragraphs(source) if re.search(r"[A-Za-z]", item)]
    translated_paragraphs = [item for item in paragraphs(translated) if item.strip()]
    if source_paragraphs and not translated_paragraphs:
        report.failures.append("译文没有正文段落")
    elif source_paragraphs and len(translated_paragraphs) < len(source_paragraphs) * 0.5:
        report.warnings.append(
            f"译文章节数明显少于原文：原文 {len(source_paragraphs)}，译文 {len(translated_paragraphs)}"
        )

    for paragraph in translated_paragraphs:
        if len(paragraph) >= 60 and _ascii_letter_ratio(paragraph) > 0.5 and not has_cjk(paragraph):
            report.warnings.append("存在未翻译段落：" + paragraph[:60].replace("\n", " "))
            break

    if source and translated:
        ratio = len(translated) / len(source)
        if ratio < 0.25 or ratio > 2.0:
            report.warnings.append(f"译文长度比例为原文的 {ratio:.2f}，需人工复核")
    return report
