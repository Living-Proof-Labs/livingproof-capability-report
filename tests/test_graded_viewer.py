"""Synthetic native grading plus the existing generic trusted-viewer fixture."""

import copy
from dataclasses import replace

import pytest

from livingproof_capability_report import render
from livingproof_capability_report.core import digest
from livingproof_capability_report.trusted_viewer import viewer_panels
from livingproof_capability_report.viewer_page import compose_viewer_page, validate_viewer_page
from test_trusted_viewer import case  # noqa: F401


@pytest.fixture
def graded(case):  # noqa: F811
    root, report, pin = case
    report = copy.deepcopy(report)
    assessment = report["source_bundle"]["assessment"]
    doc = assessment.pop("advisory_results")[pin.evaluator_id]
    assessment.pop("advisory_provenance", None)
    citation = doc.pop("advisory")
    observation = citation["trials"][0]["observation_sha256"]
    doc["evaluator"]["kind"] = "scenario"
    doc["descriptor"]["tier"] = "verdict"
    doc["inputs"] = [
        {"role": "observation", "uri": "trial.json", "sha256": observation},
        {"role": "recording", **citation["details_file"]},
    ]
    for result in report["source_bundle"]["results"]:
        result.pop("evaluator_results", None)
    result = next(
        r
        for r in report["source_bundle"]["results"]
        if observation in {e["sha256"] for e in r["evidence"]}
    )
    result["provenance"]["repeat_records"] = [{"index": 1, "sha256": observation}]
    doc["scenario"] = {
        "trial_id": result["id"],
        "steps": [
            {"id": "fixture-check", "verdict": "PASS", "summary": "Synthetic wiring check only."}
        ],
    }
    result["evaluator_results"] = [doc]
    report["source_bundle_sha256"] = digest(report["source_bundle"])
    return root, report, replace(pin, evaluator_kind="scenario"), doc, result


def test_exact_native_page_one_card_and_read_only_restore(graded):
    root, report, pin, _, _ = graded
    before = copy.deepcopy(report)
    plain = render(report, "html")

    def shell(page):
        if page != plain:
            raise ValueError("shell changed")
        return page

    page = compose_viewer_page(
        plain, report, trusted_viewers=[pin], asset_root=root, validate_shell=shell
    )
    assert page.count("<iframe ") == 1
    assert page.count("role='tab'") == 1
    assert "Recorded data</a>" in page
    assert 'sandbox="allow-scripts allow-same-origin"' in page
    assert "ResizeObserver" in page
    for _ in range(2):
        validate_viewer_page(
            page, report, trusted_viewers=[pin], asset_root=root, validate_shell=shell
        )
    assert report == before
    assert render(report, "html", trusted_viewers=[], asset_root=root) == plain


@pytest.mark.parametrize(
    "fault",
    [
        "digest",
        "trial",
        "repeat",
        "bool-index",
        "recordings",
        "observation",
        "approval-kind",
        "asset",
        "symlink",
    ],
)
def test_bound_native_refusals(graded, fault):
    root, report, pin, doc, result = graded
    if fault == "digest":
        doc["inputs"][1]["sha256"] = "0" * 64
    if fault == "trial":
        doc["scenario"]["trial_id"] = "other"
    if fault == "repeat":
        result["provenance"]["repeat_records"] *= 2
    if fault == "bool-index":
        result["provenance"]["repeat_records"][0]["index"] = True
    if fault == "recordings":
        doc["inputs"].append(copy.deepcopy(doc["inputs"][1]))
    if fault == "observation":
        doc["inputs"][0]["sha256"] = "0" * 64
    if fault == "approval-kind":
        pin = replace(pin, evaluator_kind="advisory")
    if fault == "asset":
        (root / pin.viewer_href).write_bytes(b"changed")
    if fault == "symlink":
        target = root / "recording.json"
        raw = target.read_bytes()
        target.unlink()
        (root / "other.json").write_bytes(raw)
        target.symlink_to(root / "other.json")
    with pytest.raises(ValueError):
        viewer_panels([pin], report, root)


def test_native_refuses_custom_shell_or_changed_decorated_page(graded):
    root, report, pin, _, _ = graded
    plain = render(report, "html")
    with pytest.raises(ValueError, match="exact native"):
        compose_viewer_page(
            plain + "<p>extra</p>",
            report,
            trusted_viewers=[pin],
            asset_root=root,
            validate_shell=lambda p: p,
        )
    page = compose_viewer_page(
        plain, report, trusted_viewers=[pin], asset_root=root, validate_shell=lambda p: p
    )
    with pytest.raises(ValueError, match="exact native"):
        validate_viewer_page(
            page + "<iframe></iframe>",
            report,
            trusted_viewers=[pin],
            asset_root=root,
            validate_shell=lambda p: p,
        )


def test_advisory_and_graded_pages_restore_together_without_writes(case, graded):  # noqa: F811
    pages = []
    for root, report, pin in (case, graded[:3]):
        plain = render(report, "html")

        def shell(page, expected=plain):
            if page != expected:
                raise ValueError("changed original shell")
            return page

        page = compose_viewer_page(
            plain, report, trusted_viewers=[pin], asset_root=root, validate_shell=shell
        )
        pages.append((root, report, pin, shell, page))
    before = {p: p.read_bytes() for p in case[0].rglob("*") if p.is_file()}
    for _ in range(2):
        for root, report, pin, shell, page in pages:
            validate_viewer_page(
                page, report, trusted_viewers=[pin], asset_root=root, validate_shell=shell
            )
    assert before == {p: p.read_bytes() for p in case[0].rglob("*") if p.is_file()}
