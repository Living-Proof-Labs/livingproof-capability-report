"""A stored header_label reaches the run-page hero (#185).

Real reports omit the field and keep the ordinary masthead. A demo or mock
report can set the field so the hero carries a visible text badge, not a
colour-only mark.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from livingproof_capability_report import core

HERE = Path(__file__).parent
REAL_G1 = (
    HERE / "fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock/report.json"
)
TOOLS = HERE.parent / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402

TITLE = "Living Proof Labs capability report"
EYEBROW = "<p class='eyebrow'>Living Proof Labs</p>"


def _real():
    return json.loads(REAL_G1.read_text(encoding="utf-8"))


def _header(html: str) -> str:
    match = re.search(r"<header\b[^>]*>[\s\S]*?</header>", html, re.IGNORECASE)
    assert match, "report has no header"
    return match.group(0)


def _visible(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def test_a_real_run_hero_has_no_header_label():
    html = core.render(_real(), "html")
    header = _header(html)
    assert EYEBROW in header
    assert f"<h1>{TITLE}</h1>" in header
    assert f"<title>{TITLE}</title>" in html
    assert "hero-label" not in header
    assert "Demo data" not in header


def test_a_stored_header_label_appears_as_visible_text_in_the_hero():
    report = _real()
    report["header_label"] = "Demo data"
    html = core.render(report, "html")
    header = _header(html)
    text = _visible(header)
    assert "Demo data" in text
    assert TITLE in text
    assert re.search(
        r"class=['\"][^'\"]*\bhero-label\b[^'\"]*['\"][^>]*>[\s\S]*Demo data",
        header,
    )
    # The words sit in the hero itself, not only in the theme toggle or a card.
    hero = re.search(r"<div class='hero'>[\s\S]*?</div></header>", header)
    assert hero, header
    assert "Demo data" in _visible(hero.group(0))


def test_a_blank_or_non_string_header_label_leaves_the_hero_unchanged():
    baseline = _header(core.render(_real(), "html"))
    for value in ("", "   ", None, 123, [], {}):
        report = _real()
        report["header_label"] = value
        assert _header(core.render(report, "html")) == baseline, value


def test_header_label_is_escaped_for_html():
    report = _real()
    report["header_label"] = "Demo <data> & 'quotes'"
    header = _header(core.render(report, "html"))
    assert "<data>" not in header
    assert "Demo &lt;data&gt; &amp;" in header


def test_docs_demo_run_pages_carry_the_demo_data_label_in_the_hero(tmp_path):
    reports = mock_reports.build_docs_reports(tmp_path / "html")
    pages = sorted(reports.glob("*/*/runs/*/*.html"))
    assert len(pages) == 18
    unlabeled = [
        str(page.relative_to(reports))
        for page in pages
        if "Demo data" not in _visible(_header(page.read_text(encoding="utf-8")))
    ]
    assert unlabeled == []


def test_failed_integrity_leftover_details_say_demo_data_not_unmarked_mock(tmp_path):
    reports = mock_reports.build_docs_reports(tmp_path / "html")
    pages = list(reports.glob("**/18100004/*.html"))
    assert pages
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert "mock stop reason" not in text
        assert "required mock channel" not in text
        assert "Demo data stop reason" not in text
        assert "required Demo data channel" not in text
        assert "Demo data: Trial 1 stopped with a stop reason that is never allowed." in text
        assert "Demo data: The required channel /lorem_pose has no messages." in text
