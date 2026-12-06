# SPDX-License-Identifier: Apache-2.0
"""Keep registry rendering required while Debian proof can fail independently."""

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
        ), f"{name} must test the wheel that verify built for this exact commit"


def test_the_merge_queue_gate_waits_for_the_render_smoke():
    jobs = _workflow()["jobs"]
    gate_needs = jobs["verification-gate"]["needs"]
    pre_merge = _pre_merge_smoke_jobs(jobs)
    assert pre_merge and set(pre_merge) <= set(gate_needs)
    skips = jobs["verification-gate"]["env"]["ALLOWED_SKIPS"]
    for name in pre_merge:
        assert name not in skips, f"{name} may not be skipped by the gate"


def test_release_and_pre_merge_require_the_same_no_apt_wheel_render():
    jobs = _workflow()["jobs"]
    release = jobs["verify-registry"]
    assert _smoke_calls(release)[0] == ["--wheel", "native"]
    assert _smoke_calls(jobs["optional-debian-proof"])[-1] == ["dist", *DISTROS]
    for name, job in _pre_merge_smoke_jobs(jobs).items():
        assert _smoke_calls(job) == [["--wheel", "downloaded"]], name
        assert "continue-on-error" not in str(job)
    assert not next(s for s in release["steps"] if "--wheel" in s.get("run", "")).get(
        "continue-on-error"
    )
    assert jobs["optional-debian-proof"]["continue-on-error"] is True
    optional = next(
        s for s in jobs["optional-debian-proof"]["steps"] if "grep -Fqx" in s.get("run", "")
    )
    assert "grep -Fqx" in optional["run"]
    assert "debian-proof/SHA256SUMS" in optional["run"]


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


def test_the_wheel_render_steps_pass_a_github_token():
    """The remaining report fetch is authenticated (#336)."""
    jobs = _workflow()["jobs"]
    found = 0
    for name, job in jobs.items():
        for step in job.get("steps", []):
            if "--wheel" not in step.get("run", ""):
                continue
            found += 1
            token = (step.get("env") or {}).get("GITHUB_TOKEN", "")
            assert "github.token" in token, name
    assert found >= 2
