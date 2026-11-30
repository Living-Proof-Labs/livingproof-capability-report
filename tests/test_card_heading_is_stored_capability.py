"""The run card heading is the run's stored capability (#250).

A stored capability that matches no fixture value and a mission title that
differs from it: the card heading is the stored capability, and only that.
"""

import re

from livingproof_capability_report import evaluators
from livingproof_capability_report.core import render
from test_sections import bundle, report

CAPABILITY = "Stored capability no fixture uses (#250)"
MISSION = "Stored mission title that differs (#250)"
RUN_TITLE = re.compile(r"<h2 class='run-title'>(.*?)</h2>", re.S)


def test_rendered_card_heading_is_the_stored_capability():
    data = bundle("g1")
    data["description"]["mission"]["title"] = MISSION
    for run in data["assessment"]["runs"]:
        run["capability"] = CAPABILITY
    page = render(report(data), "html")
    start = page.index("<article class='summary-card'")
    card = page[start : page.index("</article>", start)]
    assert RUN_TITLE.findall(card) == [CAPABILITY]


def test_both_heroes_head_with_the_stored_capability():
    stored = {"source_bundle": {"description": {"mission": {"title": MISSION}}}}
    summary = {"capability": CAPABILITY, "k": 1, "n": 2, "grade": "FAIL"}
    for hero in (evaluators._hero, evaluators._compared_hero):
        assert RUN_TITLE.findall(hero(stored, summary)) == [CAPABILITY], hero.__name__
