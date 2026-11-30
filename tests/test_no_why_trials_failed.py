"""The reporter draws no "Why trials failed" section of its own (#229).

The heading, the "counted once, under the primary failure" sentence and the
Primary failure table came from the verifier's ``failure_summary``, which no
evaluator declares. A run that still stores one renders without them.
"""

import pytest
from test_sections import bundle, report

from livingproof_capability_report import sections
from livingproof_capability_report.core import render


@pytest.mark.parametrize("name", ["g1", "go1", "t1"])
def test_a_run_with_a_stored_failure_summary_has_no_why_trials_failed(name):
    stored = report(bundle(name))
    runs = stored["source_bundle"]["assessment"]["runs"]
    assert any(run.get("failure_summary") for run in runs), name
    page = render(stored, "html")
    assert "Why trials failed" not in page
    assert "counted once, under the primary failure" not in page
    assert "<table class='primary'>" not in page
    assert "<th>Primary failure</th>" not in page
    for summary in stored["summaries"]:
        assert "Why trials failed" not in sections.failures(stored, summary)
