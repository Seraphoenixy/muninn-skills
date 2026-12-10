from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit

import markdownify
from bs4 import BeautifulSoup

from .errors import ExtractionError
from .markdown_utils import (
    FENCE_RE,
    CodeBlock,
    Heading,
    LinkRef,
    code_blocks,
    headings,
    links,
    normalize_markdown,
)

LATEX_INLINE_RE = re.compile(r"\\\((.+?)\\\)")
INLINE_CODE_SPLIT_RE = re.compile(r"(`+[^`]*?`+)")

NOISE_TAGS = [
    "script",
    "style",
    "noscript",
    "svg",
    "form",
    "button",
    "iframe",
    "nav",
    "aside",
    "footer",
]
NOISE_PATTERN = re.compile(
    r"(?:^|[-_\s])(?:"
    r"share|social|comment|related|recommend|advert|sponsor|newsletter|"
    r"subscribe|breadcrumb|breadcrumbs|crumbs|pagination|pager|toolbar|sidebar|"
    r"more-reading|keep-reading|read-next|read-more|post-nav|post-navigation|"
    r"cookie|consent|popup|modal|paywall|banner|promo|"
    r"byline|dateline|read-time|reading-time|post-meta|entry-meta|"
    r"author-bio|author-box|about-author|tag-list|taglist|tags|"
    r"toc|table-of-contents"
    r")(?:$|[-_\s])",
    re.IGNORECASE,
)
RELATED_HEADING = re.compile(
    r"^(related posts?|related articles?|read more|more posts|more stories|"
    r"keep reading|read next|you might also like|recommended( posts| articles)?|"
    r"more from .+)\s*$",
    re.IGNORECASE,
)
RELATED_SECTION = re.compile(
    r"^(keep reading|related( posts?| articles?)?|recommended( posts?| articles?)?|"
    r"read next|more posts|more stories|more articles|you might also like)\s*$",
    re.IGNORECASE,
)
NON_CONTENT_IMAGE = re.compile(
    r"(?:^|[/._-])(pixel|beacon|tracker|tracking|spacer|avatar|logo|icon|"
    r"emoji|badge|sprite|favicon|gravatar)(?:[/._-]|$)",
    re.IGNORECASE,
)
GENERIC_IMAGE_ALT = {
    "",
    "image",
    "photo",
    "picture",
    "thumbnail",
    "thumb",
    "icon",
    "logo",
    "avatar",
    "cover",
    "banner",
    "illustration",
}
MAIN_SELECTORS = [
    "article",
    "main",
    "[role='main']",
    ".post-content",
    ".entry-content",
    ".article-content",
    ".post-body",
    "#content",
]
CONFLUENCE_PANEL_LABELS = {
    "panel": "Info",
    "info": "Info",
    "note": "Note",
    "tip": "Tip",
    "warning": "Warning",
}


@dataclass(frozen=True)
class Article:
    url: str
    canonical_url: str
    title: str
    author: str | None
    published: str | None
    site: str | None
    tags: list[str]
    markdown: str
    headings: list[Heading]
    code_blocks: list[CodeBlock]
    links: list[LinkRef]
    language: str = "en"


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_URL_RE = re.compile(r"https?://\S+")


def detect_language(markdown: str, html_lang: str | None = None) -> str:
    """Detect whether the extracted article body is Chinese ('zh') or English ('en')."""
    stripped = FENCE_RE.sub(" ", markdown)
    stripped = INLINE_CODE_SPLIT_RE.sub(" ", stripped)
    stripped = _URL_RE.sub(" ", stripped)
    cjk_count = len(_CJK_RE.findall(stripped))
    latin_count = len(_LATIN_RE.findall(stripped))
    total = cjk_count + latin_count
    if cjk_count >= 20 and (total == 0 or cjk_count / total >= 0.2):
        return "zh"
    if html_lang and html_lang.lower().startswith("zh") and cjk_count >= 10:
        return "zh"
    return "en"


