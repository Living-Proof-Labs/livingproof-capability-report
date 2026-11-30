"""Compared repeats are one outcome plus the stored statement.

Fixtures are capability-verifier release v1.19.0 output (commit
cb7bfdfb22d3273005517b205886c1ac98c45b42, the first release with pull request 85),
regenerated at that tag with ``LIVINGPROOF_VERIFIER_VERSION=1.19.0``. ``identical``, ``disagreeing`` and ``single`` were exported by
``tools/verify_hallway.py --bundle-version 1.1.0`` from
``tests/fixtures/hallway/evidence-2.0.0``. The disagreement edits trial 2 and sets
the finding the way ``test_a_reproducibility_finding_is_not_a_robot_fail`` does.
The single trial sets ``compared`` false the way ``test_one_trial_is_not_a_comparison``
does. ``seeded`` is that commit's 1.0.0 plan from ``test_plan_comes_from_evidence``
(seeds 4, 5 and 6, seed 5 past the lateral limit). ``pause`` is
``Aggregator.aggregate`` on the released pause result plus that evidence record,
as ``test_compared_repeats_aggregate_for_a_pause_capability`` does. ``robot-fail``
is that commit's ``test_a_robot_fail_stays_a_robot_fail_beside_the_finding``:
trial 2's lateral value is 0.62 m and the same reproducibility finding is set,
so the grade is FAIL. The hallway
bundles carry robot-capability-specs ``description.json`` at d677bd9
(sha256 74413a9e7e00d722af5ac63a511d3d7df7619381addf244693af965253eb239c).
"""

import json
import re
from html import unescape
from pathlib import Path

from livingproof_capability_report.assessed import report_from_bundle
from livingproof_capability_report.core import load_bundle, render
from livingproof_capability_report.narrative import _interval
from livingproof_capability_report.steps import scenario_steps

FIXTURES = Path(__file__).parent / "fixtures/repeats"
HALLWAY = Path(__file__).parent / "fixtures/hallway-2.0.0"
LOSSLESS = "<details class='lossless'>"
DISCLOSURE = "<details class='eval-disclosure'"
RATE = re.compile(r"\d+ successes?, \d+%")
RING = re.compile(r"success-ring")
RANGE = "95% confidence range"
NOT_STORED = "Success rate not stored"


def _report(name):
    return report_from_bundle(load_bundle(FIXTURES / name / "manifest.json"))


def _run(name):
    bundle = json.loads((FIXTURES / name / "manifest.json").read_text())
    return bundle["assessment"]["runs"][0]


def _visible(page):
    page = page[: page.index(LOSSLESS)]
    page = re.sub(r"<style\b[^>]*>.*?</style>", "", page, flags=re.DOTALL)
    return unescape(re.sub(r"<[^>]+>", "\n", page))


def _face(page):
    """The summary card. Its bundles have no evaluator results, so it has no cards (#207)."""
    return page[: page.index("</article>")]


def _details(page):
    return page[page.index("</article>") : page.index(LOSSLESS)]


def test_summary_keeps_reproducibility_only_when_the_assessment_has_it():
    identical = _report("identical")["summaries"][0]
    stored = _run("identical")["reproducibility"]
    assert identical["reproducibility"] == stored
    assert identical["k"] is None and identical["n"] is None
    assert identical["wilson95"] == [None, None]
    seeded = _report("seeded")["summaries"][0]
    assert "reproducibility" not in seeded
    assert (seeded["k"], seeded["n"], seeded["grade"]) == (2, 3, "FAIL")
    older = report_from_bundle(load_bundle(HALLWAY / "manifest.json"))["summaries"][0]
    assert "reproducibility" not in older
    assert older["k"] == 1 and older["n"] == 3


def test_identical_repeats_show_the_statement_and_no_rate():
    report = _report("identical")
    statement = report["summaries"][0]["reproducibility"]["statement"]
    assert statement == "3 of 3 repeats agree"
    page = render(report, "html")
    face, details, visible = _face(page), _details(page), _visible(page)
    markdown = render(report, "markdown")
    for where in (face, details, markdown):
        assert statement in where
    assert "Stored overall status: PASS" in face
    assert "<p class='assessment-failure'" not in face
    assert "<section class='verdict'" in details
    assert f"<li>{statement}</li>" in details
    assert "3 repeats" in markdown
    assert "N=" not in markdown and "N=" not in visible
    for banned in (NOT_STORED, RANGE, "successes,", "% success", "100%"):
        assert banned not in visible, banned
    assert RATE.search(visible) is None
    assert RING.search(face) is None and RING.search(details) is None
    # The scenario panels are no longer in the report (#207); scenario_steps still builds them.
    steps = scenario_steps(report)
    assert ">Steps</h2>" not in page
    assert "Steps, by success" not in steps
    assert ">Steps</h2>" in steps
    assert "hallway-exit-reached · v1.0.0" in steps
    assert "3 successes, 100%" not in steps


