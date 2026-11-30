"""A card title comes only from the evaluator's declared descriptor title (#250).

The run summary card used to take its heading from the stored scenario description,
``source_bundle.description.mission.title``, which no evaluator declared.
"""

import re

from livingproof_capability_report import evaluators
from livingproof_capability_report.core import render
from test_sections import bundle, report

MISSION = "Stored mission title no evaluator declared (#250)"
HEADING = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.S)


def _headings(page: str) -> list[str]:
    return [re.sub(r"<[^>]+>", "", body) for _level, body in HEADING.findall(page)]


def test_rendered_report_has_no_mission_title_heading():
    data = bundle("g1")
    data["description"]["mission"]["title"] = MISSION
    page = render(report(data), "html")
    headings = _headings(page)
    assert headings, "the page has no headings at all"
    assert not [text for text in headings if MISSION in text], headings


def test_neither_hero_reads_the_mission_title():
    stored = {"source_bundle": {"description": {"mission": {"title": MISSION}}}}
    summary = {"capability": "walk-hallway", "k": 1, "n": 2, "grade": "FAIL"}
    for hero in (evaluators._hero, evaluators._compared_hero):
        html = hero(stored, summary)
        assert MISSION not in html, hero.__name__
        assert not [text for text in _headings(html) if MISSION in text], hero.__name__
