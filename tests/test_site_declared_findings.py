# SPDX-License-Identifier: Apache-2.0
"""Run lists show declared findings as they are, and never a failing label the reporter decides (#255)."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import site_fixture
from test_site import REPO, _make_run_folder

from livingproof_capability_report.site import assemble as site_tool

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import mock_reports  # noqa: E402

FINDING = "The walk was slightly off-centre."
NOTED = "Mock observation note"
SCORED = "Score only advisor"
FOOTFALL = "Demo data: Peak footfall 81 dB at 2.4 s, above the recorded 75 dB band."

_CHIP = re.compile(r'<(?:a|span) class="chip(?:\s[^"]*)?"[^>]*>\s*([^<]+)\s*</(?:a|span)>')
_ARTICLE = re.compile(r"<article\b[^>]*>.*?</article>", re.S)


def _advisory_with_finding() -> dict:
    return {
        "format": "livingproof-evaluator-result/1.3.0",
        "evaluator": {"id": "mock-observation-note", "kind": "advisory", "display_name": NOTED},
        "descriptor": {
            "title": NOTED,
            "purpose": "Notes what it measured.",
            "findings": [{"summary": FINDING}],
        },
    }


def _covering_evaluator() -> dict:
    return {
        "format": "livingproof-evaluator-result/1.1.0",
        "evaluator": {"id": "covering-scenario", "display_name": "Covering scenario"},
        "descriptor": {
            "title": "Covering scenario",
            "purpose": "Covers the trial and declares no finding.",
        },
    }


def _advisory_grade_only() -> dict:
    return {
        "format": "livingproof-evaluator-result/1.3.0",
        "evaluator": {"id": "score-only-advisor", "kind": "advisory", "display_name": SCORED},
        "descriptor": {"title": SCORED, "purpose": "Reports a numeric grade and no findings."},
        "grade": 80,
    }


def _chip_titles(html: str) -> list[str]:
    return [title.strip() for title in _CHIP.findall(html)]


def _history_row(html: str, run_id: str) -> str:
    for article in _ARTICLE.findall(html):
        if f"runs/{run_id}/" in article:
            return article
    raise AssertionError(f"no history row for {run_id}")


def _lists(tmp_path: Path) -> tuple[str, str, str, dict]:
    runs_in = tmp_path / "incoming"
    # Demo shape: the finding lives only in assessment.advisory_results, not in
    # results[].evaluator_results, which only has a covering evaluator.
    _make_run_folder(
        runs_in,
        "hallway",
        variant="stock-mujoco-hallway",
        capability="walk-hallway",
        grade="PASS",
        k=20,
        n=20,
        required_passes=18,
        evaluator_results=[_covering_evaluator()],
        advisory_results={"mock-observation-note": _advisory_with_finding()},
    )
    _make_run_folder(
        runs_in,
        "stairs",
        variant="stock-mujoco-stairs",
        capability="climb-stairs",
        grade="FAIL",
        evaluator_results=[_advisory_grade_only()],
    )
    reports_dir = tmp_path / "reports"
    site_tool.build(reports_dir, runs_in, repository=REPO)
    assert site_fixture.check_reports_tree(reports_dir, repository=REPO) == []
    index = (reports_dir / "index.html").read_text(encoding="utf-8")
    hallway = (reports_dir / "unitree-g1/stock-mujoco-hallway/index.html").read_text(
        encoding="utf-8"
    )
    stairs = (reports_dir / "unitree-g1/stock-mujoco-stairs/index.html").read_text(encoding="utf-8")
    stairs_run = json.loads(
        (reports_dir / "unitree-g1/stock-mujoco-stairs/runs/100/run.json").read_text(
            encoding="utf-8"
        )
    )
    return index, hallway, stairs, stairs_run


def test_run_lists_show_declared_findings_and_do_not_label_a_score_failing(tmp_path: Path):
    index, hallway, stairs, stairs_run = _lists(tmp_path)
    for page in (index, hallway):
        assert FINDING in page
        assert NOTED in _chip_titles(page)
    assert SCORED not in _chip_titles(index)
    assert SCORED not in _chip_titles(stairs)
    assert SCORED not in stairs
    labelled = stairs_run.get("failing_evaluators") or []
    assert all(
        item.get("id") != "score-only-advisor" and item.get("title") != SCORED for item in labelled
    )
    assert "failing" not in stairs.lower()


def test_demo_hallway_lists_show_the_advisory_finding_and_one_trust_chip(tmp_path: Path):
    reports = mock_reports.build_docs_reports(tmp_path / "html")
    history = (reports / "demo-data-hexapod/stock-lorem-corridor/index.html").read_text(
        encoding="utf-8"
    )
    row_003 = _history_row(history, "18100003")
    assert "Footfall noise" in _chip_titles(row_003)
    assert FOOTFALL in row_003
    row_001 = _history_row(history, "18100001")
    assert row_001.count('class="chip chip-integrity chip-integrity-inconclusive"') == 1
