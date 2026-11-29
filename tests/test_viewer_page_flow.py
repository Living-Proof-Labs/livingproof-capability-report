"""Two exact native frame formats; neither grants executable approval."""

import pytest

from livingproof_capability_report.trusted_viewer import FRAME_END, PAGE_FLOW_END
from test_site_validated_viewer_runs import (
    RUN,
    _digests,
    _history,
    _incoming,
    _site,
)


def test_mixed_history_survives_two_builds_without_rewriting(tmp_path):
    site = _site()
    reports = _history(tmp_path)
    old = reports / RUN
    page = (old / "index.html").read_text()
    assert PAGE_FLOW_END in page
    (old / "index.html").write_text(page.replace(PAGE_FLOW_END, FRAME_END))
    site.write_published_checksums(old)
    old_bytes = _digests(old)
    incoming = _incoming(tmp_path, "46122371784", "2026-11-28T08:48:59Z")
    site.build(
        reports,
        incoming,
        repository="Living-Proof-Labs/verification-reports-action",
        validated_viewer_runs=[RUN],
    )
    # Compose the second new report through the same public entry point.
    import hashlib
    import json
    import shutil
    from livingproof_capability_report.trusted_viewer import TrustedViewer
    from livingproof_capability_report.viewer_page import compose_viewer_page

    new_run = RUN.replace("46122371783", "46122371784")
    new = reports / new_run
    shutil.copytree(old / "trusted-viewer", new / "trusted-viewer")
    pin = TrustedViewer(
        "livingproof-health",
        "1.2.0",
        "Living Proof Labs",
        "trusted-viewer/viewer.html",
        hashlib.sha256((new / "trusted-viewer/viewer.html").read_bytes()).hexdigest(),
        "livingproof-evaluator-health/1",
    )
    report = json.loads((new / "report.json").read_bytes())
    new_page = compose_viewer_page(
        (new / "index.html").read_text(),
        report,
        trusted_viewers=[pin],
        asset_root=new,
        validate_shell=lambda p: site.checked_report_html(p, "test shell"),
    )
    assert PAGE_FLOW_END in new_page
    (new / "index.html").write_text(new_page)
    site.write_published_checksums(new)
    new_bytes = _digests(new)
    for index in range(2):
        incoming2 = _incoming(
            tmp_path, str(46122371785 + index), f"2026-11-28T{9 + index:02}:48:59Z"
        )
        site.build(
            reports,
            incoming2,
            repository="Living-Proof-Labs/verification-reports-action",
            validated_viewer_runs=[RUN, new_run],
        )
        assert _digests(old) == old_bytes
        assert _digests(new) == new_bytes


@pytest.mark.parametrize("fault", ["script", "sandbox", "duplicate", "misplaced"])
def test_page_flow_restore_refuses_changes_without_mutation(tmp_path, fault):
    reports = _history(tmp_path)
    path = reports / RUN / "index.html"
    text = path.read_text()
    if fault == "script":
        text = text.replace("height<100000", "height<200000")
    elif fault == "sandbox":
        text = text.replace('sandbox="allow-scripts allow-same-origin"', 'sandbox="allow-scripts"')
    elif fault == "duplicate":
        text += text
    else:
        from livingproof_capability_report.trusted_viewer import PAGE_FLOW_SCRIPT

        text = text.replace(PAGE_FLOW_SCRIPT, "") + PAGE_FLOW_SCRIPT
    path.write_text(text)
    _site().write_published_checksums(reports / RUN)
    before = _digests(reports / RUN)
    with pytest.raises(_site().SiteError):
        _site().build(
            reports,
            _incoming(tmp_path, "46122371784", "2026-11-28T08:48:59Z"),
            repository="Living-Proof-Labs/verification-reports-action",
            validated_viewer_runs=[RUN],
        )
    assert _digests(reports / RUN) == before


def test_legacy_and_page_flow_native_validation_share_exact_binding(tmp_path):
    import hashlib
    import json
    from livingproof_capability_report.trusted_viewer import TrustedViewer
    from livingproof_capability_report.viewer_page import validate_viewer_page

    reports = _history(tmp_path)
    folder = reports / RUN
    report = json.loads((folder / "report.json").read_bytes())
    pin = TrustedViewer(
        "livingproof-health",
        "1.2.0",
        "Living Proof Labs",
        "trusted-viewer/viewer.html",
        hashlib.sha256((folder / "trusted-viewer/viewer.html").read_bytes()).hexdigest(),
        "livingproof-evaluator-health/1",
    )
    current = (folder / "index.html").read_text()
    for page in (current, current.replace(PAGE_FLOW_END, FRAME_END)):
        original = _digests(folder)
        validate_viewer_page(
            page,
            report,
            trusted_viewers=[pin],
            asset_root=folder,
            validate_shell=lambda p: _site().checked_report_html(p, "shell"),
        )
        assert _digests(folder) == original
        for bad in (
            page.replace("trial=1", "trial=2"),
            page.replace("allow-scripts allow-same-origin", "allow-scripts"),
        ):
            with pytest.raises(ValueError):
                validate_viewer_page(
                    bad,
                    report,
                    trusted_viewers=[pin],
                    asset_root=folder,
                    validate_shell=lambda p: _site().checked_report_html(p, "shell"),
                )
            assert _digests(folder) == original
