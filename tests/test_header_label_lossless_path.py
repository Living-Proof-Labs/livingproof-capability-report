"""A stored header_label also reaches the hero on the lossless page path (#185).

``core.render`` has two ``html_theme.page`` calls: the summary front used when the
report carries ``summaries``, and the lossless page used when it carries none.
``tests/test_header_label.py`` and the docs demo pages exercise the first. This pins
the second, so a report with no summaries cannot silently drop its label.
"""

from __future__ import annotations

import re

from test_publish import example, stored

from livingproof_capability_report import core


def _no_summaries(tmp_path):
    report = stored(example(tmp_path))
    report["summaries"] = []
    return report


def _hero(html: str) -> str:
    match = re.search(r"<div class='hero'>[\s\S]*?</div></header>", html)
    assert match, "report has no hero"
    return match.group(0)


def _visible(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def test_the_fixture_takes_the_lossless_page_path(tmp_path):
    html = core.render(_no_summaries(tmp_path), "html")
    assert "<summary>Full lossless report</summary>" in html


def test_a_stored_header_label_reaches_the_hero_on_the_lossless_path(tmp_path):
    report = _no_summaries(tmp_path)
    report["header_label"] = "Demo data"
    hero = _hero(core.render(report, "html"))
    assert "<span class='hero-label-badge'>Demo data</span>" in hero
    assert _visible(hero).startswith("Demo data Living Proof Labs capability report")


def test_no_header_label_leaves_the_lossless_hero_unchanged(tmp_path):
    baseline = _hero(core.render(_no_summaries(tmp_path), "html"))
    assert "hero-label" not in baseline
    for value in ("", "  ", None, 7):
        report = _no_summaries(tmp_path)
        report["header_label"] = value
        assert _hero(core.render(report, "html")) == baseline, value
