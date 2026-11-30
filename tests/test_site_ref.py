# SPDX-License-Identifier: Apache-2.0
"""A run shows its single recorded `ref`, and the site never asks git (#215)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import site_fixture
from click.testing import CliRunner

from livingproof_capability_report.cli import report
from livingproof_capability_report.site import SiteError, build

CALLER = "Living-Proof-Labs/livingproof-unitree-g1"
SHA = "a" * 40
SCENARIO = site_fixture.DEFAULT_SCENARIOS[:1]


@pytest.fixture(autouse=True)
def no_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "no-git-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


def _runs(tmp_path: Path, ref: object = None) -> Path:
    runs = tmp_path / "in"
    (folder,) = site_fixture.write(runs, commit=SHA, tag=None, scenarios=SCENARIO)
    if ref is not None:
        record = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        record["ref"] = ref
        (folder / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return runs


def _chips(reports: Path) -> tuple[list[str], str]:
    """The unlinked chips on the reports index and the linked one in the scenario history."""
    pattern = r'<(?:a|span) class="release[^"]*"[^>]*>[^<]*</(?:a|span)>'
    index = re.findall(pattern, (reports / "index.html").read_text(encoding="utf-8"))
    history = (reports / "unitree-g1" / "stock-mujoco-hallway" / "index.html").read_text(
        encoding="utf-8"
    )
    (linked,) = re.findall(pattern, history)
    assert index
    return index, linked


def test_a_tag_ref_is_shown_as_recorded(tmp_path: Path):
    reports = tmp_path / "reports"
    build(reports, _runs(tmp_path, "v2.3.32"), repository=CALLER)
    index, linked = _chips(reports)
    assert all(chip.endswith(">v2.3.32</span>") for chip in index), index
    assert linked.endswith(">v2.3.32</a>"), linked
    assert f'href="https://github.com/{CALLER}/releases/tag/v2.3.32"' in linked


def test_a_commit_ref_is_shown_as_recorded(tmp_path: Path):
    reports = tmp_path / "reports"
    build(reports, _runs(tmp_path, SHA), repository=CALLER)
    index, linked = _chips(reports)
    assert all(chip.endswith(f">{SHA}</span>") for chip in index), index
    assert linked.endswith(f">{SHA}</a>"), linked
    assert f'href="https://github.com/{CALLER}/commit/{SHA}"' in linked


def test_an_older_run_without_ref_keeps_showing_its_commit(tmp_path: Path):
    reports = tmp_path / "reports"
    build(reports, _runs(tmp_path), repository=CALLER)
    index, linked = _chips(reports)
    assert all(chip.endswith(">commit</span>") for chip in index), index
    assert linked.endswith(">commit</a>"), linked
    assert f'href="https://github.com/{CALLER}/commit/{SHA}"' in linked


@pytest.mark.parametrize("ref", ["main", "v2.3", "2.3.32", "A" * 40, "v2.3.32<b>", 7])
def test_a_ref_that_is_neither_a_release_tag_nor_a_commit_is_refused(tmp_path: Path, ref):
    with pytest.raises(SiteError, match="unexpected ref"):
        build(tmp_path / "reports", _runs(tmp_path, ref), repository=CALLER)


def test_site_has_no_git_dir_option(tmp_path: Path):
    runs = _runs(tmp_path, "v2.3.32")
    result = CliRunner().invoke(
        report,
        [
            "site",
            str(tmp_path / "reports"),
            "--runs",
            str(runs),
            "--repository",
            CALLER,
            "--git-dir",
            str(tmp_path),
        ],
    )
    assert result.exit_code == 2
    assert "No such option '--git-dir'" in result.output
    with pytest.raises(TypeError):
        build(tmp_path / "reports", runs, repository=CALLER, git_dir=tmp_path)  # type: ignore[call-arg]
