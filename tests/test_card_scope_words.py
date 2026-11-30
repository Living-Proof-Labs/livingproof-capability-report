"""Art's review of PR 208 (#207): the no-evaluation line and a quiet card's scope.

A run with no evaluator results says so as a warning-level status line, styled
like the failure band. A quiet non-advisory card (no problems reported) says
what its tick means, in its panel and in its accessible name.
"""

import copy
import re

from livingproof_capability_report import html_theme
from livingproof_capability_report.core import render
from livingproof_capability_report.evaluators import render_marks, summary_front, views_from
from test_integrity_summary import SCENARIO, SUCCESS
from test_evaluator_cards import _two_evaluators
from test_sections import bundle, report

LINE = '<p class="no-evaluation" role="status">No evaluation was stored for this run.</p>'
CSS = """.no-evaluation {
  margin: 0.75rem 0 0;
  padding: 0.4rem 0.6rem;
  border-radius: 0.5rem;
  border-left: 3px solid var(--speak);
  background: color-mix(in srgb, var(--speak) 8%, var(--surface));
  font-weight: 650;
}"""
SCOPE = "No problems reported by this evaluator."


def _card(page):
    return page[page.index("<article class='summary-card'") : page.index("</article>")]


def test_a_run_without_evaluators_shows_the_status_line_on_a_fail_and_a_pass():
    failed = report(bundle("g1"))
    passed = report(bundle("g1"))
    passed["summaries"][0]["grade"] = "PASS"
    passed["summaries"][0]["k"] = passed["summaries"][0]["n"]
    for value in (failed, passed):
        card = _card(render(value, "html"))
        assert card.count(LINE) == 1
        assert card.endswith(LINE)


def test_the_status_line_is_styled_like_the_failure_band():
    assert CSS in html_theme.stylesheet()


def _labels(markup):
    return re.findall(r"<span class='eval-face' role='img' aria-label='([^']*)'", markup)


def test_a_quiet_non_advisory_card_states_its_scope_in_the_panel_and_its_name():
    front = summary_front(_two_evaluators(grade="FAIL", k=0, n=1))
    assert front.count(SCOPE) == 2
    labels = _labels(front)
    assert len(labels) == 2
    assert all(label.endswith(", no problems reported by this evaluator") for label in labels)
    assert labels[0] == "Scenario, no problems reported by this evaluator"


def test_a_card_with_findings_or_an_advisory_card_does_not_claim_no_problems():
    scenario = copy.deepcopy(SCENARIO)
    scenario["descriptor"]["findings"] = [{"text": "The robot left the route.", "tier": "verdict"}]
    speaking = render_marks(views_from([scenario]), group="g")
    assert SCOPE not in speaking
    assert "no problems reported" not in " ".join(_labels(speaking))
    quiet = render_marks(views_from([copy.deepcopy(SUCCESS)]), group="g")
    assert SCOPE in quiet