def _meta(soup: BeautifulSoup, *, prop: str | None = None, name: str | None = None) -> str | None:
    if prop:
        tag = soup.find("meta", attrs={"property": prop})
        if tag and tag.get("content"):
            return str(tag["content"]).strip()
    if name:
        tag = soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            return str(tag["content"]).strip()
    return None


def _strip_site_suffix(title: str, site: str | None) -> str:
    cleaned = title.strip()
    if site:
        for separator in (" | ", " - ", " — ", " · "):
            suffix = f"{separator}{site}"
            if cleaned.endswith(suffix):
                return cleaned[: -len(suffix)].strip()
    return cleaned


def _json_ld_objects(soup: BeautifulSoup) -> list[dict]:
    objects: list[dict] = []
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                objects.append(item)
                stack.extend(
                    value for value in item.values() if isinstance(value, (dict, list))
                )
            elif isinstance(item, list):
                stack.extend(item)
    return objects


def _ld_name(value) -> str | None:
    if isinstance(value, dict):
        name = value.get("name")
        return str(name).strip() if name else None
    if isinstance(value, list):
        for item in value:
            name = _ld_name(item)
            if name:
                return name
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _ld_author(soup: BeautifulSoup) -> str | None:
    for obj in _json_ld_objects(soup):
        author = obj.get("author")
        name = _ld_name(author)
        if name:
            return name
    for obj in _json_ld_objects(soup):
        if obj.get("@type") == "Person":
            name = obj.get("name")
            if name:
                return str(name).strip()
    return None


def _ld_date(soup: BeautifulSoup) -> str | None:
    for obj in _json_ld_objects(soup):
        value = obj.get("datePublished")
        if value:
            return str(value).strip()
    return None


def _ld_keywords(soup: BeautifulSoup) -> list[str]:
    for obj in _json_ld_objects(soup):
        keywords = obj.get("keywords")
        if isinstance(keywords, str):
            return [item.strip() for item in keywords.split(",") if item.strip()]
        if isinstance(keywords, list):
            return [str(item).strip() for item in keywords if str(item).strip()]
    return []


def _ld_headline(soup: BeautifulSoup) -> str | None:
    for obj in _json_ld_objects(soup):
        headline = obj.get("headline")
        if headline:
            return str(headline).strip()
    return None


def _pick_main(soup: BeautifulSoup):
    candidates = []
    for selector in MAIN_SELECTORS:
        candidates.extend(soup.select(selector))
    if not candidates:
        return soup.body or soup
    best = max(candidates, key=lambda element: len(element.get_text(" ", strip=True)))
    if len(best.get_text(" ", strip=True)) < 200 and soup.body:
        return soup.body
    return best


def _remove_noise(root) -> None:
    for tag in list(root.find_all(NOISE_TAGS)):
        tag.decompose()
    for tag in list(root.find_all(True)):
        if getattr(tag, "decomposed", False) or tag.attrs is None:
            continue
        if tag.get("role") == "navigation" or tag.get("aria-hidden") == "true":
            tag.decompose()
            continue
        data_section = str(tag.get("data-section") or "").strip()
        if data_section and RELATED_SECTION.match(data_section):
            tag.decompose()
            continue
        label = str(tag.get("aria-label") or "").strip()
        if label and RELATED_SECTION.match(label):
            tag.decompose()
            continue
        class_text = " ".join(tag.get("class", []))
        ident = tag.get("id", "")
        if NOISE_PATTERN.search(class_text) or NOISE_PATTERN.search(ident):
            tag.decompose()

    for header in list(root.find_all("header")):
        if getattr(header, "decomposed", False):
            continue
        if header.find("h1"):
            header.decompose()

    for heading in list(root.find_all(re.compile(r"^h[1-6]$"))):
        if getattr(heading, "decomposed", False):
            continue
        text = heading.get_text(" ", strip=True)
        if not RELATED_HEADING.match(text):
            continue
        container = heading.find_parent(["section", "aside"])
        if container is not None and container is not root:
            container.decompose()
        else:
            heading.decompose()


