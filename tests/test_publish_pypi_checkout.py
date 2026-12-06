"""PyPI publish checks out the release tag's files, never main's (#321).

The prepare job used to check out the workflow's default ref (protected main),
so the Common registry check read main's uv.lock instead of the tag's. These
assertions fail if that checkout is reverted.
"""

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/publish-pypi.yml"


def _prepare_checkout():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["prepare"]["steps"]
    checkouts = [
        step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@")
    ]
    assert len(checkouts) == 1
    return checkouts[0]


def test_prepare_checks_out_the_release_source_commit():
    checkout = _prepare_checkout()
    assert checkout["with"]["ref"] == "${{ inputs.source_sha }}"
    assert checkout["with"]["persist-credentials"] is False


def test_prepare_does_not_check_out_main_or_the_workflow_ref():
    checkout = _prepare_checkout()
    ref = checkout["with"]["ref"]
    assert "github.ref" not in ref
    assert "heads/main" not in ref
    assert ref not in {"main", "${{ github.sha }}", "${{ github.ref }}"}
    text = WORKFLOW.read_text(encoding="utf-8")
    # Default checkout (no ref) follows the dispatch event on protected main.
    prepare = text.split("jobs:")[1].split("publish:")[0]
    assert "actions/checkout@" in prepare
    assert "ref:" in prepare
