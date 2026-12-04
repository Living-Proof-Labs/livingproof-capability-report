"""A demo run whose evaluators are all advisory shows no Scenario panels (#218).

livingproof-evaluator#103: a run with only advisory evaluators got the reporter's
"This run", constants and "Steps, by success" panels inside an advisory card, because the
reporter drew them from the stored assessments. #207 removed that: a card shows only what
its evaluator declared. Every demo run before this one had a Scenario evaluator, so the
case was never visible in the demo reports.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402

RUN = "18100007"
SCRIPT_OR_STYLE = re.compile(r"<(script|style)\b[\s\S]*?</\1>")
# What the reporter used to add on its own, as reader-visible text and as markup.
PANEL_TEXT = ("This run", "constants", "Steps, by success", "hallway-wall-contact")
PANEL_MARKUP = (
    "<div class='card scenario-steps'>",
    "<div class='step-list'>",
    "<article class='step'>",
)


def _visible(page: str) -> str:
    text = SCRIPT_OR_STYLE.sub(" ", page)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))


def _evaluator_kinds(report: dict) -> list[str]:
    return [
        item["evaluator"]["kind"]
        for result in report["source_bundle"]["results"]
        for item in result.get("evaluator_results", [])
    ]


def test_the_demo_catalog_has_a_run_whose_evaluators_are_only_advisory():
    runs = {name: report for name, report, _meta in mock_reports.catalog()}
    kinds = _evaluator_kinds(runs[RUN])
    assert kinds == ["advisory", "advisory"]
    # No trust check either: no evaluator of another kind can host the panels (#218).
    assert "integrity_results" not in runs[RUN]["source_bundle"]["assessment"]
    # The other hallway runs still carry a Scenario evaluator, so both cases are shown.
    assert "scenario" in _evaluator_kinds(runs["18100001"])


def test_that_runs_cards_show_only_what_their_evaluators_declared(tmp_path):
    reports = mock_reports.build_docs_reports(tmp_path / "html")
    page = (reports / "demo-data-hexapod/stock-lorem-corridor/runs" / RUN / "index.html").read_text(
        encoding="utf-8"
    )
    text = _visible(page)
    # Only the two advisory cards: no Scenario card and no trust check card.
    assert re.findall(r"id='run-evaluators-panel-\d+'", page) == [
        "id='run-evaluators-panel-1'",
        "id='run-evaluators-panel-2'",
    ]
    assert "Mock evaluator A" in text and "Mock evaluator B" in text
    assert "Mock lane judge" not in text
    assert "Mock trust check" not in text
    assert "All 2 evaluators are satisfied." in text
    for panel in PANEL_TEXT:
        assert panel not in text, panel
    for markup in PANEL_MARKUP:
        assert markup not in page, markup


def test_no_demo_run_page_draws_scenario_panels_inside_a_card(tmp_path):
    reports = mock_reports.build_docs_reports(tmp_path / "html")
    pages = sorted((reports / "demo-data-hexapod").glob("*/runs/*/index.html"))
    assert len(pages) >= 8
    for path in pages:
        page = path.read_text(encoding="utf-8")
        for markup in PANEL_MARKUP:
            assert markup not in page, (path.parent.name, markup)
        for panel in PANEL_TEXT[:3]:
            assert panel not in _visible(page), (path.parent.name, panel)
