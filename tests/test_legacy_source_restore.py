"""Already-published pages with the pre-#149 Source line must still restore.

Rivet's decision on PR 151: refresh the tracked G1 fixture to the new Source wording;
do not keep a dated copy of those bytes (git history already has them); accept the
legacy form for already-published pages, and prove one restores unchanged. New
renders keep the new Source text.

The only difference between the pre-#149 G1 reports and the tracked fixture is the
Health Source line, ``Source <repo>@v1.2.0 (c30941ba7b70)`` versus
``Source <repo>@v1.2.0``. Reconstructing that line from the current fixture recovers
the published bytes (the digests below are the pre-#149 SHA-256 sums).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from livingproof_capability_report.core import render
from livingproof_capability_report.trusted_viewer import TrustedViewer
from livingproof_capability_report.viewer_page import (
    compose_viewer_page,
    shell_after_removing_viewer,
    validate_viewer_page,
)
from test_advisory import BATTERY_COMMIT, load_advisory, provenance_record, with_maps
from test_sections import bundle
from test_site_validated_viewer_runs import FIXTURE, REPOSITORY, RUN, VIEWER, _digests, _next, _site
from test_site_validated_viewer_runs_gaps import _frame
from test_trusted_viewer import sha

ROOT = Path(__file__).resolve().parents[1]
REAL_G1 = ROOT / "tests/fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock"

NEW_HEALTH_SOURCE = "Source Living-Proof-Labs/livingproof-evaluator-health@v1.2.0"
LEGACY_HEALTH_SOURCE = "Source Living-Proof-Labs/livingproof-evaluator-health@v1.2.0 (c30941ba7b70)"

# Pre-#149 published G1 report bytes (commit 13dd6ad^).
LEGACY_G1_DIGESTS = {
    "report.html": "b40f64361e44c44c4f179186c02cb6d60757fc9ff0f5dd2429bbae29e6ec8466",
    "report.md": "8306f30558acb162d7504d8dc97be02b6e217add2f3dceb8bdfbe7f11eebbbd3",
    "report.txt": "7ee3a1b65d39066ec63d05213332a8aa594142cce68ee97dc8a88b4451274ffe",
}

# Tracked fixture after #149, so the new-format reports stay pinned beside the restore test.
NEW_G1_DIGESTS = {
    "report.html": "b7fa7b86fdaff75e0cde23ebd19ee0d0f0a35ae2ce3e818d8aeccd69a060d178",
    "report.md": "0a5bf305d8d9811c00637a6c064e89ddd9c74f2171d97dfbad44c753fb1dad46",
    "report.txt": "df4a79f7d1cdca6c9d405dbc602c3639c93429ac145a944f9fac450cdc4a12be",
}


def _has_source(text: str, line: str) -> bool:
    """True when ``line`` is a whole Source line, not a prefix of a longer one."""
    if f"<p class='meta'>{line}</p>" in text:
        return True
    # Since #162 the panel shows it as a labelled cell in its details row.
    if _cell(line) in text:
        return True
    return any(row.strip() == line for row in text.splitlines())


def _cell(line: str) -> str:
    """The Source line as the #162 details row shows it."""
    return f"<dt>Source</dt><dd>{line.removeprefix('Source ')}</dd>"


def _rewrite_source(text: str, old: str, new: str) -> str:
    assert _has_source(text, old), old
    if _cell(old) in text:
        updated = text.replace(_cell(old), _cell(new), 1)
    else:
        updated = text.replace(old, new, 1)
    assert _has_source(updated, new), new
    assert not _has_source(updated, old), old
    return updated


def _rewrite_g1_reports(folder: Path, *, to_legacy: bool = True) -> None:
    old, new = (NEW_HEALTH_SOURCE, LEGACY_HEALTH_SOURCE) if to_legacy else (
        LEGACY_HEALTH_SOURCE,
        NEW_HEALTH_SOURCE,
    )
    expected = LEGACY_G1_DIGESTS if to_legacy else NEW_G1_DIGESTS
    for name in ("report.html", "report.md", "report.txt"):
        path = folder / name
        path.write_text(_rewrite_source(path.read_text(encoding="utf-8"), old, new), encoding="utf-8")
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected[name], name


def _legacy_g1_incoming(tmp_path: Path) -> Path:
    runs = tmp_path / "legacy-g1"
    shutil.copytree(FIXTURE, runs)
    folder = next(runs.glob("*/*"))
    _rewrite_g1_reports(folder)
    _site().write_published_checksums(folder)
    return runs


def _health_pin(run: Path) -> TrustedViewer:
    return TrustedViewer(
        "livingproof-health",
        "1.2.0",
        "Living Proof Labs",
        "trusted-viewer/viewer.html",
        hashlib.sha256(VIEWER).hexdigest(),
        "livingproof-evaluator-health/1",
    )