def _remove_header_chrome(root) -> None:
    """Drop category/back links, pre-H1 cover images, bylines and reading-time rows."""
    first_h1 = root.find("h1")
    if first_h1 is not None:
        for anchor in first_h1.find_all_previous("a"):
            if getattr(anchor, "decomposed", False):
                continue
            if "back" in (anchor.get("class") or []):
                anchor.decompose()
        for media in first_h1.find_all_previous(["figure", "img"]):
            if getattr(media, "decomposed", False) or media.parent is None:
                continue
            media.decompose()
    first_h2 = root.find("h2")
    before_first_h2 = (
        {id(node) for node in first_h2.find_all_previous(True)}
        if first_h2 is not None
        else set()
    )
    for tag in list(root.find_all(True)):
        if getattr(tag, "decomposed", False) or tag.attrs is None:
            continue
        classes = [str(item).lower() for item in (tag.get("class") or [])]
        if "meta" not in classes:
            continue
        if first_h2 is not None and id(tag) not in before_first_h2:
            continue
        text = tag.get_text(" ", strip=True)
        if tag.find("time") or re.search(r"\bmin(?:ute)?s?\s+read\b", text, re.I):
            tag.decompose()


def _remove_cover_credits(root) -> None:
    """Drop trailing cover/header image credit lines (e.g. 'Cover: ... CC0')."""
    credit_re = re.compile(
        r"^(?:cover(?:\s+image)?|header\s+image|hero\s+image|"
        r"封面(?:图(?:片)?|来源)?)\s*[:：]",
        re.IGNORECASE,
    )
    for tag in list(root.find_all(["p", "div", "figcaption", "footer"])):
        if getattr(tag, "decomposed", False) or tag.parent is None:
            continue
        if tag.find(["p", "div", "article", "section"]):
            continue
        text = tag.get_text(" ", strip=True)
        if text and len(text) <= 400 and credit_re.match(text):
            tag.decompose()


def _remove_non_content_images(root) -> None:
    """Drop tracking pixels, icons, avatars and other decorative images."""
    for img in list(root.find_all("img")):
        if getattr(img, "decomposed", False) or img.parent is None:
            continue
        src = str(img.get("src") or "").strip()
        alt = str(img.get("alt") or "").strip()
        classes = " ".join(str(item) for item in (img.get("class") or []))
        if not src or src.startswith("data:"):
            img.decompose()
            continue
        if img.get("aria-hidden") == "true" or img.get("role") == "presentation":
            img.decompose()
            continue
        try:
            width = int(img.get("width") or 0)
            height = int(img.get("height") or 0)
        except (TypeError, ValueError):
            width = height = 0
        if 0 < width <= 2 and 0 < height <= 2:
            img.decompose()
            continue
        if NON_CONTENT_IMAGE.search(src) or NON_CONTENT_IMAGE.search(classes):
            img.decompose()
            continue
        if alt.lower() in GENERIC_IMAGE_ALT and NON_CONTENT_IMAGE.search(alt):
            img.decompose()


def _remove_table_mobile_duplicates(root) -> None:
    """Drop responsive copies that repeat a table for small screens."""
    for table in root.find_all("table"):
        sibling = table.find_next_sibling()
        if sibling is not None and "md:hidden" in (sibling.get("class") or []):
            sibling.decompose()


def _remove_tag_chips(root) -> None:
    """Drop trailing tag-chip lists that duplicate article metadata."""
    for item in root.find_all("ul"):
        children = item.find_all("li", recursive=False)
        if children and all(
            "rounded-pill" in (child.get("class") or []) for child in children
        ):
            item.decompose()


