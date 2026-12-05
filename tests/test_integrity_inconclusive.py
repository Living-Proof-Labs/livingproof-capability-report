"""An INCONCLUSIVE run reads as not graded, with no percentage (#104).

livingproof-evaluator#38 / PR 51, result format 1.2.0: when no check applies the
run is INCONCLUSIVE with no percentage. The fixture is PR 51's
examples/integrity/all-not-applicable/result.json. A 1.x minor may add run
statuses, and a consumer treats any status it does not recognise as not graded.

The card shows only what the evaluator declared (#228): the reporter writes no
status line, scope line or "Not graded" sentence of its own. The not-graded state
shows in the card's neutral mark (test_integrity_inconclusive_mark.py).
"""

import copy
import html
import json
from pathlib import Path

from livingproof_capability_report.evaluators import summary_front

FIXTURES = Path(__file__).parent / "fixtures/integrity"
INCONCLUSIVE = json.loads((FIXTURES / "all-not-applicable.json").read_text(encoding="utf-8"))
SCENARIO = json.loads((FIXTURES / "scenario.json").read_text(encoding="utf-8"))
COMPLETED = json.loads((FIXTURES / "success.json").read_text(encoding="utf-8"))
RUN_ID = INCONCLUSIVE["integrity"]["run"]["id"]
RESULT_ID = "stock-seed-01"
COPY = "Not graded"
# Reporter-built lines removed by #228. None may appear for an integrity result.
REPORTER_LINES = (
    "<p class='meta'>Status: ",
    "<p class='meta'>Scope: ",
    "<p class='meta not-graded'>",
)


def _front(document, grade="PASS"):
    report = {
        "source_bundle": {
            "results": [{"id": RESULT_ID, "evaluator_results": [copy.deepcopy(SCENARIO)]}],
            "assessment": {"integrity_results": {"livingproof-run-integrity": document}},
        },
        "summaries": [
            {
                "run_id": document["integrity"]["run"]["id"],
                "result_ids": [RESULT_ID],
                "grade": grade,
                "k": 1,
                "n": 1,
            }
        ],
    }
    return summary_front(report)


def _panel(front):
    start = front.index("eval-name-full'>Run Integrity</span>")
    return front[start:]


def test_the_fixture_is_the_pr51_shape():
    run = INCONCLUSIVE["integrity"]["run"]
    assert INCONCLUSIVE["format"] == "livingproof-evaluator-result/1.2.0"
    assert run["test_system_status"] == "INCONCLUSIVE"
    assert "percentage" not in run


def _reporter_lines(front):
    panel = _panel(front)
    return [line for line in REPORTER_LINES if line in panel] + [
        text for text in ("Status: ", "Scope: ", COPY) if text in panel
    ]


def test_an_inconclusive_run_writes_no_status_scope_or_not_graded_line_and_no_percentage():
    document = copy.deepcopy(INCONCLUSIVE)
    document["integrity"]["run"]["scope"] = "the recorded trial files"
    front = _front(document)
    assert _reporter_lines(front) == []
    assert "the recorded trial files" not in front
    # Neutral: not a failing chip or speaking mark.
    assert "is-speaking" not in front
    assert "chip-fail" not in front
    assert "%</p>" not in _panel(front)
    # The run card writes no outcome of its own (#226), and nothing shows a failure.
    assert "Stored overall status" not in front
    assert "Needs attention" not in front
    assert "satisfied" not in front


def test_an_unrecognised_status_writes_no_status_or_not_graded_line():
    document = copy.deepcopy(INCONCLUSIVE)
    document["format"] = "livingproof-evaluator-result/1.3.0"
    document["integrity"]["run"]["test_system_status"] = "PARTIAL"
    front = _front(document)
    assert _reporter_lines(front) == []
    assert "PARTIAL" not in html.unescape(front)
    assert "Needs attention" not in front
    assert "satisfied" not in front


def test_recognised_statuses_get_no_not_graded_copy():
    front = _front(copy.deepcopy(COMPLETED))
    # A graded status has no bare status line, and the reporter writes no trust sentence (#199).
    assert "This run can be trusted." not in front
    assert "Status: COMPLETED" not in front
    assert _reporter_lines(front) == []