def _install_health_viewer(run: Path) -> TrustedViewer:
    (run / "trusted-viewer/data").mkdir(parents=True)
    (run / "trusted-viewer/viewer.html").write_bytes(VIEWER)
    shutil.copyfile(run / "health.json", run / "trusted-viewer/data/recording.json")
    return _health_pin(run)


def _compose(run: Path, page: str, pin: TrustedViewer) -> str:
    report = json.loads((run / "report.json").read_bytes())
    return compose_viewer_page(
        page,
        report,
        trusted_viewers=[pin],
        asset_root=run,
        validate_shell=lambda value: _site().checked_report_html(value, "existing shell"),
    )


def _validate(run: Path, page: str, pin: TrustedViewer):
    report = json.loads((run / "report.json").read_bytes())
    return validate_viewer_page(
        page,
        report,
        trusted_viewers=[pin],
        asset_root=run,
        validate_shell=lambda value: _site().checked_report_html(value, "restored shell"),
    )


def _provenance_viewer(tmp_path: Path, ref: str):
    data = bundle("g1")
    all_hashes = [e["sha256"] for result in data["results"] for e in result["evidence"]]
    result, evidence = next(
        (item, entry)
        for item in data["results"]
        for entry in item["evidence"]
        if all_hashes.count(entry["sha256"]) == 1
    )
    selected = dict(
        run_id=result["provenance"]["run_id"],
        configuration=result["system"]["id"].rsplit("/", 1)[-1],
        index=1,
        observation_sha256=evidence["sha256"],
    )
    recording = {
        "format": "example-recording/1",
        "trials": [{"format": "example-recording/1", "trial": selected}],
    }
    raw = json.dumps(recording).encode()
    doc = load_advisory("battery-thermal")
    doc["advisory"]["trials"] = [dict(index=1, observation_sha256=evidence["sha256"])]
    doc["advisory"]["details_file"] = dict(uri="recording.json", sha256=sha(raw))
    stored = with_maps(
        data,
        results={"battery-thermal": doc},
        provenance={
            "battery-thermal": provenance_record("living-proof/battery-thermal", ref, BATTERY_COMMIT)
        },
    )
    asset = b"<!doctype html><p>Trusted generic fixture viewer</p>"
    (tmp_path / "viewer/data").mkdir(parents=True)
    (tmp_path / "viewer/viewer.html").write_bytes(asset)
    (tmp_path / "recording.json").write_bytes(raw)
    (tmp_path / "viewer/data/recording.json").write_bytes(raw)
    pin = TrustedViewer(
        "battery-thermal",
        "0.1.0",
        "Living Proof Labs",
        "viewer/viewer.html",
        sha(asset),
        "example-recording/1",
    )
    return tmp_path, stored, pin


def test_the_tracked_g1_fixture_keeps_the_new_source_bytes():
    for name, digest in NEW_G1_DIGESTS.items():
        text = (REAL_G1 / name).read_text(encoding="utf-8")
        assert _has_source(text, NEW_HEALTH_SOURCE)
        assert not _has_source(text, LEGACY_HEALTH_SOURCE)
        assert hashlib.sha256((REAL_G1 / name).read_bytes()).hexdigest() == digest


def test_a_new_g1_render_uses_the_new_source_line():
    report = json.loads((REAL_G1 / "report.json").read_text(encoding="utf-8"))
    for fmt in ("html", "markdown", "table"):
        rendered = render(report, fmt)
        assert _has_source(rendered, NEW_HEALTH_SOURCE), fmt
        assert not _has_source(rendered, LEGACY_HEALTH_SOURCE), fmt


def test_compose_and_validate_accept_a_pre_149_g1_page_and_keep_its_source_text(tmp_path):
    site = _site()
    reports = tmp_path / "reports"
    site.build(reports, _legacy_g1_incoming(tmp_path), repository=REPOSITORY)
    run = reports / RUN
    for name in ("report.html", "report.md", "report.txt"):
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == LEGACY_G1_DIGESTS[name]
        assert _has_source((run / name).read_text(encoding="utf-8"), LEGACY_HEALTH_SOURCE)
    page = (run / "index.html").read_text(encoding="utf-8")
    assert _has_source(page, LEGACY_HEALTH_SOURCE)
    assert not _has_source(page, NEW_HEALTH_SOURCE)
    pin = _install_health_viewer(run)
    output = _compose(run, page, pin)
    assert output.count("<iframe ") == 1
    assert _has_source(output, LEGACY_HEALTH_SOURCE)
    assert not _has_source(output, NEW_HEALTH_SOURCE)
    assert _validate(run, output, pin) is None
    assert _validate(run, output, pin) is None
    after = shell_after_removing_viewer(
        output, json.loads((run / "report.json").read_bytes()), _frame(output)
    )
    assert "<iframe " not in after
    assert _has_source(after, LEGACY_HEALTH_SOURCE)
    assert not _has_source(after, NEW_HEALTH_SOURCE)
    # The published reports themselves were not rewritten.
    for name in ("report.html", "report.md", "report.txt"):
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == LEGACY_G1_DIGESTS[name]


