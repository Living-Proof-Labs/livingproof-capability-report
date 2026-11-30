# SPDX-License-Identifier: Apache-2.0
"""Issue #261: the registry re-render smoke must fail a pull request or merge group, not only main.

PR 259 passed its pull_request and merge_group runs, then failed push run 46415137582 at
"Test the same candidate all.deb on native distribution runtimes". That smoke re-renders
capability-verifier's released report.json with the candidate .deb. Both the pre-merge job
and verify-registry must run one shared script on the same distributions, and the merge
queue's required gate must wait for the pre-merge job.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/verify.yml"
SCRIPT = ROOT / "tools/registry_render_smoke.sh"
DISTROS = ["ubuntu:24.04", "debian:12-slim", "debian:13-slim"]


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def _smoke_calls(job):
    calls = []
    for step in job.get("steps", []):
        for line in step.get("run", "").splitlines():
            if "tools/registry_render_smoke.sh" in line:
                calls.append(line.split("tools/registry_render_smoke.sh", 1)[1].split())
    return calls


def _pre_merge_smoke_jobs(jobs):
    return {
        name: job
        for name, job in jobs.items()
        if _smoke_calls(job)
        and "draft-created" not in str(job.get("if", ""))
        and "push" not in str(job.get("if", ""))
    }


def test_workflow_runs_for_pull_requests_and_the_merge_queue():
    triggers = _workflow()[True]  # PyYAML reads the bare `on` key as True.
    assert "pull_request" in triggers
    assert "merge_group" in triggers


def test_a_pre_merge_job_runs_the_registry_render_smoke():
    jobs = _workflow()["jobs"]
    pre_merge = _pre_merge_smoke_jobs(jobs)
    assert pre_merge, "no job outside the post-release path runs tools/registry_render_smoke.sh"
    for name, job in pre_merge.items():
        needs = job.get("needs", [])
        assert "verify" in ([needs] if isinstance(needs, str) else needs), name
        downloads = [s for s in job["steps"] if "download-artifact" in str(s.get("uses", ""))]
        assert any(
            "packages-amd64-${{ github.event.pull_request.head.sha || github.sha }}"
            == s["with"]["name"]
            for s in downloads
        ), f"{name} must test the .deb that verify built for this exact commit"


def test_the_merge_queue_gate_waits_for_the_render_smoke():
    jobs = _workflow()["jobs"]
    gate_needs = jobs["verification-gate"]["needs"]
    pre_merge = _pre_merge_smoke_jobs(jobs)
    assert pre_merge and set(pre_merge) <= set(gate_needs)
    skips = jobs["verification-gate"]["env"]["ALLOWED_SKIPS"]
    for name in pre_merge:
        assert name not in skips, f"{name} may not be skipped by the gate"


def test_release_and_pre_merge_run_the_same_smoke_on_the_same_distributions():
    jobs = _workflow()["jobs"]
    release_calls = _smoke_calls(jobs["verify-registry"])
    assert release_calls, "verify-registry must use the shared script"
    for name, job in _pre_merge_smoke_jobs(jobs).items():
        assert _smoke_calls(job) == release_calls, name
    for call in release_calls:
        assert call[1:] == DISTROS


def test_the_shared_script_keeps_the_release_smoke_assertions():
    text = SCRIPT.read_text()
    assert (
        "https://github.com/Living-Proof-Labs/capability-verifier/releases/download/v1.1.1/report.json"
        in text
    )
    assert 'grep -q "Separate contexts"' in text
    assert r"[\"decisions\"]) == 8" in text
    assert text.startswith("#!/usr/bin/env bash\nset -euo pipefail\n")


def test_the_render_smoke_survives_an_ubuntu_archive_outage():
    """PR 263's first run (46423951909) failed on the ubuntu:24.04 leg because
    archive.ubuntu.com timed out, not because of the render. Install the same way as
    tools/smoke.py does, through tools/apt-install.sh (issue #187's mirror fallback),
    so the check fails only on a real render regression."""
    text = SCRIPT.read_text()
    assert ':/apt-install.sh:ro"' in text
    assert "sh /apt-install.sh /packages/*_all.deb" in text
    assert "apt-get update" not in text
    assert "apt-get install" not in text
