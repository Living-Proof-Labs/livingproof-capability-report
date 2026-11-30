"""A saved report built from a 1.0.0 bundle re-renders as before #259 (#252).

In a 1.0.0 bundle the reporter made every decision, so its stored results carry
none. The decision-optional rule from #252 applies only to 1.1.0 bundles. The
fixture is capability-verifier v1.1.1's released report.json, the file the
release's registry smoke renders.
"""

import copy
import json
from pathlib import Path

from click.testing import CliRunner

from livingproof_capability_report.cli import report as cli
from livingproof_capability_report.core import render

SAVED = Path(__file__).parent / "fixtures" / "verifier-v1.1.1" / "report.json"
FORMATS = ("json", "markdown", "html", "table", "csv")


def test_the_fixture_is_a_report_from_a_1_0_0_bundle():
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    assert saved["source_bundle"]["schema_version"] == "1.0.0"
    assert len(saved["decisions"]) == 8
    assert not any("decision" in result for result in saved["source_bundle"]["results"])


def test_a_1_0_0_bundle_report_re_renders_in_every_format(tmp_path):
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(SAVED), "--format", fmt])
        assert result.exit_code == 0, (fmt, result.output)
    table = CliRunner().invoke(cli, ["render", str(SAVED)])
    assert table.exit_code == 0, table.output
    assert "Separate contexts" in table.output
    out = tmp_path / "copy.json"
    copied = CliRunner().invoke(cli, ["render", str(SAVED), "--format", "json", "-o", str(out)])
    assert copied.exit_code == 0, copied.output
    assert len(json.loads(out.read_text(encoding="utf-8"))["decisions"]) == 8


def test_a_1_0_0_bundle_report_still_needs_a_decision_for_every_result():
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    dropped = copy.deepcopy(saved)
    dropped["decisions"] = dropped["decisions"][1:]
    for fmt in FORMATS:
        try:
            render(dropped, fmt)
        except ValueError as exc:
            assert "Invalid stored decisions" in str(exc)
        else:
            raise AssertionError(f"{fmt}: a missing decision was accepted")


def test_a_1_0_0_bundle_report_with_no_decisions_is_refused(tmp_path):
    """A 1.0.0 report with its decisions emptied is refused, as before #259."""
    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    saved["decisions"] = []
    path = tmp_path / "report.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(path), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
        assert "Invalid stored decisions" in result.output, (fmt, result.output)


def test_a_1_0_0_bundle_report_with_an_ungraded_summary_is_refused():
    """Only a 1.1.0 bundle may have an ungraded run; a 1.0.0 summary needs its grade."""
    import pytest

    saved = json.loads(SAVED.read_text(encoding="utf-8"))
    ids = [d["result_id"] for d in saved["decisions"]]
    saved["summaries"] = [{"capability": "c", "run_id": "r", "result_ids": ids}]
    for fmt in FORMATS:
        with pytest.raises(ValueError, match="summary grade"):
            render(saved, fmt)