def test_disagreement_is_called_out_and_the_differing_repeats_stay_closed():
    report = _report("disagreeing")
    block = report["summaries"][0]["reproducibility"]
    detail = block["finding"]["detail"]
    assert report["summaries"][0]["grade"] == "INSUFFICIENT_EVIDENCE"
    assert "statement" not in block and block["finding"]["kind"] == "test-system"
    page = render(report, "html")
    face, visible = _face(page), _visible(page)
    callout = f"<p class='assessment-failure'>Overall INSUFFICIENT_EVIDENCE. {detail}</p>"
    assert callout in face
    assert face.index(callout) < face.index("<p class='no-evaluation'>")
    assert DISCLOSURE not in page
    steps = scenario_steps(report)
    for row in block["differing"]:
        assert row["sha256"] not in page[: page.index(LOSSLESS)]
        assert row["sha256"] in steps
        assert f"index {row['index']}" in steps
        assert row["outcome"] in steps
    assert "Differing repeats" in steps and "Differing repeats" not in face
    shown = page[: page.index(LOSSLESS)]
    for banned in (NOT_STORED, RANGE, "successes,", "% success", "repeats agree"):
        assert banned not in visible, banned
    assert RATE.search(visible) is None
    assert RING.search(shown) is None
    markdown = render(report, "markdown")
    assert detail in markdown
    verdict = next(line for line in markdown.splitlines() if line.startswith("unitree"))
    assert verdict.endswith("FAIL.") and not verdict.endswith("..")
    assert "N=" not in markdown and "3 repeats" in markdown
    assert "| — |" in markdown


def test_a_single_trial_keeps_the_stored_rate():
    report = _report("single")
    summary = report["summaries"][0]
    assert "reproducibility" not in summary
    assert (summary["k"], summary["n"], summary["required_passes"]) == (1, 1, 1)
    interval = _run("single")["interval"]
    assert summary["wilson95"] == [interval["lower"], interval["upper"]]
    page = render(report, "html")
    visible = _visible(page)
    assert "1 success, 100%" in visible
    assert "100% required" in visible
    shown = f"95% confidence range for the success rate: {_interval(summary['wilson95'])}"
    assert shown not in page and shown in scenario_steps(report)
    assert "repeats agree" not in visible
    assert NOT_STORED not in visible
    markdown = render(report, "markdown")
    assert "1 success, 100%" in markdown
    assert "N=1" in markdown
    assert "repeats agree" not in markdown


def test_a_seeded_run_keeps_k_of_n_as_a_percentage():
    report = _report("seeded")
    summary = report["summaries"][0]
    assert "reproducibility" not in summary
    assert summary["wilson95"] == [
        _run("seeded")["interval"]["lower"],
        _run("seeded")["interval"]["upper"],
    ]
    page = render(report, "html")
    visible = _visible(page)
    assert "2 successes, 67%" in visible
    assert "% success" in visible
    shown = f"95% confidence range for the success rate: {_interval(summary['wilson95'])}"
    assert shown not in page and shown in scenario_steps(report)
    assert "repeats agree" not in visible
    assert NOT_STORED not in visible
    markdown = render(report, "markdown")
    assert "2 successes, 67%" in markdown
    assert "N=3" in markdown
    assert "repeats" not in markdown


def test_evidence_without_reproducibility_matches_the_current_wording():
    """Older bundles have numeric k and n and no reproducibility key."""
    report = report_from_bundle(load_bundle(HALLWAY / "manifest.json"))
    assert "reproducibility" not in report["summaries"][0]
    page = render(report, "html")
    visible = _visible(page)
    markdown = render(report, "markdown")
    assert "1 success, 33%" in visible
    assert "100% required" in page
    assert "repeats agree" not in visible and "repeats agree" not in markdown
    assert NOT_STORED not in visible
    assert "N=3" in markdown and " repeats" not in markdown


def test_a_pause_run_uses_the_same_statement_and_names_no_scenario():
    report = _report("pause")
    statement = report["summaries"][0]["reproducibility"]["statement"]
    assert report["summaries"][0]["capability"] == "pause"
    page = render(report, "html")
    visible = _visible(page)
    assert statement in _face(page) and statement in _details(page)
    assert "hallway" not in visible.lower()
    assert "hallway" not in render(report, "markdown").lower()
    for banned in (NOT_STORED, RANGE, "successes,", "% success"):
        assert banned not in visible, banned
    assert RING.search(page[: page.index(LOSSLESS)]) is None


