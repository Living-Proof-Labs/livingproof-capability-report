"""The run summary card shows no outcome that no evaluator declared (#226).

The card keeps the run's stored capability title, its run time and the evaluator cards.
The reporter used to add a success ring, "N% success", "N successes, N%", "Stored overall
status" and a bold outcome sentence, and to decide on its own that a run failed
(``_run_failed``: a grade other than PASS, or fewer successes than trials, even with a
stored PASS). No evaluator declared any of it.
"""

import copy
import json
from pathlib import Path

from livingproof_capability_report.evaluators import summary_front

SCENARIO = json.loads(
    (Path(__file__).parent / "fixtures/integrity/scenario.json").read_text(encoding="utf-8")
)
OUTCOME = (
    "<svg class='success-ring'",
    "<p class='pct'>",
    "<p class='count'>",
    "Stored overall status",
    "assessment-failure",
    "% success",
    "successes,",
    "overall FAIL",
)


def _report(grade, k, n):
    """One run whose only evaluator, Scenario, reported no findings."""
    assert SCENARIO["descriptor"]["findings"] == []
    return {
        "source_bundle": {
            "results": [{"id": "trial-1", "evaluator_results": [copy.deepcopy(SCENARIO)]}],
            "assessment": {},
        },
        "summaries": [
            {
                "run_id": "walk-hallway-run",
                "capability": "walk-hallway",
                "result_ids": ["trial-1"],
                "grade": grade,
                "k": k,
                "n": n,
            }
        ],
    }


def test_the_card_holds_the_title_time_and_evaluators_and_no_outcome():
    card = summary_front(_report("FAIL", 12, 20))
    assert "<h2 class='run-title'>walk-hallway</h2>" in card
    assert "class='run-time" in card
    assert "eval-name-full'>Scenario</span>" in card
    for outcome in OUTCOME:
        assert outcome not in card, outcome


def test_the_reporter_does_not_call_a_run_failed_that_no_evaluator_reported():
    """A stored FAIL, or a PASS with fewer successes than trials, reads as the evaluators say."""
    clean = summary_front(_report("PASS", 20, 20))
    assert "1 evaluator is satisfied." in clean
    assert "is-speaking" not in clean
    for grade, k, n in (("FAIL", 12, 20), ("PASS", 19, 20), ("INSUFFICIENT_EVIDENCE", 0, 20)):
        assert summary_front(_report(grade, k, n)) == clean, (grade, k, n)
