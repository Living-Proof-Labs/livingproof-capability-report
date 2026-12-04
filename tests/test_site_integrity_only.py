"""A run whose only evaluator is Run Integrity still publishes (#177).

Since capability-verifier v4, a run that declares only Run Integrity has an
empty ``evaluator_results`` list (or none at all) on its trial. The result
lives in ``assessment.integrity_results``. The site used to refuse that as a
missing evaluator, which would have shown the "Evaluator" placeholder.
evaluator-run#92's smoke report is the fixture: one trial, ``stock-seed-01``,
no Scenario card, Run Integrity on the page.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from livingproof_capability_report import core
from livingproof_capability_report.evaluators import NO_EVALUATION, documents_for_summary
from livingproof_capability_report.site import assemble as site_tool

from test_site import REPO, _make_run_folder

HERE = Path(__file__).parent
SMOKE = HERE / "fixtures/evaluator-run-92-smoke"
# The site-bound report from livingproof-evaluator-run#92, Actions run
# 46229428727 (Reports Action v4 smoke, 29 Nov 2026).
SMOKE_JSON = SMOKE / "report.json"
SMOKE_HTML = SMOKE / "report.html"


def _smoke_report():
    return json.loads(SMOKE_JSON.read_text(encoding="utf-8"))


def _refresh_sums(folder: Path) -> None:
    names = list(site_tool.REPORT_FILES)
    if (folder / "thresholds.json").is_file():
        names.append("thresholds.json")
    (folder / "SHA256SUMS").write_text(
        "".join(
            f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n"
            for name in names
        ),
        encoding="utf-8",
    )


def _smoke_run_folder(tmp_path: Path) -> Path:
    html = SMOKE_HTML.read_text(encoding="utf-8")
    held = {
        match.removeprefix("evidence/"): b"evidence"
        for match in set(re.findall(r"evidence/[A-Za-z0-9._/-]+", html))
    }
    folder = _make_run_folder(
        tmp_path / "in",
        "hallway",
        run_id="46229428727",
        html_override=html,
        evidence_files=held,
        evaluator_results=[],
    )
    (folder / "report.json").write_bytes(SMOKE_JSON.read_bytes())
    _refresh_sums(folder)
    return folder


def test_the_evaluator_run_92_smoke_report_has_integrity_and_no_trial_evaluator():
    report = _smoke_report()
    result = report["source_bundle"]["results"][0]
    assert result["id"] == "stock-seed-01"
    assert not result.get("evaluator_results")
    stored = report["source_bundle"]["assessment"]["integrity_results"]
    assert "livingproof-run-integrity" in stored
    # The renderer already binds that result to this run.
    docs = documents_for_summary(report, report["summaries"][0])
    assert [doc["evaluator"]["id"] for doc in docs] == ["livingproof-run-integrity"]


def test_check_evaluators_accepts_the_evaluator_run_92_smoke_report():
    site_tool.check_evaluators(_smoke_report(), SMOKE_JSON)


def test_a_site_build_of_the_smoke_report_publishes_run_integrity_not_a_placeholder(
    tmp_path: Path,
):
    _smoke_run_folder(tmp_path)
    site_tool.build(tmp_path / "reports", tmp_path / "in", repository=REPO)
    run_dir = tmp_path / "reports/unitree-g1/stock-mujoco-hallway/runs/46229428727"
    published = (run_dir / "report.html").read_text(encoding="utf-8")
    assert "id='evaluator-livingproof-run-integrity'" in published
    assert "<h4>Run Integrity</h4>" in published
    assert "id='evaluator-livingproof-scenario'" not in published
    # The placeholder title the site check exists to prevent.
    assert "id='evaluator-Evaluator'" not in published
    assert re.search(r"<h4>Evaluator</h4>", published) is None
    # The site still scrubs Actions URLs; the evaluator markup itself is kept.
    stored = SMOKE_HTML.read_text(encoding="utf-8")
    start = stored.index("id='evaluator-livingproof-run-integrity'")
    end = stored.index("<div class='card evidence'>", start)
    assert stored[start:end] in published


def test_rendering_the_smoke_report_shows_run_integrity_not_a_placeholder():
    html = core.render(_smoke_report(), "html")
    assert "id='evaluator-livingproof-run-integrity'" in html
    assert "<h4>Run Integrity</h4>" in html
    assert "id='evaluator-livingproof-scenario'" not in html
    assert re.search(r"<h4>Evaluator</h4>", html) is None


def test_a_trial_with_no_evaluator_result_and_no_integrity_result_is_still_refused(
    tmp_path: Path,
):
    report = _smoke_report()
    del report["source_bundle"]["assessment"]["integrity_results"]
    with pytest.raises(
        site_tool.SiteError,
        match=r"stock-seed-01 has no evaluator result\. The report would show no evaluator card",
    ):
        site_tool.check_evaluators(report, Path("report.json"))

    folder = _make_run_folder(tmp_path / "in", "hallway", evaluator_results=[])
    with pytest.raises(
        site_tool.SiteError,
        match=r"trial-01 has no evaluator result\. The report would show no evaluator card",
    ):
        site_tool.build(tmp_path / "reports", tmp_path / "in", repository=REPO)
    assert folder.is_dir()


def test_the_refusal_says_what_the_report_would_show_not_a_placeholder_evaluator():
    """Since #207 a run with no evaluators shows no cards and the line
    NO_EVALUATION (tests/test_evaluator_summary.py renders it). The refusal must
    describe that, using the renderer's own line, and not the retired placeholder (#212)."""
    report = _smoke_report()
    del report["source_bundle"]["assessment"]["integrity_results"]
    with pytest.raises(site_tool.SiteError) as raised:
        site_tool.check_evaluators(report, Path("report.json"))
    assert str(raised.value) == (
        "report.json: stock-seed-01 has no evaluator result. The report would show no "
        f'evaluator card, only the line "{NO_EVALUATION}" Append the evaluator results '
        "to the bundle before rendering the report."
    )
    assert "placeholder" not in str(raised.value).lower()