def _stored(name):
    return json.loads((FIXTURES / name / "manifest.json").read_text())


def _with_verified_evidence(bundle):
    state = {
        result["id"]: {item["id"]: "verified" for item in result["evidence"]}
        for result in bundle["results"]
    }
    return report_from_bundle({"bundle": bundle, "evidence_state": state})


def test_every_format_of_a_compared_run_names_the_statement_and_no_rate():
    """HTML, markdown, JSON and the terminal line carry the statement. CSV is per decision."""
    report = _report("identical")
    statement = report["summaries"][0]["reproducibility"]["statement"]
    rendered = {fmt: render(report, fmt) for fmt in ("html", "markdown", "json", "csv", "table")}
    visible = _visible(rendered["html"])
    assert statement in visible
    assert statement in rendered["markdown"]
    assert statement in rendered["json"]
    assert f"PASS. {statement}." in rendered["table"]
    assert statement not in rendered["csv"]
    assert "PASS" in rendered["csv"]
    for fmt, text in rendered.items():
        body = visible if fmt == "html" else text
        for banned in (NOT_STORED, RANGE, "3 successes, 100%"):
            assert banned not in body, (fmt, banned)


def test_a_compared_run_stays_beside_a_seeded_rate():
    """One bundle can hold both. The seeded run keeps its percentage; the repeats do not borrow it."""
    identical, seeded = _stored("identical"), _stored("seeded")
    bundle = {
        "schema_version": "1.1.0",
        "producer": identical["producer"],
        "description": identical["description"],
        "results": identical["results"] + seeded["results"],
        "assessment": {
            "format": identical["assessment"]["format"],
            "policy": identical["assessment"]["policy"],
            "aggregation": identical["assessment"]["aggregation"],
            "decisions": identical["assessment"]["decisions"] + seeded["assessment"]["decisions"],
            "runs": identical["assessment"]["runs"] + seeded["assessment"]["runs"],
        },
    }
    report = _with_verified_evidence(bundle)
    assert report["summaries"][0]["reproducibility"]["statement"] == "3 of 3 repeats agree"
    assert "reproducibility" not in report["summaries"][1]
    assert (report["summaries"][1]["k"], report["summaries"][1]["n"]) == (2, 3)
    page = render(report, "html")
    assert "<h2>This run</h2>" not in page
    steps = scenario_steps(report)
    starts = [match.start() for match in re.finditer("<h2>This run</h2>", steps)]
    assert len(starts) == 2
    compared = steps[starts[0] : starts[1]]
    seeded_card = steps[starts[1] :]
    assert "3 of 3 repeats agree" in compared and "success-ring" not in compared
    assert "2 successes, 67%" not in compared and NOT_STORED not in compared
    assert "2 successes, 67%" in seeded_card and "success-ring" in seeded_card
    assert "3 of 3 repeats agree" not in seeded_card
    assert NOT_STORED not in _visible(page)


def test_a_robot_fail_stays_a_fail_beside_the_finding():
    report = _report("robot-fail")
    summary = report["summaries"][0]
    detail = summary["reproducibility"]["finding"]["detail"]
    assert summary["grade"] == "FAIL"
    assert summary["k"] is None and summary["wilson95"] == [None, None]
    assert "statement" not in summary["reproducibility"]
    assert [row["index"] for row in summary["reproducibility"]["differing"]] == [1, 2, 3]
    page = render(report, "html")
    face, visible = _face(page), _visible(page)
    assert f"<p class='assessment-failure'>Overall FAIL. {detail}</p>" in face
    for row in summary["reproducibility"]["differing"]:
        assert row["sha256"] not in face
        assert row["sha256"] in scenario_steps(report)
    for banned in (NOT_STORED, RANGE, "successes,", "% success", "repeats agree"):
        assert banned not in visible, banned
    assert RING.search(page[: page.index(LOSSLESS)]) is None
    markdown = render(report, "markdown")
    assert detail in markdown and "does not pass" in markdown
    assert "successes," not in markdown and NOT_STORED not in markdown
    table = render(report, "table")
    assert "overall FAIL." in table
    assert NOT_STORED not in table and "successes," not in table


def _actual_lines(report):
    """The robot card's Actual line in HTML, Markdown and the terminal table."""
    page = render(report, "html")
    html = re.findall(r"<p><strong>Actual:</strong> ([^<]*)</p>", page)
    markdown = [
        line.split(":** ", 1)[1]
        for line in render(report, "markdown").splitlines()
        if line.startswith("**Actual")
    ]
    table = [
        line.removeprefix("  Actual: ")
        for line in render(report, "table").splitlines()
        if line.startswith("  Actual: ")
    ]
    return [unescape(line) for line in html], markdown, table


