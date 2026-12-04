# SPDX-License-Identifier: Apache-2.0
"""#268: every workflow job that runs tools/apt-install.sh has a bounded timeout-minutes.

Without one, a hung apt step holds the runner for GitHub's 6-hour default, as
livingproof-common PR 63 run 46431292274 did for 77 minutes until it was cancelled.
"""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"
# Commands that run tools/apt-install.sh: task package builds tools/Dockerfile.packages,
# task smoke runs tools/smoke.py, and the others call it directly.
APT_RUNNERS = (
    "apt-install.sh",
    "task package",
    "task smoke",
    "tools/package.py",
    "tools/smoke.py",
    "registry_render_smoke.sh",
    "test_apt_resilience_docker.py",
)


def _apt_jobs():
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in (yaml.safe_load(path.read_text()).get("jobs") or {}).items():
            runs = " ".join(str(step.get("run", "")) for step in job.get("steps", []))
            if any(command in runs for command in APT_RUNNERS):
                found.append((path.name, name, job))
    return found


def test_the_known_apt_jobs_are_found():
    names = {(workflow, job) for workflow, job, _ in _apt_jobs()}
    assert {
        ("verify.yml", "verify"),
        ("verify.yml", "publish"),
        ("verify.yml", "registry-render-smoke"),
        ("verify.yml", "verify-registry"),
        ("verify-saved-release.yml", "verify-saved"),
    } <= names


@pytest.mark.parametrize(
    "workflow,job_name,job",
    [pytest.param(w, n, j, id=f"{w}:{n}") for w, n, j in _apt_jobs()],
)
def test_every_apt_job_has_a_bounded_timeout(workflow, job_name, job):
    timeout = job.get("timeout-minutes")
    assert isinstance(timeout, int), f"{workflow} {job_name} needs timeout-minutes"
    assert 5 <= timeout <= 45, (workflow, job_name, timeout)


def test_saved_release_debian_checks_survive_an_ubuntu_archive_outage():
    """#189: the historical v1.2.0 recovery still ran a plain apt-get update in
    ubuntu:24.04. verify-registry already uses registry_render_smoke.sh; this job
    has no default checkout, so it must check out apt-install.sh and mount it."""
    path = WORKFLOWS / "verify-saved-release.yml"
    text = path.read_text()
    assert "source/tools/apt-install.sh:/apt-install.sh:ro" in text
    assert "sh /apt-install.sh /packages/*_all.deb" in text
    assert "apt-get update" not in text
    assert "apt-get install" not in text
    job = yaml.safe_load(text)["jobs"]["verify-saved"]
    assert any(
        str(step.get("uses", "")).startswith("actions/checkout@")
        and step.get("with", {}).get("path") == "source"
        and step.get("with", {}).get("persist-credentials") is False
        for step in job["steps"]
    ), "verify-saved needs a sparse source checkout of apt-install.sh"
    # First step stays the historical artifact download so recovery-path tests hold.
    assert job["steps"][0]["uses"].startswith("actions/download-artifact@")
