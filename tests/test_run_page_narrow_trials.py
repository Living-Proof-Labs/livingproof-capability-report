# SPDX-License-Identifier: Apache-2.0
"""Run page: the failed-trials table stacks on narrow screens and trial videos have a name.

Follow-ups from the design review of verification-reports-action#79 (action issue 82).
The browser tests need Chromium (set LIVINGPROOF_BROWSER to use an installed one). CI sets
LIVINGPROOF_REQUIRE_BROWSER so a missing browser fails instead of skipping.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from test_evaluator_cards import _chromium
from test_publish import RUN, example, stored
from test_sections import bundle, report

from livingproof_capability_report import html_theme, links
from livingproof_capability_report.core import render
from livingproof_capability_report.site.pages import checked_report_html

LINKS = [
    {
        "run": RUN,
        "links": [
            {
                "label": "video",
                "path": "evidence/seed-01.mp4",
                "kind": "video",
                "seed": 1,
                "status": "PASS",
            },
            {
                "label": "video",
                "path": "evidence/seed-04.mp4",
                "kind": "video",
                "seed": 4,
                "status": "FAIL",
                "why": "Worst side-wall contact",
            },
            {
                "label": "recording",
                "path": "evidence/seed-04.mcap",
                "kind": "mcap",
                "seed": 4,
                "status": "FAIL",
            },
        ],
    }
]
HEADERS = ["Trial", "Status", "Primary failure, then the others", "Evidence"]


def _page(tmp_path: Path) -> str:
    return render(stored(example(tmp_path), LINKS), "html", retention=7)


class _Collect(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.videos: list[dict] = []
        self.ids: dict[str, str] = {}
        self.rows: list[list[dict]] = []
        self._open: list[tuple[str, dict]] = []
        self._table_failed = False
        self._row: list[dict] | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table":
            self._table_failed = "failed" in (attrs.get("class") or "").split()
        if tag == "video":
            self.videos.append(attrs)
        if tag == "tr" and self._table_failed:
            self._row = []
        if tag == "td" and self._row is not None:
            self._row.append(attrs)
        if "id" in attrs:
            self.ids[attrs["id"]] = ""
            self._open.append((tag, attrs))

    def handle_endtag(self, tag):
        if tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
        if tag == "table":
            self._table_failed = False
        if self._open and self._open[-1][0] == tag:
            self._open.pop()

    def handle_data(self, data):
        for _tag, attrs in self._open:
            self.ids[attrs["id"]] += data


def _parsed(page: str) -> _Collect:
    parser = _Collect()
    parser.feed(page)
    return parser


# --- every trial video has an accessible name that matches its caption ---------------------


def test_every_inline_trial_video_is_named_by_its_visible_caption(tmp_path):
    page = _page(tmp_path)
    parsed = _parsed(page)
    assert len(parsed.videos) == 2
    for video in parsed.videos:
        target = video.get("aria-labelledby")
        assert target, f"video {video.get('src')} has no aria-labelledby"
        assert target in parsed.ids, f"{target} names nothing on the page"
        assert parsed.ids[target].strip(), "the caption is empty"
    names = [parsed.ids[video["aria-labelledby"]].strip() for video in parsed.videos]
    assert names == ["seed 1 (PASS): video", "seed 4 (FAIL): video"]
    # The same text people see: the id sits on the visible caption paragraph.
    for video in parsed.videos:
        caption = video["aria-labelledby"]
        assert re.search(rf"<p class='evidence-label' id='{re.escape(caption)}'>", page)


def test_each_video_points_at_its_own_caption(tmp_path):
    parsed = _parsed(_page(tmp_path))
    targets = [video["aria-labelledby"] for video in parsed.videos]
    assert len(set(targets)) == len(targets)
    assert len(parsed.ids) == len(set(parsed.ids))  # every id on the page is unique


def test_a_video_with_no_caption_still_has_a_name(tmp_path):
    entry = {"label": "", "path": "evidence/x.mp4", "kind": "video"}
    item = links._html_item({}, entry, None, 3)
    video = _parsed(item).videos[0]
    assert video.get("aria-label") == "Trial video"
    assert "aria-labelledby" not in video


def test_the_published_page_policy_keeps_the_naming(tmp_path):
    page = _page(tmp_path)
    assert checked_report_html(page, "report.html") == page


# --- the failed-trials table is labelled and stacks ---------------------------------------


def test_failed_trials_cells_carry_their_column_label(tmp_path):
    parsed = _parsed(_page(tmp_path))
    body_rows = [row for row in parsed.rows if row]
    assert body_rows, "the page has no failed-trials rows"
    for row in body_rows:
        assert [cell.get("data-label") for cell in row] == HEADERS


def test_the_stylesheet_stacks_the_failed_table_on_narrow_screens():
    css = html_theme.stylesheet()
    block = re.search(r"@media \(max-width: 700px\) \{(.*?)\n\}", css, re.S)
    assert block and "table.failed" in block.group(1)
    assert "attr(data-label)" in block.group(1)


WIDTHS = [320, 390, 721]


@pytest.fixture(scope="module")
def chromium():
    manager, browser = _chromium()
    try:
        yield browser
    finally:
        browser.close()
        manager.stop()


def _open(chromium, tmp_path, width):
    path = tmp_path / "run.html"
    path.write_text(_page(tmp_path), encoding="utf-8")
    page = chromium.new_page(viewport={"width": width, "height": 900})
    page.goto(path.as_uri())
    page.evaluate("document.querySelectorAll('details').forEach(e => e.open = true)")
    return page


@pytest.mark.parametrize("width", WIDTHS)
def test_in_a_browser_the_trials_section_does_not_scroll_sideways(chromium, tmp_path, width):
    page = _open(chromium, tmp_path, width)
    section = page.locator("section.trials")
    assert section.count() == 1
    assert section.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    assert page.locator("section.trials table").evaluate(
        "t => t.getBoundingClientRect().right <= t.closest('section').getBoundingClientRect().right + 1"
    )


def test_in_a_browser_each_stacked_field_keeps_its_label(chromium, tmp_path):
    page = _open(chromium, tmp_path, 390)
    labels = page.eval_on_selector_all(
        "section.trials table.failed tbody tr:first-child td",
        "els => els.map(e => [e.getAttribute('data-label'), getComputedStyle(e, '::before').content,"
        " getComputedStyle(e).display])",
    )
    assert [item[0] for item in labels] == HEADERS
    for label, content, display in labels:
        assert content == f'"{label}"'
        assert display != "table-cell"


@pytest.mark.parametrize("width", [721, 1280])
def test_in_a_browser_the_desktop_table_keeps_its_columns(chromium, tmp_path, width):
    page = _open(chromium, tmp_path, width)
    assert (
        page.locator("section.trials table.failed").evaluate("t => getComputedStyle(t).display")
        == "table"
    )
    heads = page.locator("section.trials table.failed thead th")
    assert heads.count() == 4
    assert all(heads.nth(i).is_visible() for i in range(4))
    cell = page.locator("section.trials table.failed tbody tr:first-child td").first
    assert cell.evaluate("e => getComputedStyle(e).display") == "table-cell"
    assert cell.evaluate("e => getComputedStyle(e, '::before').content") in {"none", "normal"}


# --- a muted follow-on stays with the primary value, including when stacked ----------------


_SEED4_FAILURE = (
    "drifted 0.58 m &gt; 0.49 m from the centreline at 10.56 s<br>"
    "<span class='muted'>then touched the left wall at 10.62 s (0.005 m in); then touched "
    "the left wall at 11.10 s (0.036 m in)</span>"
)


def test_the_muted_follow_on_is_wrapped_with_the_primary_value():
    """The span must not be a direct child of the cell, or the stacked grid takes it."""
    page = render(report(bundle("g1")), "html")
    assert (
        "<td data-label='Primary failure, then the others'>"
        f"<span class='cell-value'>{_SEED4_FAILURE}</span></td>"
    ) in page
    failed = re.search(r"<table class='failed'>.*?</table>", page, re.S).group(0)
    # No primary-failure cell leaves the follow-on as a sibling of the value.
    assert (
        re.findall(
            r"<td data-label='Primary failure, then the others'>[^<]*<br><span class='muted'>",
            failed,
        )
        == []
    )
    assert (
        failed.count("<td data-label='Primary failure, then the others'><span class='cell-value'>")
        == 8
    )


def _open_g1(chromium, tmp_path, width):
    path = tmp_path / "g1-run.html"
    path.write_text(render(report(bundle("g1")), "html"), encoding="utf-8")
    page = chromium.new_page(viewport={"width": width, "height": 900})
    page.goto(path.as_uri())
    page.evaluate("document.querySelectorAll('details').forEach(e => e.open = true)")
    return page


_FOLLOW_ON_BOXES = """(td) => {
  const muted = td.querySelector("span.muted");
  const walker = document.createTreeWalker(td, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.textContent.trim()) return NodeFilter.FILTER_REJECT;
      if (muted.contains(node)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    }
  });
  const text = walker.nextNode();
  const range = document.createRange();
  range.selectNodeContents(text);
  const value = range.getBoundingClientRect();
  const follow = muted.getBoundingClientRect();
  const cell = td.getBoundingClientRect();
  return {
    value: {x: value.x, top: value.top, bottom: value.bottom, width: value.width},
    follow: {x: follow.x, top: follow.top, bottom: follow.bottom, width: follow.width},
    cell: {x: cell.x, width: cell.width},
    text: {value: text.textContent.trim(), follow: muted.textContent.trim()},
  };
}"""


@pytest.mark.parametrize("width", [320, 390])
def test_in_a_browser_the_follow_on_stays_in_the_value_column(chromium, tmp_path, width):
    page = _open_g1(chromium, tmp_path, width)
    cell = (
        page.locator("section.trials table.failed td")
        .filter(has=page.locator("span.muted", has_text="then touched the left wall"))
        .first
    )
    boxes = cell.evaluate(_FOLLOW_ON_BOXES)
    value, follow, cell_box = boxes["value"], boxes["follow"], boxes["cell"]
    assert "then touched the left wall" in boxes["text"]["follow"]
    # Same grid column: the follow-on shares the value's left edge / x-range, below it.
    assert abs(follow["x"] - value["x"]) <= 4, boxes
    assert value["x"] <= follow["x"] + 4 <= value["x"] + value["width"], boxes
    assert follow["top"] >= value["bottom"] - 2, boxes
    # Not in the label column under PRIMARY FAILURE (the 7rem first track).
    assert follow["x"] - cell_box["x"] > 40, boxes


@pytest.mark.parametrize("width", [320, 390])
def test_in_a_browser_every_evidence_link_stays_in_the_value_column(chromium, tmp_path, width):
    """A trial with two evidence links (video, recording) keeps both under EVIDENCE's value.

    Each link is a direct child of the cell, so the stacked grid gives the second one its own
    row in the 7rem label column unless the links share one wrapper.
    """
    page = _open(chromium, tmp_path, width)
    cell = (
        page.locator("section.trials table.failed td[data-label='Evidence']")
        .filter(has=page.locator("a", has_text="recording"))
        .first
    )
    boxes = cell.evaluate(
        """td => ({cell: td.getBoundingClientRect().x,
                   links: [...td.querySelectorAll('a')].map(a => [a.textContent,
                                                                  a.getBoundingClientRect().x])})"""
    )
    assert len(boxes["links"]) >= 2, boxes
    for text, x in boxes["links"]:
        assert x - boxes["cell"] > 40, (text, boxes)  # not in the 7rem label column


def test_evidence_links_are_wrapped_together_only_when_the_cell_has_any(tmp_path):
    """A non-empty Evidence cell is one grid item; an empty one stays empty so td:empty hides it."""
    page = _page(tmp_path)
    assert (
        "<td data-label='Evidence'><span class='cell-value'>"
        "<a href='evidence/seed-04.mp4'>video</a> · "
        "<a href='evidence/seed-04.mcap'>recording</a></span></td>"
    ) in page
    g1 = render(report(bundle("g1")), "html")
    assert "<td data-label='Evidence'></td>" in g1
    assert "<td data-label='Evidence'><span class='cell-value'></span></td>" not in g1
    assert "<td data-label='Evidence'><span class='cell-value'>" not in g1


def test_evidence_links_are_separated_outside_the_link_text(tmp_path):
    """Two links read as "video · recording", matching Markdown evidence lists.

    The separator must sit between the <a> elements, not inside either one.
    """
    page = _page(tmp_path)
    cell = (
        "<td data-label='Evidence'><span class='cell-value'>"
        "<a href='evidence/seed-04.mp4'>video</a> · "
        "<a href='evidence/seed-04.mcap'>recording</a></span></td>"
    )
    assert cell in page
    inner = re.search(
        r"<td data-label='Evidence'><span class='cell-value'>(.*?)</span></td>",
        page,
    ).group(1)
    for text in re.findall(r"<a[^>]*>(.*?)</a>", inner):
        assert "·" not in text
        assert "," not in text


def test_a_single_evidence_link_has_no_separator(tmp_path):
    page = render(
        stored(
            example(tmp_path),
            [
                {
                    "run": RUN,
                    "links": [
                        {
                            "label": "video",
                            "path": "evidence/seed-04.mp4",
                            "kind": "video",
                            "seed": 4,
                            "status": "FAIL",
                        }
                    ],
                }
            ],
        ),
        "html",
        retention=7,
    )
    assert (
        "<td data-label='Evidence'><span class='cell-value'>"
        "<a href='evidence/seed-04.mp4'>video</a></span></td>"
    ) in page
    assert (
        "<td data-label='Evidence'><span class='cell-value'>"
        "<a href='evidence/seed-04.mp4'>video</a> ·"
    ) not in page


def test_in_a_browser_each_evidence_link_name_excludes_the_separator(chromium, tmp_path):
    page = _open(chromium, tmp_path, 390)
    cell = (
        page.locator("section.trials table.failed td[data-label='Evidence']")
        .filter(has=page.locator("a", has_text="recording"))
        .first
    )
    assert cell.get_by_role("link", name="video", exact=True).count() == 1
    assert cell.get_by_role("link", name="recording", exact=True).count() == 1
    assert cell.get_by_role("link", name="video · recording").count() == 0
    assert cell.get_by_role("link", name="video, recording").count() == 0
    assert cell.get_by_role("link", name="video recording").count() == 0
    for name in cell.locator("a").evaluate_all("els => els.map(e => e.innerText)"):
        assert "·" not in name
        assert name in {"video", "recording"}
