"""The success wording and duration reader that survive in ``steps.py``.

The Scenario step panels this module used to draw are gone (#207, #213): a card shows
only what its evaluator declared. ``describe_success`` (the words and ring fill for a
count) and ``durations_by_result`` stay, and the report's Markdown stays unchanged.
"""

import ast
import html
import json
import re
from pathlib import Path

from provenance_snapshot import legacy_provenance

from livingproof_capability_report import steps
from livingproof_capability_report.core import render
from livingproof_capability_report.html_theme import success_badge
from livingproof_capability_report.steps import describe_success, durations_by_result
from test_sections import bundle, report
from test_trial_labels import BUNDLE

ROBOTS = Path(__file__).parent / "fixtures/robots"


def test_durations_come_from_the_observation_files_beside_the_manifest():
    durations = durations_by_result(json.loads((BUNDLE / "manifest.json").read_text()), BUNDLE)
    assert durations == {
        "stock-seed-01": 11.5,
        "stock-seed-02": 13.25,
        "stock-seed-03": 8.75,
    }
    assert durations_by_result(json.loads((BUNDLE / "manifest.json").read_text()), None) == {}
    assert durations_by_result("not a bundle", BUNDLE) == {}


def test_the_dead_step_panel_code_is_gone_and_every_import_from_steps_resolves():
    for name in ("scenario_steps", "_run_cards", "_compared_cards", "_article", "_observed"):
        assert not hasattr(steps, name), name
    source = Path(steps.__file__).parent
    for path in source.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "steps" and node.level == 1:
                for alias in node.names:
                    assert hasattr(steps, alias.name), f"{path.name} imports {alias.name}"


def test_the_report_draws_no_step_panels_or_durations():
    page = render(report(bundle("g1")), "html")
    for gone in (
        "<div class='card scenario-steps'>",
        "<h2>Steps, by success</h2>",
        "<h2>This run</h2>",
        "<div class='step-list'>",
    ):
        assert gone not in page, gone
    assert "<td data-label='Duration'>" not in page


def test_markdown_snapshots_stay():
    for name in ("g1", "go1", "t1"):
        markdown = render(report(bundle(name)), "markdown")
        assert legacy_provenance(markdown) == (ROBOTS / f"{name}.md").read_text(encoding="utf-8")
        assert "| 95% interval |" not in markdown


def _face(passed, total):
    shown = describe_success(passed, total)
    badge = success_badge(
        shown["face"],
        shown["phrase"],
        lambda value: html.escape(str(value), quote=True),
        complete=shown["complete"],
        fill=shown["fill"],
    )
    text = re.search(r"<text[^>]*>([^<]*)</text>", badge).group(1)
    return shown, badge, text


def test_percent_text_is_not_zero_padded_and_a_check_needs_every_trial():
    """0 and 5 are not 00 and 05. 199/200 is not a complete 100."""
    zero, zero_badge, zero_text = _face(0, 20)
    five, five_badge, five_text = _face(1, 20)
    full, full_badge, _full_text = _face(20, 20)
    almost, almost_badge, almost_text = _face(199, 200)
    rare, _rare_badge, rare_text = _face(1, 200)
    assert (zero["face"], zero_text) == ("0%", "0%")
    assert "00%" not in zero_badge and ">00</text>" not in zero_badge
    assert (five["face"], five_text) == ("5%", "5%")
    assert "05%" not in five_badge
    assert full["complete"] and "visibility='visible'" in full_badge
    assert "100% success" == full["phrase"]
    assert almost["face"] == ">99%" and not almost["complete"]
    assert almost_text == "&gt;99%"
    assert "visibility='hidden'" in almost_badge
    assert rare["face"] == "<1%" and rare_text == "&lt;1%"
    assert describe_success(0, 0) is None
    assert describe_success(True, 3) is None
