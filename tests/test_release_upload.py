# SPDX-License-Identifier: Apache-2.0
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github/workflows"


def test_every_release_upload_replaces_assets_so_a_rerun_still_publishes():
    saved_uploads = [
        line.strip().removeprefix("run:").strip()
        for line in (WORKFLOWS / "verify-saved-release.yml").read_text().splitlines()
        if "gh release upload" in line
    ]
    assert saved_uploads and all("--clobber" in line for line in saved_uploads)

    verify_jobs = yaml.safe_load((WORKFLOWS / "verify.yml").read_text())["jobs"]
    publish_steps = [
        step
        for job in verify_jobs.values()
        for step in job.get("steps") or []
        if str(step.get("uses", "")).startswith(
            "Living-Proof-Labs/collaboration-guidelines/.github/actions/publish-draft-release@"
        )
    ]
    assert len(publish_steps) == 1
    assert publish_steps[0]["with"]["assets"] == "public/*"


def test_only_reporting_and_explicit_optional_checks_may_continue_on_error():
    """Keep strict publication and required test results even when adjunct checks warn."""
    reporters = []
    retried = []
    optional_debian = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text())
        for job_name, job in workflow["jobs"].items():
            for step in job.get("steps") or []:
                uses = step.get("uses") or ""
                if uses.startswith("dorny/test-reporter@"):
                    reporters.append((path.name, step.get("name")))
                    assert step.get("continue-on-error") is True
                    assert "!cancelled()" in str(step.get("if"))
                elif path.name == "documentation-deploy.yml" and step.get("id") in {
                    "pages-id-first",
                    "pages-name-first",
                }:
                    assert uses.startswith("actions/download-artifact@")
                    assert step.get("continue-on-error") is True
                    retried.append(step["id"])
                elif path.name == "verify.yml":
                    optional = {
                        ("verify", "apt-smoke"),
                        ("verify", "debian"),
                        ("publish", "debian"),
                        ("verify-registry", "debian-input"),
                        ("verify-registry", "debian-render"),
                        ("verify-registry", "debian-proof"),
                        ("publish-release", "debian-proof-amd64-${{ github.run_attempt }}"),
                        ("publish-release", "debian-proof-arm64-${{ github.run_attempt }}"),
                    }
                    key = (job_name, step.get("id") or step.get("with", {}).get("name"))
                    assert bool(step.get("continue-on-error")) == (key in optional)
                    if key in optional:
                        optional_debian.add(key)
                else:
                    assert not step.get("continue-on-error"), (path.name, step)
    assert reporters == [
        ("development.yml", "Individual container tests in run summary"),
        ("documentation-build.yml", "Individual installed scenarios and manual checks"),
        ("verify.yml", "Individual tests in run summary"),
    ]
    assert retried == ["pages-id-first", "pages-name-first"]
    assert len(optional_debian) == 8
    deploy = yaml.safe_load((WORKFLOWS / "documentation-deploy.yml").read_text())["jobs"]["deploy"]
    steps = deploy["steps"]
    assert any(step.get("id") == "pages-id-retry" for step in steps)
    assert any(step.get("id") == "pages-name-retry" for step in steps)
    assert "matching ID and name readback" in steps[-3]["name"]