def test_disagreeing_repeats_never_say_no_trial_failed_and_quote_the_stored_finding():
    report = _report("disagreeing")
    block = report["summaries"][0]["reproducibility"]
    detail = block["finding"]["detail"]
    assert block["identical"] is False and "statement" not in block
    html, markdown, table = _actual_lines(report)
    expected = f"The repeats disagreed. {detail}"
    assert html == [expected]
    assert markdown == [expected]
    assert table == [expected]
    for text in (render(report, "html"), render(report, "markdown"), render(report, "table")):
        assert "No trial failed" not in text
        assert RATE.search(text) is None


def test_the_terminal_run_line_carries_the_stored_finding_when_repeats_disagree():
    for name, grade in (("disagreeing", "INSUFFICIENT_EVIDENCE"), ("robot-fail", "FAIL")):
        report = _report(name)
        detail = report["summaries"][0]["reproducibility"]["finding"]["detail"]
        lines = render(report, "table").splitlines()
        run = next(line for line in lines if line.startswith("Run "))
        assert run == f"Run unitree-g1/stock: overall {grade}. {detail}", name


def test_a_robot_fail_with_disagreeing_repeats_keeps_its_failures_and_says_they_disagreed():
    report = _report("robot-fail")
    detail = report["summaries"][0]["reproducibility"]["finding"]["detail"]
    html, markdown, table = _actual_lines(report)
    assert html == [
        f"1 failures; primary failure: hallway-lateral-limit in 1 (trials 2). "
        f"The repeats disagreed. {detail}"
    ]
    assert (
        markdown
        == table
        == [
            f"1 failures; primary failure: lateral limit exceeded in 1 (trial 2). "
            f"The repeats disagreed. {detail}"
        ]
    )


def test_agreeing_single_seeded_and_no_key_actual_lines_are_unchanged():
    no_key = report_from_bundle(load_bundle(HALLWAY / "manifest.json"))
    assert _actual_lines(_report("identical")) == (
        ["No trial failed."],
        ["No trial failed."],
        ["No trial failed."],
    )
    single = "No trial failed: 1 success, 100%."
    assert _actual_lines(_report("single")) == ([single], [single], [single])
    seeded = "1 failure, 33%; primary failure: lateral limit exceeded in 1 (seed 5)."
    assert _actual_lines(_report("seeded")) == (
        ["1 failure, 33%; primary failure: hallway-lateral-limit in 1 (seeds 5)."],
        [seeded],
        [seeded],
    )
    key = "2 failures, 67%; primary failure: lateral limit exceeded in 2 (trials 2, 3)."
    assert _actual_lines(no_key) == (
        ["2 failures, 67%; primary failure: hallway-lateral-limit in 2 (trials 2, 3)."],
        [key],
        [key],
    )
    runs = {
        name: next(line for line in render(report, "table").splitlines() if line.startswith("Run "))
        for name, report in (
            ("identical", _report("identical")),
            ("single", _report("single")),
            ("seeded", _report("seeded")),
            ("no-key", no_key),
        )
    }
    assert runs == {
        "identical": "Run unitree-g1/stock: PASS. 3 of 3 repeats agree.",
        "single": "Run unitree-g1/stock: 1 success, 100%; overall PASS. 100% required.",
        "seeded": "Run unitree-g1/stock: 2 successes, 67%; overall FAIL. 100% required.",
        "no-key": "Run unitree-g1/stock: 1 success, 33%; overall FAIL. 100% required.",
    }


RELEASE_PRODUCER = {
    "id": "capability-verifier",
    "version": "1.19.0",
    "commit": "cb7bfdfb22d3273005517b205886c1ac98c45b42",
}


def test_repeat_fixtures_come_from_the_capability_verifier_release_tag():
    """Every repeat fixture names release v1.19.0, the first one with PR 85, and no dev build."""
    names = sorted(path.name for path in FIXTURES.iterdir() if path.is_dir())
    assert names == ["disagreeing", "identical", "pause", "robot-fail", "seeded", "single"]
    for name in names:
        for path in sorted((FIXTURES / name).rglob("*.json")):
            text = path.read_text()
            for banned in ("209db38", "DEV", '"0.0.0"', "placeholder"):
                assert banned not in text, (path, banned)
        bundle = _stored(name)
        assert bundle["producer"] == RELEASE_PRODUCER, name
        for result in bundle["results"]:
            assert "producer" not in result["provenance"], (name, result["id"])
