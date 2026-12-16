from __future__ import annotations

from services.articles.render import (
    excerpt_markdown,
    render_markdown_for_email,
    split_blocks,
    unwrap_directives,
)

GALLERY = (
    ":::gallery\n"
    "![First](https://cdn.example/1.jpg)\n\n"
    "![Second](https://cdn.example/2.jpg)\n"
    ":::"
)
FENCE = "```python\nx = 1\n\ny = 2\n```"
ARTICLE_URL = "https://naglasupan.example/projects/p/articles/a"
PHOTO = "![88 projects on stage](https://cdn.example/photo.jpg)"


def interactive(*content: str, name: str = "school-photo-2026", colons: int = 3) -> str:
    fence = ":" * colons
    return "\n".join(
        [f'{fence}interactive{{name="{name}"}}', "\n\n".join(content), fence]
    )


def assert_sanitised_away(html: str, *fragments: str) -> None:
    for fragment in fragments:
        assert fragment not in html, f"{fragment!r} survived sanitising"


def assert_no_directive_fences(text: str) -> None:
    assert ":::" not in text, f"a directive fence survived in {text!r}"
    assert "interactive{" not in text


def assert_image_links_to(html: str, src: str, href: str) -> None:
    link = html[html.index(f'<a href="{href}"') :]
    assert link.index(f'src="{src}"') < link.index("</a>"), f"{src} is not in the link"


class TestSplitBlocks:
    def test_splits_paragraphs_on_blank_lines(self):
        assert split_blocks("One.\n\nTwo.\n\n\nThree.") == ["One.", "Two.", "Three."]

    def test_keeps_a_fence_with_blank_lines_as_one_block(self):
        assert split_blocks(f"Intro.\n\n{FENCE}\n\nOutro.") == [
            "Intro.",
            FENCE,
            "Outro.",
        ]

    def test_keeps_a_gallery_as_one_block(self):
        assert split_blocks(f"{GALLERY}\n\nAfter.") == [GALLERY, "After."]

    def test_keeps_an_interactive_block_with_several_paragraphs_as_one_block(self):
        block = interactive(PHOTO, "A caption.", "And another paragraph.")

        assert split_blocks(f"Intro.\n\n{block}\n\nOutro.") == [
            "Intro.",
            block,
            "Outro.",
        ]

    def test_a_shorter_colon_run_does_not_close_an_outer_container(self):
        block = interactive(GALLERY, "Caption.", colons=4)

        assert split_blocks(f"{block}\n\nAfter.") == [block, "After."]

    def test_an_unknown_directive_splits_like_any_paragraph(self):
        assert split_blocks(":::note\nOne.\n\nTwo.\n:::") == [
            ":::note\nOne.",
            "Two.\n:::",
        ]

    def test_tolerates_an_unclosed_fence(self):
        assert split_blocks("```\nstill code\n\nmore") == ["```\nstill code\n\nmore"]


class TestExcerptMarkdown:
    def test_returns_the_whole_body_when_short(self):
        body = "Short.\n\nAnd sweet."

        assert excerpt_markdown(body, full_max=100, excerpt_max=10) == (body, False)

    def test_cuts_on_a_block_boundary(self):
        body = "First paragraph here.\n\nSecond paragraph here.\n\nThird."

        excerpt, truncated = excerpt_markdown(body, full_max=10, excerpt_max=45)

        assert excerpt == "First paragraph here.\n\nSecond paragraph here."
        assert truncated

    def test_never_splits_a_fence(self):
        body = f"Intro.\n\n{FENCE}\n\nOutro."

        excerpt, _ = excerpt_markdown(body, full_max=10, excerpt_max=12)

        assert excerpt == "Intro."

    def test_never_splits_an_interactive_block(self):
        body = f"Intro.\n\n{interactive(PHOTO, 'Caption ' * 10)}\n\nOutro."

        excerpt, _ = excerpt_markdown(body, full_max=10, excerpt_max=20)

        assert excerpt == "Intro."

    def test_keeps_at_least_one_block(self):
        body = "A very long opening paragraph. " * 10 + "\n\nNext."

        excerpt, truncated = excerpt_markdown(body, full_max=10, excerpt_max=20)

        assert excerpt.startswith("A very long opening")
        assert truncated


