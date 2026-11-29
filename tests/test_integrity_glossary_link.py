"""The Run Integrity panel links jargon to the reading guide (#165).

The terms in the panel (trusted, not checked, settings, and the rest) are
explained in one place: the Run Integrity section of the reading guide. The
panel gets one link, "What do these terms mean?", under the details row, that
opens that section. A visually hidden suffix names the destination so the
visible words start the accessible name. The href and the published heading id
are pinned here so a typo in the anchor fails without a live fetch. Other
evaluator panels are unchanged.
"""

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from livingproof_capability_report import core, html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_evaluator_cards import _chromium
from test_evaluator_details_row import _panels, _report
from test_integrity_verdict_band import NOT_APPLICABLE, _real_integrity

HERE = Path(__file__).parent
GUIDE_URL = "https://docs.livingprooflabs.com/reading-reports.html#run-integrity-checks-and-terms"
GUIDE_FRAGMENT = "run-integrity-checks-and-terms"
GUIDE_HEADING = "Run Integrity checks and terms"
LINK_TEXT = "What do these terms mean?"
# Visible words first, then a hidden suffix that names the destination (Art on #175).
LINK_INNER = (
    f'{LINK_TEXT}<span class="visually-hidden">'
    " Run Integrity checks and terms, in the reading guide</span>"
)
HEADING_FIXTURE = HERE / "fixtures/reading-guide/run-integrity-heading.html"


class _Ids(HTMLParser):
    """Collect element ids and the heading text of the pinned guide section."""

    def __init__(self):
        super().__init__()
        self.ids = []
        self._collect = None
        self.heading_text = ""

    def handle_starttag(self, tag, attrs):
        found = dict(attrs).get("id")
        if found:
            self.ids.append(found)
            if found == GUIDE_FRAGMENT:
                self._collect = []
        elif self._collect is not None and tag == "a":
            # Skip the permalink glyph inside the published heading.
            self._collect.append(None)

    def handle_endtag(self, tag):
        if self._collect is not None and tag == "a" and self._collect and self._collect[-1] is None:
            self._collect.pop()
        if self._collect is not None and tag == "h3":
            self.heading_text = "".join(part for part in self._collect if part)
            self._collect = None

    def handle_data(self, data):
        if self._collect is not None and (not self._collect or self._collect[-1] is not None):
            self._collect.append(data)


def _link(panel):
    found = re.search(
        r"<p class='eval-glossary'><a href='([^']*)'([^>]*)>(.*?)</a></p>",
        panel,
    )
    return found and (found.group(1), found.group(2), found.group(3))


def test_the_published_heading_fixture_still_has_the_pinned_anchor():
    """The fragment we link to must be the id on the captured published heading.

    This is the offline check for a broken anchor: a typo in the href, or a
    fixture that no longer matches the pinned heading, fails without network.
    """
    parsed = urlparse(GUIDE_URL)
    assert parsed.scheme == "https"
    assert parsed.netloc == "docs.livingprooflabs.com"
    assert parsed.path == "/reading-reports.html"
    assert parsed.fragment == GUIDE_FRAGMENT

    excerpt = HEADING_FIXTURE.read_text(encoding="utf-8")
    ids = _Ids()
    ids.feed(excerpt)
    ids.close()
    assert GUIDE_FRAGMENT in ids.ids
    assert ids.heading_text == GUIDE_HEADING


def test_the_run_integrity_panel_links_the_pinned_guide_section():
    panel = _panel(resolve_one(_real_integrity()))
    href, attrs, inner = _link(panel)
    assert href == GUIDE_URL
    assert "aria-label" not in attrs
    assert inner == LINK_INNER
    assert inner.startswith(LINK_TEXT)
    # The link sits in the quiet area with the details row, after it.
    assert "</dl><p class='eval-glossary'>" in panel
    assert panel.rstrip().endswith("</a></p></div>")


def test_an_ungraded_integrity_panel_still_gets_the_link():
    panel = _panel(resolve_one(NOT_APPLICABLE))
    href, attrs, inner = _link(panel)
    assert href == GUIDE_URL
    assert "aria-label" not in attrs
    assert inner == LINK_INNER
    assert inner.startswith(LINK_TEXT)


