"""The reporter draws no Test context section of its own (#232).

Mission, success criteria with their limits, world, robot and how the limits were
derived came from the scenario description and stored limits. No evaluator declares
them, so no run page may show them.
"""

from livingproof_capability_report.core import render
from test_sections import bundle, report

GONE = (
    "Test context",
    "<section class='context'>",
    "<dt>Mission</dt>",
    "Success criteria",
    "<dt>World</dt>",
    "Robot and configuration",
    "<dt>Lateral limit</dt>",
    "Stored limits",
    "<dt>Limits</dt>",
    "class='limit'",
)


def test_a_run_with_a_scenario_description_draws_no_test_context():
    data = bundle("g1")
    assert data["description"]["mission"]["success_criteria"]
    page = render(report(data), "html")
    assert "<section class='run-detail'>" in page
    for text in GONE:
        assert text not in page, text


def test_the_run_detail_card_is_named_for_the_trials_it_holds():
    page = render(report(bundle("g1")), "html")
    region = "<div class='card' tabindex='0' role='region' aria-label='Trials'>"
    assert page.count(region) == 1
    assert region + "<section class='run-detail'><section class='trials'>" in page