def test_a_restored_pre_149_g1_viewer_run_is_kept_byte_for_byte(tmp_path):
    """A run published with the old Source line, then composed, survives the next site build."""
    site = _site()
    reports = tmp_path / "reports"
    site.build(reports, FIXTURE, repository=REPOSITORY)
    run = reports / RUN
    pin = _install_health_viewer(run)
    page = _compose(run, (run / "index.html").read_text(encoding="utf-8"), pin)
    (run / "index.html").write_text(page, encoding="utf-8")
    # Rewrite the already-published files to the pre-#149 Source bytes, as a Pages
    # history that predates this reporter would still hold them.
    _rewrite_source_tree(run)
    site.write_published_checksums(run)
    assert _has_source((run / "index.html").read_text(encoding="utf-8"), LEGACY_HEALTH_SOURCE)
    assert not _has_source((run / "index.html").read_text(encoding="utf-8"), NEW_HEALTH_SOURCE)
    assert _validate(run, (run / "index.html").read_text(encoding="utf-8"), pin) is None
    before = {key: value for key, value in _digests(reports).items() if key.startswith(RUN + "/")}
    added = _next(tmp_path, reports, validated_viewer_runs=[RUN])
    assert [path.name for path in added] == ["46122371784"]
    after = {key: value for key, value in _digests(reports).items() if key.startswith(RUN + "/")}
    assert after == before
    assert site.check_reports_tree(reports, repository=REPOSITORY) == []
    for name in ("report.html", "report.md", "report.txt"):
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == LEGACY_G1_DIGESTS[name]


def _rewrite_source_tree(run: Path) -> None:
    for name in ("report.html", "report.md", "report.txt", "index.html"):
        path = run / name
        path.write_text(
            _rewrite_source(path.read_text(encoding="utf-8"), NEW_HEALTH_SOURCE, LEGACY_HEALTH_SOURCE),
            encoding="utf-8",
        )
    for name in ("report.html", "report.md", "report.txt"):
        assert hashlib.sha256((run / name).read_bytes()).hexdigest() == LEGACY_G1_DIGESTS[name]


@pytest.mark.parametrize(
    ("ref", "new_line", "legacy_line"),
    [
        (
            "v0.1.0",
            "Source living-proof/battery-thermal@v0.1.0",
            "Source living-proof/battery-thermal@v0.1.0 (aaaaaaaaaaaa)",
        ),
        (
            BATTERY_COMMIT,
            "Source living-proof/battery-thermal (no release tag; commit recorded in provenance)",
            f"Source living-proof/battery-thermal@{BATTERY_COMMIT} ({BATTERY_COMMIT[:12]})",
        ),
    ],
    ids=["release-tag", "commit-only"],
)
def test_compose_and_validate_accept_each_pre_149_source_form(
    tmp_path, ref, new_line, legacy_line
):
    root, report, pin = _provenance_viewer(tmp_path, ref)
    page = render(report, "html")
    assert _has_source(page, new_line)
    assert not _has_source(page, legacy_line)
    fresh = compose_viewer_page(
        page, report, trusted_viewers=[pin], asset_root=root, validate_shell=lambda value: value
    )
    assert _has_source(fresh, new_line)
    assert not _has_source(fresh, legacy_line)
    legacy_page = _rewrite_source(page, new_line, legacy_line)
    output = compose_viewer_page(
        legacy_page,
        report,
        trusted_viewers=[pin],
        asset_root=root,
        validate_shell=lambda value: value,
    )
    assert output.count("<iframe ") == 1
    assert _has_source(output, legacy_line)
    assert not _has_source(output, new_line)
    assert (
        validate_viewer_page(
            output,
            report,
            trusted_viewers=[pin],
            asset_root=root,
            validate_shell=lambda value: value,
        )
        is None
    )
    restored = shell_after_removing_viewer(output, report, _frame(output))
    assert restored == legacy_page


def test_a_panel_that_is_not_the_legacy_source_form_is_still_refused(tmp_path):
    root, report, pin = _provenance_viewer(tmp_path, "v0.1.0")
    page = _rewrite_source(
        render(report, "html"),
        "Source living-proof/battery-thermal@v0.1.0",
        "Source living-proof/battery-thermal@v0.1.0 (not-a-commit)",
    )
    with pytest.raises(ValueError, match="native evaluator panel"):
        compose_viewer_page(
            page, report, trusted_viewers=[pin], asset_root=root, validate_shell=lambda value: value
        )