def test_other_evaluator_panels_do_not_get_the_glossary_link():
    panels = _panels(core.render(_report(), "html"))
    assert set(panels) == {"Scenario", "Run Integrity", "Health"}
    href, attrs, inner = _link(panels["Run Integrity"])
    assert href == GUIDE_URL
    assert "aria-label" not in attrs
    assert inner == LINK_INNER
    assert inner.startswith(LINK_TEXT)
    for title in ("Scenario", "Health"):
        assert _link(panels[title]) is None
        assert "eval-glossary" not in panels[title]
        assert LINK_TEXT not in panels[title]
        assert GUIDE_URL not in panels[title]
        assert panels[title].rstrip().endswith("</dl></div>")


def test_the_glossary_style_is_plain_text_with_the_link_colour():
    css = html_theme.stylesheet()
    assert ".eval-glossary {" in css
    # No colour of its own: the existing `a { color: var(--link) }` is the style.
    block = re.search(r"\.eval-glossary \{[^}]*\}", css).group(0)
    assert "color:" not in block
    assert "font-size: 0.88rem" in block


def test_the_hidden_suffix_uses_the_clip_pattern_not_display_none():
    css = html_theme.stylesheet()
    assert ".visually-hidden {" in css
    block = re.search(r"\.visually-hidden \{[^}]*\}", css).group(0)
    compact = re.sub(r"\s+", "", block)
    assert "position:absolute" in compact
    assert "width:1px" in compact
    assert "height:1px" in compact
    assert "overflow:hidden" in compact
    assert "clip:" in compact or "clip-path:" in compact
    assert "white-space:nowrap" in compact
    assert "display:none" not in compact
    assert "visibility:hidden" not in compact


def test_markdown_and_table_output_omit_the_glossary_link():
    """The link is HTML-only. Markdown and the terminal table name the evaluators."""
    report = _report()
    for fmt in ("markdown", "table", "csv", "json"):
        text = core.render(report, fmt)
        assert LINK_TEXT not in text, fmt
        assert GUIDE_URL not in text, fmt
        assert "eval-glossary" not in text, fmt
        assert "visually-hidden" not in text, fmt


def test_in_a_browser_the_accessible_name_starts_with_the_visible_words(tmp_path):
    """Visible words first, then the clipped suffix; Tab shows the theme focus ring."""
    accessible = (
        "What do these terms mean? Run Integrity checks and terms, in the reading guide"
    )
    path = tmp_path / "report.html"
    path.write_text(core.render(_report(), "html"), encoding="utf-8")
    manager, browser = _chromium()
    try:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        try:
            page.goto(path.as_uri())
            page.get_by_role("tab", name="Run Integrity").click()
            link = page.locator("p.eval-glossary a")
            assert link.count() == 1
            assert link.get_attribute("aria-label") is None
            assert page.get_by_role("link", name=accessible, exact=True).count() == 1
            assert f'link "{accessible}"' in link.aria_snapshot()
            assert link.evaluate("e => e.childNodes[0].textContent") == LINK_TEXT
            span = link.locator("span.visually-hidden")
            box = span.bounding_box()
            assert box is not None and box["width"] == 1 and box["height"] == 1
            style = span.evaluate(
                """e => {
                    const s = getComputedStyle(e);
                    return {
                        position: s.position,
                        overflow: s.overflow,
                        clip: s.clip,
                        whiteSpace: s.whiteSpace,
                        display: s.display,
                        visibility: s.visibility,
                        width: s.width,
                        height: s.height,
                    };
                }"""
            )
            assert style["position"] == "absolute"
            assert style["overflow"] == "hidden"
            assert style["clip"] == "rect(0px, 0px, 0px, 0px)"
            assert style["whiteSpace"] == "nowrap"
            assert style["display"] != "none"
            assert style["visibility"] != "hidden"
            assert style["width"] == "1px" and style["height"] == "1px"
            page.locator("summary.eval-mark[aria-selected='true']").focus()
            page.keyboard.press("Tab")
            assert link.evaluate(
                "e => e === document.activeElement && e.matches(':focus-visible')"
            )
            focus = link.evaluate(
                """e => {
                    const s = getComputedStyle(e);
                    return {
                        style: s.outlineStyle,
                        width: s.outlineWidth,
                        offset: s.outlineOffset,
                    };
                }"""
            )
            assert focus == {"style": "solid", "width": "3px", "offset": "3px"}
        finally:
            page.close()
    finally:
        browser.close()
        manager.stop()
