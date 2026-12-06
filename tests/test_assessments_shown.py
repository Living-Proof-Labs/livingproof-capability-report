"""The per-step ``results[].assessments`` a v6 bundle carries are shown on a FAIL report.

``fixtures/verifier-v6-assessments/47600809965/report.json`` is the capability-report
artifact from verification-reports-action run 47600809965 (Real G1 smoke report job),
made with capability-verifier 6.4.19. Its one FAIL trial stores four assessments (two
PASS, two FAIL, version 1.12.0) and a decision with ``failures: []``. The placeholder
case is built from it here: an evaluator declared at a commit has a prerelease version,
which bundle 1.1.0 cannot hold, so the verifier stores ``0.0.0`` and the real version
in ``provenance.evaluator_version``.
"""

import copy
import html
import json
from pathlib import Path

from livingproof_capability_report.core import digest, render

REPORT = Path(__file__).parent / "fixtures/verifier-v6-assessments/47600809965/report.json"
FAILING = {
    "hallway-lateral-limit": "lateral 0.60 m > 0.49 m at 10.46 s (trial 1)",
    "hallway-wall-contact": "wall contact depth 0.05 m at 10.54 s (trial 1)",
}
PASSING = {
    "hallway-exit-reached": "exit at 11.46 s <= 27.00 s (15.54 s spare) (trial 1)",
    "hallway-fall": "base height 0.75 m >= 0.50 m, lowest at 8.46 s (trial 1)",
}
REAL = "1.12.1-dev.4"
NOTE = f"Unreleased evaluator {REAL} at 0123abc; 0.0.0 is a placeholder"


def seal(report):
    report["source_bundle_sha256"] = digest(report["source_bundle"])
    return report


def fail_report():
    return json.loads(REPORT.read_text(encoding="utf-8"))


def placeholder_report():
    report = copy.deepcopy(fail_report())
    for item in report["source_bundle"]["results"][0]["assessments"]:
        item["version"] = "0.0.0"
        item["provenance"]["evaluator_version"] = REAL
        item["provenance"]["note"] = NOTE
    return seal(report)


def bare_report():
    report = copy.deepcopy(fail_report())
    report["source_bundle"]["results"][0]["assessments"] = []
    return seal(report)


def visible(page):
    return page[: page.index("<details class='lossless'>")]


def checks(page):
    return page.split("<div class='trial-checks'", 1)[1].split("</div>", 1)[0]


def test_fixture_is_the_v6_shape():
    report = fail_report()
    assessments = report["source_bundle"]["results"][0]["assessments"]
    assert [(a["version"], a["status"]) for a in assessments] == [
        ("1.12.0", "PASS"),
        ("1.12.0", "FAIL"),
        ("1.12.0", "FAIL"),
        ("1.12.0", "PASS"),
    ]
    assert report["decisions"][0]["failures"] == []
    assert report["decisions"][0]["status"] == "FAIL"


def test_fail_page_names_the_failing_steps_and_their_summaries():
    page = visible(render(fail_report(), "html"))
    block = checks(page)
    assert "Checks · trial 1" in block
    for step, summary in {**FAILING, **PASSING}.items():
        assert f"<strong>{step}</strong> {html.escape(summary)}" in block
    assert block.count("chip chip-fail") == 2 and block.count("chip chip-pass") == 2
    assert block.index("hallway-exit-reached") < block.index("hallway-fall")  # stored order
    assert "livingproof-scenario 1.12.0" in block
    assert "<th>Checks</th>" not in page  # the table keeps its columns


def test_fail_markdown_names_the_failing_steps_and_their_summaries():
    md = render(fail_report(), "markdown")
    assert "No failed checks." not in md
    assert "| Trial | Step | Status | Summary | Evaluator |" in md
    for step, summary in FAILING.items():
        assert f"| trial 1 | {step} | FAIL | {summary} | livingproof-scenario 1.12.0 |" in md
    for step in PASSING:
        assert step not in md  # the comment lists the checks that did not pass


def test_fail_text_output_names_the_failing_steps():
    text = render(fail_report(), "table")
    for step, summary in FAILING.items():
        assert f"Check stock-seed-01 {step}: FAIL · {summary} · livingproof-scenario 1.12.0" in text
    for step in PASSING:
        assert step not in text


def test_placeholder_version_shows_the_real_version_and_the_note():
    report = placeholder_report()
    page = visible(render(report, "html"))
    block = checks(page)
    assert f"livingproof-scenario {REAL} ({NOTE})" in block
    assert "livingproof-scenario 0.0.0" not in block
    assert block.count("0.0.0") == len(report["source_bundle"]["results"][0]["assessments"])
    md = render(report, "markdown")
    assert f"| livingproof-scenario {REAL} ({NOTE}) |" in md
    assert "livingproof-scenario 0.0.0" not in md
    text = render(report, "table")
    assert f"livingproof-scenario {REAL} ({NOTE})" in text
    assert "livingproof-scenario 0.0.0" not in text


def test_placeholder_without_a_recorded_version_is_not_shown_as_one():
    report = copy.deepcopy(placeholder_report())
    for item in report["source_bundle"]["results"][0]["assessments"]:
        del item["provenance"]["evaluator_version"], item["provenance"]["note"]
    seal(report)
    block = checks(visible(render(report, "html")))
    assert "livingproof-scenario" in block and "0.0.0" not in block


def test_a_bundle_without_assessments_renders_as_before():
    report = bare_report()
    page = visible(render(report, "html"))
    assert "trial-checks" not in page and "Checks ·" not in page
    md = render(report, "markdown")
    assert "No failed checks." in md and "**Checks**" not in md
    assert "Check stock-seed-01" not in render(report, "table")
    # The page with assessments is the same page plus the checks block.
    full = visible(render(fail_report(), "html"))
    start = full.index("<div class='trial-checks'")
    end = full.index("</ul></div>", start) + len("</ul></div>")
    assert full[:start] + full[end:] == page


def test_a_decision_that_stores_failures_keeps_showing_those():
    report = copy.deepcopy(fail_report())
    report["decisions"][0]["failures"] = [
        {"check": "hallway-lateral-limit", "observed": 0.6, "limit": 0.49, "unit": "m",
         "t": 10.46, "seed": 1}
    ]  # fmt: skip
    page = visible(render(report, "html"))
    assert "trial-checks" not in page
    assert "**Checks**" not in render(report, "markdown")
