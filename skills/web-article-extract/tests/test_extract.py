from __future__ import annotations

import unittest

from _util import SKILL_DIR  # noqa: F401
from web2note.extract import extract_article

FIXTURE = SKILL_DIR / "tests" / "fixtures" / "sample_article.html"


class ExtractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.html = FIXTURE.read_text(encoding="utf-8")
        self.article = extract_article(self.html, "https://example.com/test")

    def test_metadata(self) -> None:
        self.assertEqual(self.article.title, "Test Article")
        self.assertEqual(self.article.author, "Alice")
        self.assertEqual(self.article.site, "Example")
        self.assertEqual(self.article.tags, ["security", "ssh"])
        self.assertTrue(self.article.published.startswith("2026-01-02"))

    def test_body_and_noise(self) -> None:
        self.assertIn("## First section", self.article.markdown)
        self.assertIn("## Second section", self.article.markdown)
        self.assertNotIn("Navigation links", self.article.markdown)
        self.assertNotIn("Footer text", self.article.markdown)

    def test_code_block(self) -> None:
        self.assertEqual(len(self.article.code_blocks), 1)
        self.assertIn("ssh-keygen -t ed25519", self.article.code_blocks[0].text)

    def test_links_are_absolute(self) -> None:
        urls = {link.url for link in self.article.links}
        self.assertIn("https://example.com/docs", urls)
        self.assertIn("https://example.com/more", urls)

    def test_confluence_panels_preserve_type_and_body(self) -> None:
        html = self._body("""
        <div class="panel" data-macro-name="panel">
          <div class="panelContent"><p>Read the <a href="/guide">guide</a>.&#x20;</p></div>
        </div>
        <ul><li>Choose the project scope.</li></ul>
        <div class="confluence-information-macro confluence-information-macro-note"
             data-macro-name="note">
          <div class="confluence-information-macro-body"><p>Document the decision.</p></div>
        </div>
        <div class="confluence-information-macro confluence-information-macro-warning">
          <div class="confluence-information-macro-body">
            <p>Check the configuration.</p><p>Keep the previous version.</p>
          </div>
        </div>
        <div class="panel"><p>Ordinary layout content.</p></div>
        <blockquote><p>Quoted prose.</p></blockquote>
        """)
        article = extract_article(html, "https://example.com/test")
        self.assertIn("> **Info**\n>\n> Read the [guide](https://example.com/guide).", article.markdown)
        self.assertIn("\n\n- Choose the project scope.\n\n> **Note**\n>\n> Document the decision.", article.markdown)
        self.assertIn(
            "> **Warning**\n>\n> Check the configuration.\n>\n> Keep the previous version.",
            article.markdown,
        )
        self.assertIn("\n\nOrdinary layout content.\n\n> Quoted prose.", article.markdown)
        self.assertEqual([(link.text, link.url) for link in article.links], [
            ("guide", "https://example.com/guide")
        ])

    def test_json_ld_and_article_header(self) -> None:
        html = """
        <html><head>
        <title>Title | Site</title>
        <script type="application/ld+json">{
          "@type": "BlogPosting",
          "headline": "Title",
          "author": {"@type": "Person", "name": "Johanna"},
          "datePublished": "2026-11-23",
          "keywords": ["ssh", "security"]
        }</script>
        </head><body><article>
        <header><h1>Title</h1><time>November 23, 2026</time><span>5 min read</span></header>
        <p>Article body paragraph with enough characters to pass the extraction length check. It contains additional words to make the extracted text longer than two hundred characters.</p>
        <h2>Section</h2><p>More article body text for the section. This second paragraph also adds enough text to satisfy the minimum body length requirement.</p>
        <section><h2>Related posts</h2><a href="/other">Other</a></section>
        </article></body></html>
        """
        article = extract_article(html, "https://example.com/test")
        self.assertEqual(article.author, "Johanna")
        self.assertEqual(article.published, "2026-11-23")
        self.assertEqual(article.tags, ["ssh", "security"])
        self.assertNotIn("5 min read", article.markdown)
        self.assertNotIn("Related posts", article.markdown)
        self.assertNotIn("Other", article.markdown)

    @staticmethod
    def _body(extra: str) -> str:
        return f"""
        <html><head><title>Title</title></head><body><article>
        <h1>Title</h1>
        <p>This article body paragraph is long enough to satisfy the extraction
        minimum length check. It contains several sentences of ordinary prose so
        that the extracted text comfortably exceeds two hundred characters.</p>
        <p>Additional prose keeps the extracted body above the minimum length
        requirement used by the extractor after cover chrome is removed.</p>
        {extra}
        </article></body></html>
        """

    def test_image_urls_are_normalized(self) -> None:
        html = self._body(
            '<p><img src="https://example.com/posts/x/./img.png" alt="a">'
            '<img src="./img2.png" alt="b"></p>'
            '<p>Another paragraph of article body text to keep the extraction '
            "above the minimum length requirement without relying on images.</p>"
        )
        article = extract_article(html, "https://example.com/posts/x/")
        urls = {link.url for link in article.links}
        self.assertIn("https://example.com/posts/x/img.png", urls)
        self.assertIn("https://example.com/posts/x/img2.png", urls)
        self.assertFalse(any("/./" in url for url in urls))

    def test_heading_anchor_links_are_removed(self) -> None:
        html = self._body(
            '<h2 id="section"><a class="zola-anchor" href="#section">Section</a></h2>'
            "<p>Section body text that adds more prose to the extracted article "
            "and keeps the total body length above the minimum threshold.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("## Section", article.markdown)
        self.assertNotIn("](#", article.markdown)

    def test_katex_is_converted_to_tex(self) -> None:
        html = self._body(
            '<p>Inline math <span class="katex"><span class="katex-mathml">'
            '<math><semantics><annotation encoding="application/x-tex">x + y</annotation>'
            "</semantics></math></span><span class=\"katex-html\">x + y</span></span> "
            "and display math below.</p>"
            '<span class="katex-display"><span class="katex"><span class="katex-mathml">'
            '<math><semantics><annotation encoding="application/x-tex">E = mc^2</annotation>'
            "</semantics></math></span><span class=\"katex-html\">E = mc²</span></span></span>"
            "<p>Closing paragraph with enough additional article text to keep the "
            "extracted body longer than the minimum length requirement.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$x + y$", article.markdown)
        self.assertIn("$$\nE = mc^2\n$$", article.markdown)
        self.assertNotIn("katex-html", article.markdown)

    def test_mathjax_script_is_converted_to_tex(self) -> None:
        html = self._body(
            '<p>Formula:</p><script type="math/tex; mode=display">a^2 + b^2 = c^2</script>'
            "<p>Another paragraph of article prose keeps the extracted body long "
            "enough for the extraction length requirement to be satisfied.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$$\na^2 + b^2 = c^2\n$$", article.markdown)

    def test_mathml_annotation_is_converted_to_tex(self) -> None:
        html = self._body(
            '<p>Symbol <math><semantics><annotation encoding="application/x-tex">\\alpha</annotation>'
            "</semantics></math> in text.</p>"
            "<p>Additional article prose keeps the extracted body length above the "
            "minimum threshold used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$\\alpha$", article.markdown)

    def test_multiline_display_math_keeps_line_breaks(self) -> None:
        html = self._body(
            '<span class="katex-display"><span class="katex">'
            '<annotation encoding="application/x-tex">a = b\nc = d</annotation>'
            "</span></span>"
            "<p>Paragraph after the display formula with enough text to keep the "
            "extracted article above the minimum body length requirement.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$$\na = b\nc = d\n$$", article.markdown)

    def test_mobile_table_duplicate_is_removed(self) -> None:
        html = self._body(
            "<table><tr><th>Size</th><th>VRAM</th></tr>"
            "<tr><td>Small</td><td>8 GB</td></tr></table>"
            '<div class="md:hidden"><dl><dt>Small</dt><dd>8 GB</dd></dl></div>'
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertEqual(article.markdown.count("Small"), 1)
        self.assertIn("| Size | VRAM |", article.markdown)

    def test_tag_chips_are_removed(self) -> None:
        html = self._body(
            "<p>Article prose for the tag chip test, long enough to pass the "
            "minimum body length requirement of the extractor.</p>"
            '<ul><li class="rounded-pill">local LLM</li>'
            '<li class="rounded-pill">VRAM</li></ul>'
            "<ul><li>Regular item</li></ul>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertNotIn("local LLM", article.markdown)
        self.assertIn("Regular item", article.markdown)

    def test_email_protection_links_are_unwrapped(self) -> None:
        html = self._body(
            '<p>Contact <a href="https://example.com/cdn-cgi/l/email-protection#abc123">'
            "[email protected]</a> for details.</p>"
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("[email protected]", article.markdown)
        self.assertNotIn("email-protection", article.markdown)

    def test_inline_latex_delimiters_are_converted(self) -> None:
        html = self._body(
            "<p>Value \\(x^2 + 1\\) appears in the text.</p>"
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$x^2 + 1$", article.markdown)
        self.assertNotIn("\\(", article.markdown)

    def test_latex_delimiters_in_inline_code_are_untouched(self) -> None:
        html = self._body(
            "<p>Pattern <code>\\(x86\\)</code> stays literal.</p>"
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("`\\(x86\\)`", article.markdown)

    def test_literal_latex_dollars_are_preserved(self) -> None:
        html = self._body(
            "<p>Formula $x^2 + y^2$ stays in the body.</p>"
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("$x^2 + y^2$", article.markdown)

    def test_keep_reading_section_is_removed(self) -> None:
        html = self._body(
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
            '<section data-section="Keep reading"><span>Keep reading</span>'
            '<a href="/other"><img src="/thumb.png" alt="">Other story teaser</a>'
            "</section>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertNotIn("Keep reading", article.markdown)
        self.assertNotIn("Other story teaser", article.markdown)
        self.assertNotIn("https://example.com/thumb.png", {link.url for link in article.links})

    def test_header_chrome_is_removed(self) -> None:
        html = """
        <html><head><title>Title</title></head><body><article>
        <a class="back" href="/commentary">Commentary essays</a>
        <h1>Title</h1>
        <div class="meta"><span>Essay</span><span class="status">stable</span>
        <time datetime="2026-11-23">23 Nov 2026</time><span>14 min read</span></div>
        <p>This article body paragraph is long enough to satisfy the extraction
        minimum length check. It contains several sentences of ordinary prose so
        that the extracted text comfortably exceeds two hundred characters.</p>
        <p>Additional prose keeps the extracted body above the minimum length
        requirement used by the extractor after cover chrome is removed.</p>
        <p>Additional prose keeps the extracted body above the minimum length
        requirement used by the extractor after header chrome is removed.</p>
        </article></body></html>
        """
        article = extract_article(html, "https://example.com/test")
        self.assertNotIn("Commentary essays", article.markdown)
        self.assertNotIn("14 min read", article.markdown)
        self.assertNotIn("stable", article.markdown)

    def test_non_content_images_are_removed(self) -> None:
        html = self._body(
            '<p><img src="/pixel.gif" width="1" height="1" alt="">'
            '<img src="/assets/avatar.png" alt="avatar">'
            '<img src="/assets/logo.svg" alt="logo">'
            '<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" alt="">'
            '<img src="/assets/figure.png" alt="Pipeline diagram"></p>'
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        urls = {link.url for link in article.links}
        self.assertIn("https://example.com/assets/figure.png", urls)
        self.assertNotIn("https://example.com/pixel.gif", urls)
        self.assertNotIn("https://example.com/assets/avatar.png", urls)
        self.assertNotIn("https://example.com/assets/logo.svg", urls)
        self.assertNotIn("data:image/gif", article.markdown)

    def test_content_figure_with_caption_is_kept(self) -> None:
        html = self._body(
            '<figure><img src="/assets/architecture.png" alt="System architecture">'
            "<figcaption>Figure 1: Request flow.</figcaption></figure>"
            "<p>Additional prose keeps the extracted body above the minimum "
            "length requirement used by the extractor.</p>"
        )
        article = extract_article(html, "https://example.com/test")
        self.assertIn("https://example.com/assets/architecture.png", article.markdown)
        self.assertIn("Figure 1: Request flow.", article.markdown)

    def test_cover_image_before_h1_and_cover_credit_are_removed(self) -> None:
        html = """
        <html><head><title>Title</title></head><body><article>
        <img src="/assets/cover.webp" alt="Nova Reperta, c. 1600">
        <h1>Title</h1>
        <p>This article body paragraph is long enough to satisfy the extraction
        minimum length check. It contains several sentences of ordinary prose so
        that the extracted text comfortably exceeds two hundred characters.</p>
        <p>Additional prose keeps the extracted body above the minimum length
        requirement used by the extractor after cover chrome is removed.</p>
        <p>Cover: Jan Collaert I, <em>Nova Reperta</em>, c. 1600. CC0,
        <a href="https://example.com/source">source</a>.</p>
        </article></body></html>
        """
        article = extract_article(html, "https://example.com/test")
        self.assertNotIn("cover.webp", article.markdown)
        self.assertNotIn("Nova Reperta", article.markdown)
        self.assertNotIn("Cover:", article.markdown)


if __name__ == "__main__":
    unittest.main()
