"""The viewer helpers verification-reports-action imports are declared public (#148).

A reporter refactor that renames or drops one of these names has to change the pinned
lists below, so the break shows up in review rather than in the Action's build.
"""

import importlib

import pytest

PUBLIC = {
    "livingproof_capability_report": [
        "EvaluatorPresentation",
        "TrustedViewer",
        "aggregate",
        "load_bundle",
        "render",
        "report_from_bundle",
        "validate_bundle",
    ],
    "livingproof_capability_report.site": [
        "MARKER",
        "SiteError",
        "build",
        "check_reports_tree",
        "checked_report_html",
        "parse_exclude_runs",
        "render",
        "write_published_checksums",
    ],
    "livingproof_capability_report.trusted_viewer": [
        "TrustedViewer",
        "expected_viewer_frames",
        "viewer_panels",
    ],
    "livingproof_capability_report.viewer_page": [
        "compose_viewer_page",
        "shell_after_removing_viewer",
        "validate_viewer_page",
    ],
}

# Every name verification-reports-action imports from the reporter (src/*.py there).
ACTION_IMPORTS = [
    ("livingproof_capability_report", "TrustedViewer"),
    ("livingproof_capability_report.site", "check_reports_tree"),
    ("livingproof_capability_report.site", "checked_report_html"),
    ("livingproof_capability_report.site", "write_published_checksums"),
    ("livingproof_capability_report.trusted_viewer", "viewer_panels"),
    ("livingproof_capability_report.viewer_page", "compose_viewer_page"),
    ("livingproof_capability_report.viewer_page", "validate_viewer_page"),
]


@pytest.mark.parametrize("module", sorted(PUBLIC))
def test_the_module_declares_exactly_its_public_names(module):
    loaded = importlib.import_module(module)
    assert hasattr(loaded, "__all__"), f"{module} has no __all__"
    assert sorted(loaded.__all__) == PUBLIC[module]
    assert len(set(loaded.__all__)) == len(loaded.__all__)


@pytest.mark.parametrize("module", sorted(PUBLIC))
def test_every_declared_name_exists(module):
    loaded = importlib.import_module(module)
    for name in getattr(loaded, "__all__", []):
        assert hasattr(loaded, name), f"{module}.__all__ lists missing {name}"


@pytest.mark.parametrize("module", sorted(PUBLIC))
def test_star_import_brings_in_only_the_declared_names(module):
    namespace = {}
    exec(f"from {module} import *", namespace)  # noqa: S102
    namespace.pop("__builtins__")
    assert sorted(namespace) == PUBLIC[module]


@pytest.mark.parametrize(("module", "name"), ACTION_IMPORTS)
def test_what_the_action_imports_is_public(module, name):
    loaded = importlib.import_module(module)
    assert name in getattr(loaded, "__all__", [])
    assert callable(getattr(loaded, name))
