"""The Run Integrity panel leads with a one-line verdict (#163).

Before, the panel opened with ``Status: COMPLETED`` and ``100%``. Neither said
what it meant, and ``100%`` (the lowest check score) only repeated the status.
Now a graded integrity result shows a verdict band under the purpose, built
only from ``integrity.run`` and ``integrity.checks``: "This run can be
trusted." or "This run can't be trusted.", with the counts in words. An
INCONCLUSIVE run keeps its "Not graded" note and gets no band. Evaluators that
store no ``integrity`` are unchanged.
"""

import copy
import json
import re
from pathlib import Path

import pytest

from livingproof_capability_report import core, html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_evaluator_cards import _chromium
from test_integrity_summary import FAILED, SCENARIO, SUCCESS

HERE = Path(__file__).parent
REAL_G1 = (
    HERE / "fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock/report.json"
)
NOT_APPLICABLE = json.loads(
    (HERE / "fixtures/integrity/all-not-applicable.json").read_text(encoding="utf-8")
)


def _real_g1():
    return json.loads(REAL_G1.read_text(encoding="utf-8"))


def _real_integrity():
    stored = _real_g1()["source_bundle"]["assessment"]["integrity_results"]
    return copy.deepcopy(stored["livingproof-run-integrity"])


def _band(panel):
    found = re.search(
        r"<div class='eval-verdict (is-trusted|is-untrusted)'>"
        r"<span class='eval-verdict-icon' aria-hidden='true'>(<svg.*?</svg>)</span>"
        r"<div><p class='eval-verdict-title'>(.*?)</p>"
        r"(?:<p class='eval-verdict-detail'>(.*?)</p>)?</div></div>",
        panel,
    )
    return found and (found.group(1), found.group(2), found.group(3), found.group(4))


def _failing(document, failing):
    document = copy.deepcopy(document)
    document["integrity"]["run"].update(test_system_status="ERROR", success=False, percentage=0.0)
    for check in document["integrity"]["checks"]:
        if check["id"] in failing:
            check.update(success=False, percentage=0.0)
    return document


def test_the_real_g1_run_says_it_can_be_trusted_and_names_what_was_not_checked():
    panel = _panel(resolve_one(_real_integrity()))
    klass, icon, headline, detail = _band(panel)
    assert klass == "is-trusted"
    assert "M3.2 8.2 6.1 11.1 12.8 4.4" in icon  # the tick
    assert headline == "This run can be trusted."
    assert detail == "All 5 checks passed. 2 items were not checked: specs, verifier."


def test_the_band_is_the_first_thing_under_the_purpose_and_the_bare_lines_are_gone():
    panel = _panel(resolve_one(_real_integrity()))
    purpose = panel.index("<p class='purpose'>")
    band = panel.index("<div class='eval-verdict ")
    assert purpose < band
    assert panel[panel.index("</p>", purpose) + 4 :].startswith("<div class='eval-verdict ")
    assert "Status: COMPLETED" not in panel
    assert not re.search(r"<p class='meta'>[\d.]+%</p>", panel)
    assert "100%" not in panel


def test_a_failing_result_says_it_cannot_be_trusted_with_the_count_and_what_it_means():
    panel = _panel(resolve_one(_failing(_real_integrity(), {"termination", "recording"})))
    klass, icon, headline, detail = _band(panel)
    assert klass == "is-untrusted"
    assert "M4 4 12 12M12 4 4 12" in icon  # the cross
    assert headline == "This run can&#x27;t be trusted."
    assert detail == (
        "2 of 5 checks failed. Treat this run as inconclusive. "
        "This is about the test system, not the robot. "
        "2 items were not checked: specs, verifier."
    )
    assert "Status: ERROR" not in panel
    assert "0%" not in panel


def test_the_stored_v1_failed_fixture_counts_its_one_check():
    _, _, headline, detail = _band(_panel(resolve_one(copy.deepcopy(FAILED))))
    assert headline == "This run can&#x27;t be trusted."
    assert detail.startswith("1 of 1 check failed. Treat this run as inconclusive.")


def test_one_passing_check_and_no_not_checked_items():
    document = copy.deepcopy(SUCCESS)
    _, _, headline, detail = _band(_panel(resolve_one(document)))
    assert headline == "This run can be trusted."
    applied = [c for c in document["integrity"]["checks"] if c.get("applicable") is not False]
    expected = "The 1 check passed." if len(applied) == 1 else f"All {len(applied)} checks passed."
    assert detail == expected


