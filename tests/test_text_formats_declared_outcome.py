"""The pull-request comment and the text report add no outcome lines of their own (#233).

The reporter used to write "**Expected:**" (the catalog mission), "**Actual · <robot>:**"
and "  Actual:" (its own failure count and primary-failure wording), and "Why runs
failed" bullets (from the stored failure summary, or from the trial failures on older
bundles). No evaluator declared any of it. The stored verdict line, the result table,
the per-trial details and the stored reproducibility finding stay.
"""

import pytest

from test_hallway import example, stored
from test_sections import bundle, report

from livingproof_capability_report import comment
from livingproof_capability_report.core import render

REPORTER_LINES = (
    "Expected:",
    "Actual",
    "Why runs failed",
    "primary failure",
    "No trial failed",
    "worst:",
    "— worst",
    "other first failures",
)


def _failed_reports(tmp_path):
    # Three verifier v1.12.0 bundles with a stored failure summary, and the older
    # example bundle whose "why" bullets were worked out from the trial failures.
    yield from ((name, report(bundle(name))) for name in ("g1", "go1", "t1"))
    yield "example", stored(example(tmp_path))


@pytest.mark.parametrize("fmt", ["markdown", "table"])
def test_failed_runs_carry_no_expected_actual_or_failure_bullets(tmp_path, fmt):
    for name, failed in _failed_reports(tmp_path):
        assert failed["summaries"][0]["grade"] == "FAIL", name
        text = render(failed, fmt)
        bodies = [text, comment.body([text])] if fmt == "markdown" else [text]
        for body in bodies:
            for line in REPORTER_LINES:
                assert line not in body, (name, fmt, line)
        assert "overall FAIL" in text, (name, fmt)
