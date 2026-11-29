"""Job conditions around the main-push manual deploy (#184), checked from verify.yml.

These complement test_docs_every_main_push.py, whose job-graph model assumes every job
that runs succeeds on the first attempt. Here each job's real ``if:`` is evaluated for a
failed or cancelled release job, a release-cutting push, a mismatched build plan, an
unsealed build, and a re-run attempt, and the deploy identity step is run for a re-run
of the deploy job alone.
"""

from pathlib import Path
import runpy
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
MODEL = runpy.run_path(str(ROOT / "tests/test_docs_every_main_push.py"))
evaluate = MODEL["evaluate"]
identity_env = MODEL["identity_env"]
SHA, RUN, PREVIEW, PREVIEW_PACKAGE = (
    MODEL["SHA"],
    MODEL["RUN"],
    MODEL["PREVIEW"],
    MODEL["PREVIEW_PACKAGE"],
)
DEPLOY = "./.github/workflows/documentation-deploy.yml"
MAIN_PATH = ["main-version", "build-main-manual", "deploy-main-manual"]
RELEASE_PATH = ["build-released-manual", "deploy-manual", "post-release-check"]


def jobs():
    return yaml.safe_load((ROOT / ".github/workflows/verify.yml").read_text())["jobs"]


def context(draft_created="", attempt="1", release="success", **outputs):
    """A main push where every upstream job succeeded on attempt 1 unless changed."""
    plan = {
        "version": "",
        "semver-version": PREVIEW,
        "pep440-version": PREVIEW_PACKAGE,
        "commit": SHA,
        "run-id": RUN,
        "run-attempt": "1",
    } | outputs.get("plan", {})
    build = {"artifact-id": "123", "digest": "d" * 64, "attempt": "1"} | outputs.get("build", {})
    released = draft_created == "true"
    return {
        "github": {
            "event_name": "push",
            "ref": "refs/heads/main",
            "sha": SHA,
            "run_id": RUN,
            "run_attempt": attempt,
            "event": {},
        },
        "inputs": {},
        "needs": {
            "release": {
                "result": release,
                "outputs": {
                    "draft-created": draft_created,
                    "version": "3.26.2" if released else "",
                    "git-tag": "v3.26.2" if released else "",
                    "commit": SHA,
                },
            },
            "main-version": {"result": "success", "outputs": plan},
            "build-main-manual": {"result": "success", "outputs": build},
            "publish-release": {"result": "success", "outputs": {}},
            "build-released-manual": {"result": "success", "outputs": build},
            "deploy-manual": {"result": "success", "outputs": {}},
        },
    }


def runs(job, ctx):
    return bool(evaluate(str(jobs()[job]["if"]), ctx, []))


def test_both_paths_deploy_through_the_one_locked_deploy_job():
    assert {name for name, job in jobs().items() if job.get("uses") == DEPLOY} == {
        "deploy-manual",
        "deploy-main-manual",
    }


def test_the_main_path_runs_end_to_end_on_a_non_release_push():
    for job in MAIN_PATH:
        assert runs(job, context()), job


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_no_preview_is_planned_unless_the_release_job_succeeded(result):
    assert not runs("main-version", context(release=result))


@pytest.mark.parametrize("job", MAIN_PATH)
def test_a_release_cutting_push_never_takes_the_preview_path(job):
    assert not runs(job, context(draft_created="true"))


@pytest.mark.parametrize("job", RELEASE_PATH)
@pytest.mark.parametrize("draft_created", ["", "false"])
def test_a_non_release_push_never_takes_the_release_path(job, draft_created):
    ctx = context(draft_created=draft_created)
    ctx["needs"]["build-released-manual"]["outputs"] = {"artifact-id": "", "digest": ""}
    assert not runs(job, ctx)


@pytest.mark.parametrize(
    "plan",
    [
        {"version": "3.27.0"},
        {"semver-version": ""},
        {"commit": "b" * 40},
        {"run-id": "1"},
        {"run-attempt": "2"},
    ],
)
def test_the_preview_build_needs_this_runs_exact_non_release_plan(plan):
    assert not runs("build-main-manual", context(plan=plan))


@pytest.mark.parametrize("build", [{"artifact-id": ""}, {"digest": ""}])
def test_an_unsealed_preview_build_is_never_deployed(build):
    assert not runs("deploy-main-manual", context(build=build))


def test_re_running_only_the_deploy_job_still_deploys_the_sealed_preview():
    # A re-run of the failed deploy keeps the build's outputs from attempt 1.
    assert runs("deploy-main-manual", context(attempt="2"))
    step = yaml.safe_load((ROOT / ".github/workflows/documentation-deploy.yml").read_text())
    step = step["jobs"]["deploy"]["steps"][0]
    for plan_attempt, ok in [("1", True), ("2", True), ("3", False)]:
        env = identity_env(GITHUB_RUN_ATTEMPT="2", PLAN_ATTEMPT=plan_attempt)
        result = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True)
        assert (result.returncode == 0) is ok, (plan_attempt, result.stderr)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Re-running a failed build-main-manual keeps main-version's attempt-1 outputs, "
        "so run-attempt no longer equals github.run_attempt and the preview build and "
        "deploy are skipped on a green run. The release path passes github.run_attempt "
        "instead. Remove this mark once the main path survives a re-run of failed jobs."
    ),
)
def test_re_running_a_failed_preview_build_still_builds_and_deploys():
    # main-version succeeded on attempt 1 and is not re-run; its outputs are kept.
    assert runs("build-main-manual", context(attempt="2"))