def test_only_checks_that_applied_are_counted():
    document = _real_integrity()
    document["integrity"]["checks"][2]["applicable"] = False
    _, _, _, detail = _band(_panel(resolve_one(document)))
    assert detail.startswith("All 4 checks passed.")


def test_one_not_checked_item_uses_singular_wording():
    document = _real_integrity()
    document["integrity"]["checks"][1]["not_checked"] = [{"subject": "specs"}]
    _, _, _, detail = _band(_panel(resolve_one(document)))
    assert detail.endswith("1 item was not checked: specs.")
    assert "items were" not in detail


def test_inconclusive_keeps_the_not_graded_note_and_has_no_band():
    panel = _panel(resolve_one(copy.deepcopy(NOT_APPLICABLE)))
    assert "eval-verdict" not in panel
    assert (
        "<p class='meta not-graded'>Not graded: no integrity check applied to this run.</p>"
        in panel
    )
    assert "Status: INCONCLUSIVE" in panel


def test_an_unknown_status_has_no_band():
    document = _real_integrity()
    document["integrity"]["run"]["test_system_status"] = "PARTIAL"
    panel = _panel(resolve_one(document))
    assert "eval-verdict" not in panel
    assert "Status: PARTIAL" in panel


def test_an_evaluator_without_integrity_is_unchanged():
    panel = _panel(resolve_one(copy.deepcopy(SCENARIO)))
    assert "eval-verdict" not in panel
    assert "can be trusted" not in panel


def test_stored_subjects_are_escaped():
    document = _real_integrity()
    document["integrity"]["checks"][1]["not_checked"] = [{"subject": "<b>specs</b>"}]
    panel = _panel(resolve_one(document))
    assert "&lt;b&gt;specs&lt;/b&gt;" in panel and "<b>" not in panel


def test_the_band_style_uses_theme_tokens():
    css = html_theme.stylesheet()
    assert ".eval-verdict {" in css
    assert "background: var(--chip-pass-bg);" in css
    assert ".eval-verdict.is-untrusted {" in css
    assert "border-left: 4px solid var(--chip-fail-fg);" in css


def _fail_report():
    report = _real_g1()
    stored = report["source_bundle"]["assessment"]["integrity_results"]
    stored["livingproof-run-integrity"] = _failing(
        stored["livingproof-run-integrity"], {"termination", "recording"}
    )
    report["source_bundle_sha256"] = core.digest(report["source_bundle"])
    return report


@pytest.mark.parametrize("width", [320, 390, 721, 1280])
def test_in_a_browser_the_band_fits_and_reads_at_aa_in_light_and_dark(tmp_path, width):
    manager, browser = _chromium()
    try:
        for state, report in (("pass", _real_g1()), ("fail", _fail_report())):
            path = tmp_path / f"{state}.html"
            path.write_text(core.render(report, "html"), encoding="utf-8")
            for scheme in ("light", "dark"):
                page = browser.new_page(
                    viewport={"width": width, "height": 900}, color_scheme=scheme
                )
                page.goto(path.as_uri())
                page.evaluate(
                    "document.getElementById('evaluator-livingproof-run-integrity').open = true"
                )
                found = page.evaluate(
                    """() => {
                      const lum = c => {
                        const unit = c.startsWith('color(') ? 1 : 255;
                        const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(v => {
                          v = v / unit;
                          return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
                        });
                        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
                      };
                      const ratio = (a, b) => {
                        const [x, y] = [lum(a), lum(b)];
                        return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
                      };
                      const band = document.querySelector('.eval-verdict');
                      const panel = band.closest('.eval-panel');
                      const box = band.getBoundingClientRect();
                      const bg = getComputedStyle(band).backgroundColor;
                      const texts = [...band.querySelectorAll('p')].map(p => ratio(getComputedStyle(p).color, bg));
                      const icon = band.querySelector('.eval-verdict-icon');
                      const iconBg = getComputedStyle(icon).backgroundColor;
                      return {
                        visible: box.width > 0,
                        right: box.right, vw: document.documentElement.clientWidth,
                        scroll: panel.scrollWidth - panel.clientWidth,
                        text: Math.min(...texts),
                        icon: ratio(getComputedStyle(icon).color, iconBg),
                        iconOnBand: ratio(iconBg, bg),
                      };
                    }"""
                )
                where = (state, scheme, width, found)
                assert found["visible"], where
                assert found["right"] <= found["vw"] + 0.5, where
                assert found["scroll"] <= 0, where
                assert found["text"] >= 4.5, where
                assert found["icon"] >= 3, where
                assert found["iconOnBand"] >= 3, where
                page.close()
    finally:
        browser.close()
        manager.stop()
