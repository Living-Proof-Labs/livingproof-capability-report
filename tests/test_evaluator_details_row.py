"""Evaluator panels end with one labelled details row (#162).

Before, each panel showed its facts as separate unlabelled lines mixed in with
the text: ``1.9.2``, ``Living Proof Labs``, ``Tier: Test-system status`` and
``Graded …``. Now every panel, from the same generic code, ends with one row:
VERSION · PUBLISHED BY (or SOURCE for a provenance line) · TIER · GRADED. The
graded time stays absolute, with a UTC fallback, and reads "Not recorded" when
there is none. The fixture is the real G1 hallway report (Scenario, Run
Integrity and the advisory Health panel).
"""

import json
import re
from pathlib import Path

import pytest

from livingproof_capability_report import core, html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_evaluator_cards import _chromium
from test_integrity_summary import SUCCESS

REAL_G1 = (
    Path(__file__).parent
    / "fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock/report.json"
)


def _report():
    return json.loads(REAL_G1.read_text(encoding="utf-8"))


def _panels(page):
    """``{title: panel html}`` for every evaluator panel on the page."""
    found = {}
    for match in re.finditer(r"<div class='eval-panel'><h4>(.*?)</h4>", page):
        start = match.start()
        end = page.index("<div class='stored-run'>", start)
        found[match.group(1)] = page[start:end]
    return found


def _cells(panel):
    """``[(label, value html)]`` of the details row, in order."""
    row = re.search(r"<dl class='eval-details'>(.*?)</dl>", panel)
    assert row, panel
    return re.findall(r"<div><dt>(.*?)</dt><dd[^>]*>(.*?)</dd></div>", row.group(1))


def test_every_panel_on_the_real_g1_run_ends_with_one_labelled_details_row():
    panels = _panels(core.render(_report(), "html"))
    assert set(panels) == {"Scenario", "Run Integrity", "Health"}
    for title, panel in panels.items():
        assert panel.count("<dl class='eval-details'>") == 1, title
        # The row is the last thing in the panel.
        assert panel.rstrip().endswith("</dl></div>"), title
        # No loose fact lines are left above it.
        assert "<p class='meta'>Tier:" not in panel, title
        assert "<p class='meta'>Graded" not in panel, title
        assert not re.search(r"<p class='meta'>\d+\.\d+\.\d+</p>", panel), title


def test_run_integrity_row_has_version_publisher_tier_and_graded_time():
    panel = _panels(core.render(_report(), "html"))["Run Integrity"]
    assert _cells(panel) == [
        ("Version", "1.9.2"),
        ("Published by", "Living Proof Labs"),
        ("Tier", "Test-system status"),
        (
            "Graded",
            "<time datetime='2026-11-28T07:48:49Z' title='28 Nov 2026, 07:48 UTC'>"
            "28 Nov 2026, 07:48 UTC</time>",
        ),
    ]
    assert "<p class='meta'>Living Proof Labs</p>" not in panel


def test_scenario_row_uses_the_same_cells_and_omits_a_fact_that_was_not_stored():
    panel = _panels(core.render(_report(), "html"))["Scenario"]
    labels = [label for label, _ in _cells(panel)]
    assert labels == ["Version", "Tier", "Graded"]


def test_advisory_health_row_labels_a_provenance_line_as_source_and_has_no_graded_time():
    panel = _panels(core.render(_report(), "html"))["Health"]
    cells = dict(_cells(panel))
    assert cells["Version"] == "1.2.0"
    assert cells["Source"].startswith("Living-Proof-Labs/")
    assert "Graded" not in cells
    assert "Published by" not in cells
    # The source text is never repeated as a loose line.
    assert "<p class='meta'>Source " not in panel


def test_a_panel_with_no_graded_time_says_not_recorded_in_the_missing_style():
    document = json.loads(json.dumps(SUCCESS))
    document.pop("timestamps", None)
    cells = _cells(_panel(resolve_one(document)))
    assert cells[-1] == ("Graded", "Not recorded")
    assert "<dd class='is-missing'>Not recorded</dd>" in _panel(resolve_one(document))