def test_integrity_results_that_do_not_bind_to_the_trial_are_still_refused():
    report = _smoke_report()
    report["summaries"][0]["run_id"] = "some-other-run"
    with pytest.raises(
        site_tool.SiteError,
        match=r"stock-seed-01 has no evaluator result",
    ):
        site_tool.check_evaluators(report, Path("report.json"))


def test_an_empty_evaluator_results_list_is_accepted_when_integrity_binds():
    report = _smoke_report()
    report["source_bundle"]["results"][0]["evaluator_results"] = []
    site_tool.check_evaluators(report, Path("report.json"))


# Added in review (Vera): pins for the PR's other stated rules.


def _integrity_document(report):
    stored = report["source_bundle"]["assessment"]["integrity_results"]["livingproof-run-integrity"]
    return stored[0] if isinstance(stored, list) else stored


@pytest.mark.parametrize("field", ["title", "purpose"])
def test_a_covering_integrity_result_without_a_descriptor_field_is_refused(field):
    report = _smoke_report()
    _integrity_document(report)["descriptor"][field] = ""
    with pytest.raises(
        site_tool.SiteError,
        match=rf"stock-seed-01 evaluator livingproof-run-integrity descriptor has no {field}",
    ):
        site_tool.check_evaluators(report, Path("report.json"))


def test_a_covering_integrity_result_without_a_descriptor_is_refused():
    report = _smoke_report()
    del _integrity_document(report)["descriptor"]
    with pytest.raises(
        site_tool.SiteError,
        match=r"stock-seed-01 evaluator livingproof-run-integrity has no descriptor",
    ):
        site_tool.check_evaluators(report, Path("report.json"))


def test_integrity_only_covers_trials_that_a_bound_summary_lists():
    report = _smoke_report()
    report["summaries"][0]["result_ids"] = []
    with pytest.raises(site_tool.SiteError, match=r"stock-seed-01 has no evaluator result"):
        site_tool.check_evaluators(report, Path("report.json"))

    report = _smoke_report()
    extra = dict(report["source_bundle"]["results"][0], id="stock-seed-02")
    report["source_bundle"]["results"].append(extra)
    with pytest.raises(site_tool.SiteError, match=r"stock-seed-02 has no evaluator result"):
        site_tool.check_evaluators(report, Path("report.json"))
    report["summaries"][0]["result_ids"].append("stock-seed-02")
    site_tool.check_evaluators(report, Path("report.json"))


def test_a_summary_without_a_run_id_binds_no_integrity_result():
    report = _smoke_report()
    del report["summaries"][0]["run_id"]
    with pytest.raises(site_tool.SiteError, match=r"stock-seed-01 has no evaluator result"):
        site_tool.check_evaluators(report, Path("report.json"))
