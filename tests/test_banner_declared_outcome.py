"""The page banner shows no outcome that no evaluator declared (#227).

The banner keeps the eyebrow, the colour theme control, the run history, the stored
label, the title and the lede. The reporter used to add a robot-face grade mark with
"N successes, N%" and a PASS/FAIL chip built from the stored k, n and grade. No
evaluator declared any of it; the stored outcome stays in the Summary and the Markdown.
"""

import copy

import pytest

from test_sections import bundle, report

from livingproof_capability_report.core import render

OUTCOME = (
    "<div class='grades'>",
    "<div class='grade'>",
    "<svg",
    "successes,",
    "overall ",
    "chip-pass",
    "chip-fail",
    "chip-warn",
    "PASS",
    "FAIL",
    "INSUFFICIENT_EVIDENCE",
)


def _banner(stored):
    page = render(stored, "html")
    start = page.index("<header class='masthead'>")
    return page[start : page.index("</header>", start) + len("</header>")]


@pytest.mark.parametrize("name", ["g1", "go1", "t1"])
def test_the_banner_holds_no_outcome_of_the_reporters_own(name):
    stored = report(bundle(name))
    assert stored["summaries"], name
    banner = _banner(stored)
    assert "<h1>Living Proof Labs capability report</h1>" in banner
    for outcome in OUTCOME:
        assert outcome not in banner, (name, outcome)
    # The stored outcome is still on the page, outside the banner.
    page = render(stored, "html")
    assert "successes," in page[page.index("</header>") :]


def test_the_banner_does_not_change_with_the_stored_grade_or_counts():
    stored = report(bundle("g1"))
    plain = _banner(stored)
    for grade, k, n in (("PASS", 20, 20), ("PASS", 19, 20), ("INSUFFICIENT_EVIDENCE", 0, 20)):
        varied = copy.deepcopy(stored)
        for summary in varied["summaries"]:
            summary.update(grade=grade, k=k, n=n)
        assert _banner(varied) == plain, (grade, k, n)