def test_a_late_grade_keeps_the_absolute_time_and_adds_the_neutral_note_in_the_cell():
    view = resolve_one(json.loads(json.dumps(SUCCESS)))
    view["late_note"] = "3 h after the run"
    graded = dict(_cells(_panel(view)))["Graded"]
    assert graded.startswith("<time datetime=")
    assert graded.endswith("<span class='eval-details-note'>3 h after the run</span>")


def test_every_value_is_escaped():
    view = resolve_one(json.loads(json.dumps(SUCCESS)))
    view.update(version="<b>1</b>", source="A & <i>B</i>")
    panel = _panel(view, show_time=False)
    assert "&lt;b&gt;1&lt;/b&gt;" in panel
    assert "A &amp; &lt;i&gt;B&lt;/i&gt;" in panel
    assert "<b>" not in panel and "<i>" not in panel


def test_the_row_style_uses_theme_tokens_and_stacks_on_narrow_screens():
    css = html_theme.stylesheet()
    assert ".eval-details {" in css
    assert "border-top: 1px solid var(--border);" in css
    assert "@media (max-width: 540px) { .eval-details { grid-template-columns: 1fr 1fr; } }" in css
    assert "@media (max-width: 360px) { .eval-details { grid-template-columns: 1fr; } }" in css


@pytest.mark.parametrize("width", [320, 390, 721, 1280])
def test_in_a_browser_the_row_fits_and_is_legible_in_light_and_dark(tmp_path, width):
    path = tmp_path / "report.html"
    path.write_text(core.render(_report(), "html"), encoding="utf-8")
    manager, browser = _chromium()
    try:
        for scheme in ("light", "dark"):
            # Sydney time is the longest zone label the panel shows in practice (GMT+11).
            page = browser.new_page(
                viewport={"width": width, "height": 900},
                color_scheme=scheme,
                timezone_id="Australia/Sydney",
            )
            page.goto(path.as_uri())
            found = page.evaluate(
                """() => {
                  const vw = document.documentElement.clientWidth;
                  const lum = c => {
                    // rgb(0-255 …) or color(srgb 0-1 …), the form color-mix() computes to.
                    const unit = c.startsWith('color(') ? 1 : 255;
                    const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(v => {
                      v = v / unit; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
                    });
                    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
                  };
                  const bg = el => {
                    for (let e = el; e; e = e.parentElement) {
                      const c = getComputedStyle(e).backgroundColor;
                      if (c && !c.startsWith('rgba(0, 0, 0, 0)') && c !== 'transparent') return c;
                    }
                    return 'rgb(255, 255, 255)';
                  };
                  const out = {rows: 0, over: [], contrast: [], columns: []};
                  // The tabs open one at a time, so open each in turn and measure its row.
                  for (const tab of document.querySelectorAll('details.eval-disclosure')) {
                    tab.open = true;
                    const row = [...document.querySelectorAll('.eval-details')]
                      .find(e => e.getClientRects().length);
                    if (!row) continue;
                    out.rows += 1;
                    out.columns.push(getComputedStyle(row).gridTemplateColumns.split(' ').length);
                    const box = row.getBoundingClientRect();
                    for (const el of row.querySelectorAll('*')) {
                      const b = el.getBoundingClientRect();
                      if (b.right > Math.min(vw, box.right) + 0.5 || b.left < -0.5) {
                        out.over.push(el.textContent);
                      }
                    }
                    for (const el of row.querySelectorAll('dt, dd')) {
                      const fg = getComputedStyle(el).color;
                      const [a, c] = [lum(fg), lum(bg(el))];
                      out.contrast.push((Math.max(a, c) + 0.05) / (Math.min(a, c) + 0.05));
                    }
                    const panel = row.closest('.eval-panel');
                    out.scroll = Math.max(out.scroll || 0, panel.scrollWidth - panel.clientWidth);
                  }
                  return out;
                }"""
            )
            assert found["rows"] == 3, (scheme, found)
            assert found["over"] == [], (scheme, found)
            assert found["scroll"] <= 0, (scheme, found)
            assert min(found["contrast"]) >= 4.5, (scheme, found)
            if width == 320:
                assert set(found["columns"]) == {1}, (scheme, found)
            elif width == 390:
                assert set(found["columns"]) == {2}, (scheme, found)
            page.close()
    finally:
        browser.close()
        manager.stop()
