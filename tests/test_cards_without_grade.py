"""Evaluator cards render from a bundle with no per-trial decisions and no run grade (#252).

A run that declares only advisory (mock) evaluators gets no per-trial decision, no
failures and no run grade from the verifier (capability-verifier#292). Those fields
are left out entirely. The reporter still draws each evaluator's card from the
evaluator's own declared result, and shows no grade it was not given.
"""

import copy
import json
import re
from pathlib import Path

from livingproof_capability_report.core import render
from test_sections import bundle, report, top

HERE = Path(__file__).parent
SCENARIO = json.loads((HERE / "fixtures/integrity/scenario.json").read_text(encoding="utf-8"))
ADVISORY = json.loads(
    (HERE / "fixtures/advisory/battery-thermal/result.json").read_text(encoding="utf-8")
)
GRADE_FIELDS = ("grade", "k", "n", "required_passes", "interval", "rationale", "failures")


def ungraded() -> dict:
    """The g1 bundle with every decision and run grade field left out entirely."""
    data = copy.deepcopy(bundle("g1"))
    for result in data["results"]:
        result.pop("decision", None)
    data["assessment"].pop("decisions", None)
    for run in data["assessment"]["runs"]:
        for key in GRADE_FIELDS:
            run.pop(key, None)
    data["results"][0]["evaluator_results"] = [copy.deepcopy(SCENARIO)]
    data["assessment"]["advisory_results"] = {"battery-thermal": copy.deepcopy(ADVISORY)}
    return data


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_bundle_without_decisions_or_grade_is_accepted():
    stored = report(ungraded())
    assert stored["decisions"] == []
    assert stored["summaries"], "the run summary is still drawn"
    for summary in stored["summaries"]:
        for key in ("grade", "k", "n", "required_passes", "wilson95", "failures"):
            assert key not in summary, key


def test_each_evaluator_card_renders_without_a_grade():
    page = top(render(report(ungraded()), "html"))
    start = page.index("<article class='summary-card'")
    card = page[start : page.index("</article>", start)]
    assert "class='eval-row'" in card
    text = _text(card)
    for title in (ADVISORY["descriptor"]["title"], SCENARIO["descriptor"]["title"]):
        assert title in text, title
    assert "Stored overall status" not in text
    assert "overall FAIL" not in text


def test_every_other_format_renders_without_a_grade():
    stored = report(ungraded())
    for fmt in ("json", "markdown", "table", "csv"):
        assert render(stored, fmt), fmt