def _strip_email_protection(root) -> None:
    """Unwrap Cloudflare email-protection links; their fragment changes per request."""
    for anchor in list(root.find_all("a")):
        href = str(anchor.get("href") or "")
        if "/cdn-cgi/l/email-protection" in href:
            anchor.unwrap()


def _strip_heading_links(root) -> None:
    """Remove anchor wrappers that generators put inside headings."""
    for heading in root.find_all(re.compile(r"^h[1-6]$")):
        for anchor in list(heading.find_all("a")):
            anchor.unwrap()


def _tex_source(element) -> str | None:
    for annotation in element.find_all("annotation"):
        encoding = str(annotation.get("encoding") or "").lower()
        if "x-tex" in encoding:
            text = annotation.get_text().strip()
            return text or None
    return None


def _math_markup(tex: str, display: bool) -> str:
    tex = tex.strip()
    if display:
        return f"\n$$\n{tex}\n$$\n"
    return "$" + re.sub(r"\s+", " ", tex) + "$"


def _replace_math(root) -> None:
    """Turn rendered math (KaTeX, MathJax, MathML) back into TeX delimiters."""
    for element in list(root.select(".katex-display")):
        tex = _tex_source(element)
        if tex:
            element.replace_with(_math_markup(tex, True))
        else:
            element.decompose()
    for element in list(root.select(".katex")):
        if element.parent is None:
            continue
        tex = _tex_source(element)
        if tex:
            element.replace_with(_math_markup(tex, False))
        else:
            element.decompose()
    for script in list(root.find_all("script")):
        content_type = str(script.get("type") or "").lower()
        if not content_type.startswith("math/tex"):
            continue
        tex = script.get_text().strip()
        if tex:
            script.replace_with(_math_markup(tex, "display" in content_type))
        else:
            script.decompose()
    for math in list(root.find_all("math")):
        if math.parent is None:
            continue
        tex = _tex_source(math)
        if not tex:
            math.decompose()
            continue
        display = str(math.get("display") or "").lower() in {"block", "true"}
        math.replace_with(_math_markup(tex, display))


def _normalize_url(value: str) -> str:
    parsed = urlsplit(value)
    if not parsed.scheme or not parsed.netloc:
        return value
    path = parsed.path
    if path:
        had_trailing_slash = path.endswith("/")
        normalized = posixpath.normpath(path)
        if normalized == ".":
            normalized = ""
        if normalized and not normalized.startswith("/"):
            normalized = "/" + normalized
        if had_trailing_slash and normalized and not normalized.endswith("/"):
            normalized += "/"
        path = normalized
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))


def _absolutize(root, base_url: str) -> None:
    for tag in root.find_all(["a", "img"]):
        attribute = "href" if tag.name == "a" else "src"
        value = tag.get(attribute)
        if not value:
            continue
        value = value.strip()
        if value.startswith(("#", "javascript:", "mailto:", "data:")):
            continue
        tag[attribute] = _normalize_url(urljoin(base_url, value))


def _normalize_latex_delimiters(markdown: str) -> str:
    """Convert inline \\(...\\) delimiters to $...$ outside code fences."""
    lines: list[str] = []
    fenced = False
    fence_char = ""
    for line in markdown.splitlines():
        match = FENCE_RE.match(line)
        if match:
            if not fenced:
                fenced = True
                fence_char = match.group(1)[0]
            elif match.group(1)[0] == fence_char and not match.group(2).strip():
                fenced = False
            lines.append(line)
            continue
        if fenced:
            lines.append(line)
            continue
        parts = INLINE_CODE_SPLIT_RE.split(line)
        for index in range(0, len(parts), 2):
            parts[index] = LATEX_INLINE_RE.sub(
                lambda item: "$" + item.group(1).strip() + "$", parts[index]
            )
        lines.append("".join(parts))
    return "\n".join(lines)