class TestUnwrapDirectives:
    def test_leaves_a_body_without_directives_alone(self):
        assert unwrap_directives("One.\n\nTwo.") == "One.\n\nTwo."

    def test_an_interactive_block_becomes_its_own_content(self):
        body = f"Before.\n\n{interactive(PHOTO, 'A *caption*.')}\n\nAfter."

        assert (
            unwrap_directives(body) == f"Before.\n\n{PHOTO}\n\nA *caption*.\n\nAfter."
        )

    def test_links_interactive_images_to_the_article(self):
        unwrapped = unwrap_directives(interactive(PHOTO), article_url=ARTICLE_URL)

        assert unwrapped == f"[{PHOTO}]({ARTICLE_URL})"

    def test_leaves_images_outside_an_interactive_block_unlinked(self):
        body = f"{PHOTO}\n\n{GALLERY}"

        assert ARTICLE_URL not in unwrap_directives(body, article_url=ARTICLE_URL)

    def test_leaves_image_syntax_inside_a_code_fence_unlinked(self):
        fence = f"```markdown\n{PHOTO}\n```"

        unwrapped = unwrap_directives(interactive(fence), article_url=ARTICLE_URL)

        assert unwrapped == fence

    def test_unwraps_a_gallery_nested_in_an_interactive_block(self):
        body = interactive(GALLERY, colons=4)

        unwrapped = unwrap_directives(body)

        assert_no_directive_fences(unwrapped)
        assert (
            unwrapped
            == "![First](https://cdn.example/1.jpg)\n\n![Second](https://cdn.example/2.jpg)"
        )

    def test_an_empty_interactive_block_disappears(self):
        assert (
            unwrap_directives(f"Before.\n\n{interactive()}\n\nAfter.")
            == "Before.\n\nAfter."
        )


class TestRenderMarkdownForEmail:
    def test_renders_basic_markdown(self):
        html = render_markdown_for_email("## Heading\n\nSome *emphasis*.")

        assert "<h2>Heading</h2>" in html
        assert "<em>emphasis</em>" in html

    def test_strips_author_style_and_class(self):
        html = render_markdown_for_email(
            '<span class="fixed inset-0" style="position:fixed">x</span>'
        )

        assert_sanitised_away(html, "position:fixed", "fixed inset-0", "class=")
        assert "<span>x</span>" in html

    def test_drops_scripts_and_javascript_links(self):
        html = render_markdown_for_email(
            "<script>bad()</script>[click](javascript:alert(1))"
        )

        assert_sanitised_away(html, "<script", "javascript:")

    def test_keeps_figure_and_figcaption(self):
        html = render_markdown_for_email(
            '<figure><img src="https://cdn.example/a.jpg" width="800" height="600">'
            "<figcaption>A caption</figcaption></figure>"
        )

        assert "<figure>" in html
        assert "<figcaption" in html
        assert_sanitised_away(html, 'width="800"', 'height="600"')

    def test_images_get_the_email_sizing_style(self):
        html = render_markdown_for_email("![alt](https://cdn.example/a.jpg)")

        assert 'src="https://cdn.example/a.jpg"' in html
        assert "max-width:100%" in html

    def test_code_fence_gets_inline_styles_and_no_token_classes(self):
        html = render_markdown_for_email(FENCE)

        assert "<pre style=" in html
        assert_sanitised_away(html, "class=")

    def test_tables_get_borders(self):
        html = render_markdown_for_email("| a | b |\n|---|---|\n| 1 | 2 |")

        assert "<table style=" in html
        assert "<td style=" in html

    def test_flattens_a_gallery_to_stacked_images(self):
        html = render_markdown_for_email(f"Before.\n\n{GALLERY}\n\nAfter.")

        assert html.count("<img") == 2
        assert "https://cdn.example/1.jpg" in html
        assert "https://cdn.example/2.jpg" in html
        assert ":::" not in html

    def test_renders_an_interactive_block_as_its_content(self):
        body = f"Before.\n\n{interactive(PHOTO, 'A caption.', 'More text.')}\n\nAfter."

        html = render_markdown_for_email(body)

        assert_no_directive_fences(html)
        assert 'src="https://cdn.example/photo.jpg"' in html
        assert "<p>A caption.</p>" in html
        assert "<p>More text.</p>" in html

    def test_an_interactive_picture_links_to_the_article(self):
        html = render_markdown_for_email(
            interactive(PHOTO),
            article_url=ARTICLE_URL,
            image_urls={"https://cdn.example/photo.jpg": "https://cdn.example/med.jpg"},
        )

        assert_image_links_to(html, "https://cdn.example/med.jpg", ARTICLE_URL)

    def test_substitutes_image_urls(self):
        html = render_markdown_for_email(
            "![a](https://cdn.example/orig.jpg)",
            image_urls={"https://cdn.example/orig.jpg": "https://cdn.example/med.jpg"},
        )

        assert 'src="https://cdn.example/med.jpg"' in html
        assert "orig.jpg" not in html

    def test_leaves_unknown_image_urls_alone(self):
        html = render_markdown_for_email(
            "![a](https://cdn.example/other.jpg)",
            image_urls={"https://cdn.example/orig.jpg": "https://cdn.example/med.jpg"},
        )

        assert 'src="https://cdn.example/other.jpg"' in html
