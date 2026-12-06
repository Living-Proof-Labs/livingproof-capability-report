"""Every demo trust-check result sends its own facts rows, and the page shows them (#198)."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402
from livingproof_capability_report import core  # noqa: E402

ROW_TITLE = re.compile(
    r"<p class='eval-check-title'>(?:<span class='visually-hidden'>[^<]*</span>)?([^<]*)[<]"
)

# The demo run whose evaluators are all advisory has no trust check (#218).
ADVISORY_ONLY = "18100007"


def test_every_demo_integrity_result_sends_facts_rows_and_the_page_lists_them():
    seen = 0
    for name, report, _meta in mock_reports.catalog():
        results = report["source_bundle"]["assessment"].get("integrity_results") or {}
        if name == ADVISORY_ONLY:
            assert not results, name
            continue
        assert results, name
        page = core.render(report, "html")
        titles = set(ROW_TITLE.findall(page))
        for key, result in results.items():
            facts = result["descriptor"].get("facts") or []
            assert facts, f"{name}: {key} has no facts rows"
            for row in facts:
                assert html.escape(row["label"], quote=False) in titles, (name, row["label"])
            seen += 1
    assert seen == len(mock_reports.catalog()) - 1