def _preserve_confluence_panels(root, soup: BeautifulSoup) -> None:
    for panel in root.select(".confluence-information-macro, .panel[data-macro-name='panel']"):
        kind = panel.get("data-macro-name")
        if not kind:
            classes = panel.get("class", [])
            kind = next(
                (name for name in CONFLUENCE_PANEL_LABELS
                 if f"confluence-information-macro-{name}" in classes),
                None,
            )
        label = CONFLUENCE_PANEL_LABELS.get(kind)
        body = panel.find(class_=["panelContent", "confluence-information-macro-body"], recursive=False)
        if label is None or body is None:
            continue

        quote = soup.new_tag("blockquote")
        label_paragraph = soup.new_tag("p")
        bold_label = soup.new_tag("strong")
        bold_label.string = label
        label_paragraph.append(bold_label)
        quote.append(label_paragraph)

        header = panel.find(class_="panelHeader", recursive=False)
        if header is not None:
            quote.append(header.extract())
        for child in list(body.contents):
            quote.append(child)
        panel.replace_with(quote)


def extract_article(html: str, url: str, final_url: str | None = None) -> Article:
    soup = BeautifulSoup(html, "lxml")
    base_url = final_url or url

    site = _meta(soup, prop="og:site_name")
    raw_title = (
        _meta(soup, prop="og:title")
        or _ld_headline(soup)
        or _meta(soup, name="twitter:title")
        or (soup.title.get_text(strip=True) if soup.title else None)
        or (soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else None)
    )
    title = _strip_site_suffix(raw_title or "", site)
    if not title:
        raise ExtractionError("未能识别文章标题")

    author = _meta(soup, name="author") or _ld_author(soup) or _meta(soup, prop="article:author")
    published = (
        _meta(soup, prop="article:published_time")
        or _ld_date(soup)
        or _meta(soup, name="pubdate")
        or _meta(soup, name="date")
    )
    if not published:
        time_tag = soup.find("time", attrs={"datetime": True})
        if time_tag:
            published = str(time_tag["datetime"]).strip()

    tags: list[str] = []
    for tag in soup.find_all("meta", attrs={"property": "article:tag"}):
        value = (tag.get("content") or "").strip()
        if value and value not in tags:
            tags.append(value)
    if not tags:
        for value in _ld_keywords(soup):
            if value and value not in tags:
                tags.append(value)
    if not tags:
        keywords = _meta(soup, name="keywords")
        if keywords:
            for value in keywords.split(","):
                value = value.strip()
                if value and value not in tags:
                    tags.append(value)
    tags = tags[:8]

    main = _pick_main(soup)
    _replace_math(main)
    _remove_noise(main)
    _remove_header_chrome(main)
    _remove_cover_credits(main)
    _remove_non_content_images(main)
    _remove_table_mobile_duplicates(main)
    _remove_tag_chips(main)
    _strip_email_protection(main)
    _strip_heading_links(main)
    _absolutize(main, base_url)
    _preserve_confluence_panels(main, soup)

    converted = markdownify.markdownify(
        str(main),
        heading_style="ATX",
        bullets="-",
        strip=["script", "style", "noscript", "svg", "form", "button", "iframe"],
    )
    markdown = normalize_markdown(_normalize_latex_delimiters(converted))

    text_only = main.get_text(" ", strip=True)
    if len(re.sub(r"\s+", "", text_only)) < 200:
        raise ExtractionError("正文过短，可能抽取失败或页面需要 JavaScript 渲染")

    html_tag = soup.find("html")
    html_lang = str(html_tag.get("lang") or "").strip() if html_tag else None
    language = detect_language(markdown, html_lang=html_lang)

    return Article(
        url=url,
        canonical_url=url,
        title=title,
        author=author or None,
        published=published or None,
        site=site or urlparse(base_url).netloc or None,
        tags=tags,
        markdown=markdown,
        headings=headings(markdown),
        code_blocks=code_blocks(markdown),
        links=links(markdown),
        language=language,
    )
