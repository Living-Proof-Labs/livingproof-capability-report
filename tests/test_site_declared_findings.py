# SPDX-License-Identifier: Apache-2.0
"""Run lists show declared findings as they are, and never a failing label the reporter decides (#255)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import site_fixture
from test_site import REPO, _make_run_folder

from livingproof_capability_report.site import assemble as site_tool

FINDING = "The walk was slightly off-centre."
NOTED = "Mock observation note"
SCORED = "Score only advisor"

_CHIP = re.compile(r'<(?:a|span) class="chip(?:\s[^"]*)?"[^>]*>\s*([^<]+)\s*</(?:a|span)>')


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


def _advisory_grade_only() -> dict:
    return {
        "format": "livingproof-evaluator-result/1.3.0",
        "evaluator": {"id": "score-only-advisor", "kind": "advisory", "display_name": SCORED},
        "descriptor": {"title": SCORED, "purpose": "Reports a numeric grade and no findings."},
        "grade": 80,
    }


def _chip_titles(html: str) -> list[str]:
    return [title.strip() for title in _CHIP.findall(html)]


def _lists(tmp_path: Path) -> tuple[str, str, str, dict]:
    runs_in = tmp_path / "incoming"
    _make_run_folder(
        runs_in,
        "hallway",
        variant="stock-mujoco-hallway",
        capability="walk-hallway",
        grade="PASS",
        k=20,
        n=20,
        required_passes=18,
        evaluator_results=[_advisory_with_finding()],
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
