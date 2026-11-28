"""Only the exact pre-#149 Source form is accepted on already-published viewer pages.

``tests/test_legacy_source_restore.py`` proves the legacy form restores. These cases pin how
tight that acceptance is on the real G1 run: near-miss Source lines, a legacy line beside a
tampered value, and two panels for one evaluator are all still refused by compose, validate
and shell_after_removing_viewer.
"""

from __future__ import annotations

import json
import re

import pytest

from livingproof_capability_report import evaluators
from livingproof_capability_report.viewer_page import (
    compose_viewer_page,
    shell_after_removing_viewer,
)
from test_legacy_source_restore import (
    LEGACY_HEALTH_SOURCE,
    NEW_HEALTH_SOURCE,
    REPOSITORY,
    RUN,
    _compose,
    _frame,
    _has_source,
    _install_health_viewer,
    _legacy_g1_incoming,
    _site,
    _validate,
)

HEALTH = "Living-Proof-Labs/livingproof-evaluator-health"
COMMIT = "c30941ba7b700f050b26df244837c5658a27597d"


@pytest.fixture(scope="module")
def legacy(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("legacy-near-miss")
    reports = tmp / "reports"
    _site().build(reports, _legacy_g1_incoming(tmp), repository=REPOSITORY)
    run = reports / RUN
    page = (run / "index.html").read_text(encoding="utf-8")
    pin = _install_health_viewer(run)
    report = json.loads((run / "report.json").read_bytes())
    composed = _compose(run, page, pin)
    assert LEGACY_HEALTH_SOURCE in page and LEGACY_HEALTH_SOURCE in composed
    view = next(
        v for v in evaluators.advisory_views(report) if v["identity"] == "livingproof-health"
    )
    return dict(run=run, page=page, pin=pin, report=report, composed=composed, view=view)


def _refused(case, page, composed):
    """Each of the three public entry points refuses; returns nothing."""
    with pytest.raises(ValueError):
        _compose(case["run"], page, case["pin"])
    with pytest.raises(ValueError):
        _validate(case["run"], composed, case["pin"])
    with pytest.raises(ValueError):
        shell_after_removing_viewer(composed, case["report"], _frame(composed))


def _swap(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new, 1)


NEAR_MISSES = {
    "short-sha-11": f"Source {HEALTH}@v1.2.0 ({COMMIT[:11]})",
    "long-sha-13": f"Source {HEALTH}@v1.2.0 ({COMMIT[:13]})",
    "full-sha-40": f"Source {HEALTH}@v1.2.0 ({COMMIT})",
    "upper-case-sha": f"Source {HEALTH}@v1.2.0 ({COMMIT[:12].upper()})",
    "other-sha": f"Source {HEALTH}@v1.2.0 ({COMMIT[:11]}1)",
    "no-parentheses": f"Source {HEALTH}@v1.2.0 {COMMIT[:12]}",
    "extra-text-after": f"{LEGACY_HEALTH_SOURCE} extra",
    "trailing-full-stop": f"{LEGACY_HEALTH_SOURCE}.",
    "extra-text-before": f"Note {LEGACY_HEALTH_SOURCE}",
    "swapped-order": f"({COMMIT[:12]}) Source {HEALTH}@v1.2.0",
    "sha-before-ref": f"Source {HEALTH} ({COMMIT[:12]})@v1.2.0",
    "other-ref": f"Source {HEALTH}@v1.2.1 ({COMMIT[:12]})",
    "other-repo": f"Source other/repo@v1.2.0 ({COMMIT[:12]})",
    "double-space": f"Source {HEALTH}@v1.2.0  ({COMMIT[:12]})",
    "no-space-before-sha": f"Source {HEALTH}@v1.2.0({COMMIT[:12]})",
    "lower-case-source": f"source {HEALTH}@v1.2.0 ({COMMIT[:12]})",
    "empty": "",
}


@pytest.mark.parametrize("name", sorted(NEAR_MISSES))
def test_a_near_miss_source_line_is_refused_everywhere(legacy, name):
    line = NEAR_MISSES[name]
    page = _swap(legacy["page"], LEGACY_HEALTH_SOURCE, line)
    composed = _swap(legacy["composed"], LEGACY_HEALTH_SOURCE, line)
    _refused(legacy, page, composed)


def test_the_exact_legacy_line_is_the_one_form_that_passes(legacy):
    assert _compose(legacy["run"], legacy["page"], legacy["pin"]) == legacy["composed"]
    assert _validate(legacy["run"], legacy["composed"], legacy["pin"]) is None
    assert (
        shell_after_removing_viewer(
            legacy["composed"], legacy["report"], _frame(legacy["composed"])
        )
        == legacy["page"]
    )
    assert legacy["page"].count(LEGACY_HEALTH_SOURCE) == 1


def test_a_legacy_line_for_a_commit_the_report_does_not_record_is_refused(legacy):
    """The legacy text is rebuilt from the report's own provenance, not trusted as written."""
    report = json.loads(json.dumps(legacy["report"]))
    record = report["source_bundle"]["assessment"]["advisory_provenance"]["livingproof-health"]
    record["commit"] = "0" * 12 + record["commit"][12:]
    with pytest.raises(ValueError):
        compose_viewer_page(
            legacy["page"],
            report,
            trusted_viewers=[legacy["pin"]],
            asset_root=legacy["run"],
            validate_shell=lambda value: value,
        )


def _panels(case):
    report, view = case["report"], case["view"]
    record = report["source_bundle"]["assessment"]["advisory_provenance"]["livingproof-health"]
    legacy_view = dict(view, source=evaluators._legacy_provenance_line(record))
    frame = _frame(case["composed"])
    # A pre-#149 page also predates the #162 details row, so its panel has loose lines.
    return dict(
        legacy=evaluators._loose_panel(legacy_view, show_time=False),
        new=evaluators._panel(view, show_time=False),
        legacy_decorated=evaluators._loose_panel(
            dict(legacy_view, trusted_viewer_html=frame), show_time=False
        ),
        new_decorated=evaluators._panel(dict(view, trusted_viewer_html=frame), show_time=False),
    )


def test_a_legacy_line_beside_a_tampered_panel_text_is_refused(legacy):
    panels = _panels(legacy)
    bad = panels["legacy"].replace("0.74814 m", "0.74815 m", 1)
    bad_decorated = panels["legacy_decorated"].replace("0.74814 m", "0.74815 m", 1)
    assert bad != panels["legacy"] and bad_decorated != panels["legacy_decorated"]
    page = _swap(legacy["page"], panels["legacy"], bad)
    composed = _swap(legacy["composed"], panels["legacy_decorated"], bad_decorated)
    _refused(legacy, page, composed)


def test_a_legacy_line_beside_a_tampered_viewer_frame_is_refused(legacy):
    frame = _frame(legacy["composed"])
    src = re.search(r"src=['\"]([^'\"]+)['\"]", frame).group(1)
    with pytest.raises(ValueError):
        _validate(legacy["run"], _swap(legacy["composed"], src, src + "x"), legacy["pin"])
    with pytest.raises(ValueError):
        shell_after_removing_viewer(
            _swap(legacy["composed"], src, src + "x"), legacy["report"], frame
        )


def test_two_panels_for_one_evaluator_are_refused_in_either_source_form(legacy):
    panels = _panels(legacy)
    assert legacy["page"].count(panels["legacy"]) == 1
    assert not _has_source(legacy["page"], NEW_HEALTH_SOURCE)
    for extra in (panels["legacy"], panels["new"]):
        page = _swap(legacy["page"], panels["legacy"], panels["legacy"] + extra)
        with pytest.raises(ValueError):
            _compose(legacy["run"], page, legacy["pin"])
    for extra in (panels["legacy_decorated"], panels["new_decorated"]):
        composed = _swap(
            legacy["composed"], panels["legacy_decorated"], panels["legacy_decorated"] + extra
        )
        with pytest.raises(ValueError):
            _validate(legacy["run"], composed, legacy["pin"])
        with pytest.raises(ValueError):
            shell_after_removing_viewer(composed, legacy["report"], _frame(legacy["composed"]))


@pytest.mark.parametrize("plain_form", ["legacy", "new"])
@pytest.mark.parametrize("composed_form", ["legacy_decorated", "new_decorated"])
def test_an_already_composed_panel_in_either_source_form_is_refused_by_compose(
    legacy, plain_form, composed_form
):
    """Compose refuses a page that already holds a composed panel, whichever Source form.

    The shell validator is lenient here on purpose: the refusal must come from compose's own
    already-composed guard, not from the site validator's ``<iframe>`` rule.
    """
    panels = _panels(legacy)
    page = _swap(legacy["page"], panels["legacy"], panels[plain_form] + panels[composed_form])
    with pytest.raises(ValueError):
        compose_viewer_page(
            page,
            legacy["report"],
            trusted_viewers=[legacy["pin"]],
            asset_root=legacy["run"],
            validate_shell=lambda value: value,
        )
