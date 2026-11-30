"""An ungraded bundle 1.1.0 renders through the CLI; a partly graded one is refused (#252).

A run that nobody graded leaves out every grade field and every per-trial decision.
The reporter renders it in every format with no verdict and no grade table. A run
that drops its grade but keeps any one of the other grade fields is not treated as
ungraded: every format refuses it and names the field.
"""

import json

import pytest
from click.testing import CliRunner

from livingproof_capability_report.cli import report as cli
from test_hallway import example

FORMATS = ("json", "markdown", "html", "table", "csv")
GRADE_FIELDS = ("grade", "k", "n", "required_passes", "interval", "rationale", "failures")


def _strip(data):
    for result in data["results"]:
        result.pop("decision", None)
    data["assessment"].pop("decisions", None)
    for run in data["assessment"]["runs"]:
        for key in GRADE_FIELDS:
            run.pop(key, None)
    return data


def _write(manifest, data):
    manifest.write_text(json.dumps(data))
    return manifest


def test_every_format_renders_an_ungraded_bundle_without_a_verdict(tmp_path):
    manifest = example(tmp_path)
    _write(manifest, _strip(json.loads(manifest.read_text())))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 0, (fmt, result.output)
        assert "Traceback" not in result.output, fmt
    md = CliRunner().invoke(cli, ["render", str(manifest), "--format", "markdown"]).output
    assert "| Robot · configuration | Grade |" not in md
    assert "overall PASS" not in md and "overall FAIL" not in md
    stored = json.loads(
        CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"]).output
    )
    assert stored["decisions"] == []
    for summary in stored["summaries"]:
        assert not any(key in summary for key in ("grade", "k", "n", "wilson95", "failures"))


@pytest.mark.parametrize("kept", [k for k in GRADE_FIELDS if k != "grade"])
def test_a_run_that_keeps_one_grade_field_without_its_grade_is_refused(tmp_path, kept):
    manifest = example(tmp_path)
    data = json.loads(manifest.read_text())
    run = data["assessment"]["runs"][0]
    for key in GRADE_FIELDS:
        if key != kept:
            run.pop(key, None)
    _write(manifest, data)
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
        assert f"assessment run 0 has '{kept}' but no 'grade'" in result.output, fmt


def test_an_ungraded_run_still_needs_its_identity_fields(tmp_path):
    manifest = example(tmp_path)
    data = _strip(json.loads(manifest.read_text()))
    data["assessment"]["runs"][0].pop("run_id")
    _write(manifest, data)
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
        assert "assessment run 0 is missing required field 'run_id'" in result.output, fmt


def test_a_graded_run_whose_trials_have_no_decision_is_refused(tmp_path):
    manifest = example(tmp_path)
    data = json.loads(manifest.read_text())
    for result in data["results"]:
        result.pop("decision")
    data["assessment"].pop("decisions")
    manifest.write_text(json.dumps(data))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)


def test_a_graded_run_missing_one_trial_decision_is_refused(tmp_path):
    """Each run is all or nothing: a graded run needs a decision on every trial."""
    manifest = example(tmp_path)
    data = json.loads(manifest.read_text())
    dropped = data["assessment"]["runs"][0]["result_ids"][0]
    for result in data["results"]:
        if result["id"] == dropped:
            result.pop("decision")
    data["assessment"]["decisions"] = [
        d for d in data["assessment"]["decisions"] if d["result_id"] != dropped
    ]
    manifest.write_text(json.dumps(data))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
        assert dropped in result.output, (fmt, result.output)


def test_an_ungraded_run_whose_trials_keep_their_decisions_is_refused(tmp_path):
    """Each run is all or nothing: a run with no grade has no trial decisions."""
    manifest = example(tmp_path)
    data = json.loads(manifest.read_text())
    for run in data["assessment"]["runs"]:
        for key in GRADE_FIELDS:
            run.pop(key, None)
    manifest.write_text(json.dumps(data))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
