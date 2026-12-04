# SPDX-License-Identifier: Apache-2.0
"""The site pages never show an outcome that no evaluator declared (#254).

The reporter's stored run grade is FAIL here, but both evaluators are advisory and neither
declares a failure, a pass or a finding. So no page may call a run failed or passed, count
failures, show an outcome badge or pip, or order scenarios by outcome.
"""

from __future__ import annotations

import re
from pathlib import Path

import site_fixture
from test_site import REPO, _make_run_folder

from livingproof_capability_report.site import assemble as site_tool

OUTCOME_WORD = re.compile(r"\b(?:fail|failed|failing|failure|failures|pass|passed|passes)\b", re.I)
OUTCOME_MARKUP = re.compile(r"badge|pip|is-fail|is-pass|fail-count|pass-count|all-pass", re.I)


def _advisory(evaluator_id: str, title: str) -> dict:
    return {
        "format": "livingproof-evaluator-result/1.3.0",
        "evaluator": {
            "id": evaluator_id,
            "kind": "advisory",
            "display_name": title,
        },
        "descriptor": {"title": title, "purpose": "Reports what it measured and grades nothing."},
        "advisory": {"summary": "Measured values only."},
    }


def _build(tmp_path: Path) -> Path:
    runs_in = tmp_path / "incoming"
    # "Climb stairs" sorts before "Walk the hallway". An outcome sort would put the FAIL first.
    _make_run_folder(
        runs_in,
        "hallway",
        variant="stock-mujoco-hallway",
        capability="walk-hallway",
        grade="FAIL",
        evaluator_results=[_advisory("mock-a", "Mock A")],
    )
    _make_run_folder(
        runs_in,
        "stairs",
        variant="stock-mujoco-stairs",
        capability="climb-stairs",
        grade="PASS",
        k=1,
        n=1,
        required_passes=1,
        evaluator_results=[_advisory("mock-b", "Mock B")],
    )
    reports_dir = tmp_path / "docs" / "reports"
    site_tool.build(reports_dir, runs_in, repository=REPO)
    assert site_fixture.check_reports_tree(reports_dir, repository=REPO) == []
    return reports_dir


def test_pages_show_no_outcome_the_evaluators_did_not_declare(tmp_path: Path):
    reports_dir = _build(tmp_path)
    robot = reports_dir / "unitree-g1"
    pages = {
        "index": reports_dir / "index.html",
        "hallway history": robot / "stock-mujoco-hallway" / "index.html",
        "stairs history": robot / "stock-mujoco-stairs" / "index.html",
    }
    for name, path in pages.items():
        text = path.read_text(encoding="utf-8")
        assert not OUTCOME_WORD.findall(text), (name, OUTCOME_WORD.findall(text))
        assert not OUTCOME_MARKUP.findall(text), (name, OUTCOME_MARKUP.findall(text))


def test_index_lists_scenarios_by_title_not_by_outcome(tmp_path: Path):
    reports_dir = _build(tmp_path)
    index = (reports_dir / "index.html").read_text(encoding="utf-8")
    labels = re.findall(r'<a class="card-link"[^>]*aria-label="([^"]+)"', index)
    assert labels == ["Climb stairs, latest report", "Walk the hallway, latest report"]
