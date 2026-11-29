"""Edges of the evaluator checklist that the main tests leave open (#166).

The evaluator-facts names and words the renderer reads, the 50-row cap, the
Default pill only on a literal ``true``, and, in a browser, that the spoken
state word stays visually hidden and that a long unbroken value still fits at
320 px.
"""

import re

from livingproof_capability_report import core
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_evaluator_cards import _chromium
from test_integrity_checklist import _items, _real_g1, _with_rows


def test_the_fail_and_info_words_and_the_status_and_value_names_are_read():
    rows = [
        {"status": "pass", "label": "Fine", "value": "all good"},
        {"status": "fail", "label": "Broken", "value": "Trial 1 broke."},
        {"status": "info", "label": "Gap", "value": "0.05 s"},
        {"status": " Not_Checked ", "label": "Verifier", "value": "Not recorded."},
    ]
    items = _items(_panel(resolve_one(_with_rows(rows))))
    assert [(i[0], i[1], i[2], i[4]) for i in items] == [
        ("failed", "Failed: ", "Broken", "Trial 1 broke."),
        ("passed", "Passed: ", "Fine", "all good"),
        ("not-checked", "Not checked: ", "Verifier", "Not recorded."),
        ("setting", "Setting: ", "Gap", "0.05 s"),
    ]


def test_state_and_detail_win_over_status_and_value():
    rows = [{"state": "failed", "status": "pass", "label": "X", "detail": "d", "value": "v"}]
    items = _items(_panel(resolve_one(_with_rows(rows))))
    assert [(i[0], i[4]) for i in items] == [("failed", "d")]


def test_at_most_fifty_rows_are_shown_in_the_order_sent():
    rows = [{"state": "setting", "label": f"Row {n}", "detail": str(n)} for n in range(60)]
    items = _items(_panel(resolve_one(_with_rows(rows))))
    assert [i[2] for i in items] == [f"Row {n}" for n in range(50)]


def test_the_default_pill_needs_a_literal_true():
    rows = [
        {"state": "setting", "label": "A", "detail": "a", "default": "true"},
        {"state": "setting", "label": "B", "detail": "b", "default": 1},
        {"state": "setting", "label": "C", "detail": "c", "default": False},
        {"state": "setting", "label": "D", "detail": "d", "default": True},
    ]
    panel = _panel(resolve_one(_with_rows(rows)))
    assert re.findall(r"([A-Za-z])<span class='eval-check-pill'>Default</span>", panel) == ["d"]


def _report(rows):
    report = _real_g1()
    stored = report["source_bundle"]["assessment"]["integrity_results"]
    stored["livingproof-run-integrity"] = _with_rows(rows)
    report["source_bundle_sha256"] = core.digest(report["source_bundle"])
    return report


LONG = [
    {"state": "failed", "label": "L" * 80, "detail": "/joint_states" * 20},
    {"state": "passed", "label": "Fine", "detail": "x" * 280},
    {"state": "not_checked", "label": "N" * 80, "detail": "y" * 280},
    {"state": "setting", "label": "S" * 80, "detail": "z" * 280, "default": True},
]


def test_in_a_browser_the_state_word_is_hidden_and_long_values_fit_at_320(tmp_path):
    path = tmp_path / "long.html"
    path.write_text(core.render(_report(LONG), "html"), encoding="utf-8")
    manager, browser = _chromium()
    try:
        for scheme in ("light", "dark"):
            page = browser.new_page(viewport={"width": 320, "height": 900}, color_scheme=scheme)
            page.goto(path.as_uri())
            page.evaluate(
                "document.getElementById('evaluator-livingproof-run-integrity').open = true"
            )
            found = page.evaluate(
                """() => {
                  const list = document.querySelector('.eval-checklist');
                  const panel = list.closest('.eval-panel');
                  const vw = document.documentElement.clientWidth;
                  const sr = [...list.querySelectorAll('.visually-hidden')].map(e => {
                    const r = e.getBoundingClientRect();
                    return [r.width, r.height];
                  });
                  return {
                    rows: list.querySelectorAll('.eval-check').length,
                    scroll: panel.scrollWidth - panel.clientWidth,
                    over: [...list.querySelectorAll('*')]
                      .filter(e => e.getBoundingClientRect().right > vw + 0.5).length,
                    sr,
                  };
                }"""
            )
            assert found["rows"] == 4, found
            assert found["scroll"] <= 0 and found["over"] == 0, (scheme, found)
            assert len(found["sr"]) == 4 and all(w <= 1 and h <= 1 for w, h in found["sr"]), found
            # A screen reader still hears the word before the label.
            tree = page.locator(".eval-checklist").aria_snapshot()
            for word in ("Failed: L", "Passed: Fine", "Not checked: N", "Setting: S"):
                assert word in tree, tree
            page.close()
    finally:
        browser.close()
        manager.stop()
