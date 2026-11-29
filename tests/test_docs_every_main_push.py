"""Every push to main deploys the manual, released or not (#184).

The docs deploy used to run only on merges that cut a release, so docs:, test:
and style: merges never refreshed the published manual or the demo reports.
These tests model the real ``verify.yml`` job graph with a small evaluator for
the GitHub expressions it uses, so they fail if the deploy goes back to being
release-only, if a push would deploy twice, or if a pull request could deploy.
They also run the deploy guard steps themselves with local stubs.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tarfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
HELPER = runpy.run_path(str(ROOT / "tools/docs_delivery.py"))
DEPLOY = "./.github/workflows/documentation-deploy.yml"
BUILD = "./.github/workflows/documentation-build.yml"
CANDIDATE = "semantic-release-candidate.yml@"
SHA = "a" * 40
RUN = "4000"
ATTEMPT = "1"
RELEASED = "3.26.2"
PREVIEW = "3.26.2-main.40.1"
PREVIEW_PACKAGE = "3.26.2.dev40" + RUN.zfill(20) + ATTEMPT.zfill(20)


def workflow(name):
    return yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())


# A small evaluator for the GitHub expression subset these workflows use.
TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<op>==|!=|&&|\|\||!|\(|\)|,)"
    r"|(?P<num>[0-9]+)|(?P<word>[A-Za-z_][A-Za-z0-9_.\-]*))"
)
STATUS = {"always", "cancelled", "success", "failure"}


def evaluate(expression, context, results):
    text = expression.strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    source, position = [], 0
    text = text.strip()
    while position < len(text):
        match = TOKEN.match(text, position)
        assert match and match.end() > position, f"Unsupported expression: {text!r}"
        position = match.end()
        if match["str"] is not None:
            source.append(repr(match["str"][1:-1].replace("''", "'")))
        elif match["op"]:
            source.append({"&&": " and ", "||": " or ", "!": " not "}.get(match["op"], match["op"]))
        elif match["num"]:
            source.append(repr(match["num"]))
        else:
            word = match["word"]
            following = text[position:].lstrip()
            if following.startswith("("):
                source.append(f"fn_{word}")
            else:
                literal = {"true": "True", "false": "False", "null": "''"}.get(word)
                source.append(literal or f"lookup({word!r})")

    def lookup(path):
        value = context
        for part in path.split("."):
            value = value.get(part, "") if isinstance(value, dict) else ""
        return "" if value is None else value

    def format_(template, *args):
        for index, arg in enumerate(args):
            template = template.replace("{" + str(index) + "}", str(arg))
        return template

    names = {
        "lookup": lookup,
        "fn_always": lambda: True,
        "fn_cancelled": lambda: False,
        "fn_success": lambda: all(result == "success" for result in results),
        "fn_failure": lambda: any(result == "failure" for result in results),
        "fn_format": format_,
    }
    return eval("".join(source), {"__builtins__": {}}, names)  # noqa: S307


def substitute(value, context):
    if not isinstance(value, str):
        return value
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: str(evaluate(m[1], context, [])), value)


def simulate(event, draft_created, ref="refs/heads/main", run_attempt=ATTEMPT):
    """Return {job: (result, resolved with)} for one verify.yml run."""
    jobs = workflow("verify")["jobs"]
    github = {
        "event_name": event,
        "ref": ref,
        "sha": SHA,
        "run_id": RUN,
        "run_attempt": run_attempt,
        "base_ref": "main" if event == "pull_request" else "",
        "event": {"pull_request": {"head": {"sha": SHA}}} if event == "pull_request" else {},
    }
    released = draft_created == "true"
    produced = {
        "release": {
            "draft-created": draft_created,
            "published": "",
            "version": RELEASED if released else "",
            "git-tag": f"v{RELEASED}" if released else "",
            "commit": SHA,
        },
        "candidate": {
            "version": "",
            "git-tag": "",
            "semver-version": PREVIEW,
            "pep440-version": PREVIEW_PACKAGE,
            "commit": SHA,
            "run-id": RUN,
            "run-attempt": ATTEMPT,
        },
        # A build that runs in this attempt seals and reports this attempt.
        "build": {"artifact-id": "123", "digest": "d" * 64, "attempt": run_attempt},
    }
    state = {}
    while len(state) < len(jobs):
        progressed = False
        for name, job in jobs.items():
            if name in state:
                continue
            needs = job.get("needs", [])
            needs = [needs] if isinstance(needs, str) else needs
            if any(need not in state for need in needs):
                continue
            needs_context = {
                need: {"result": state[need][0], "outputs": state[need][2]} for need in needs
            }
            context = {"github": github, "needs": needs_context, "inputs": {}}
            results = [state[need][0] for need in needs]
            condition = str(job.get("if", ""))
            if not any(f"{fn}()" in condition for fn in STATUS):
                runs = all(result == "success" for result in results)
            else:
                runs = True
            if runs and condition:
                runs = bool(evaluate(condition, context, results))
            uses = job.get("uses", "")
            if not runs:
                state[name] = ("skipped", {}, {})
            else:
                kind = (
                    "release"
                    if name == "release"
                    else "candidate"
                    if CANDIDATE in uses
                    else "build"
                    if uses == BUILD
                    else None
                )
                outputs = produced.get(kind, {})
                inputs = {k: substitute(v, context) for k, v in job.get("with", {}).items()}
                state[name] = ("success", inputs, outputs)
            progressed = True
        assert progressed, "verify.yml job graph has a cycle or unknown need"
    return {name: (result, inputs) for name, (result, inputs, _) in state.items()}


def deployments(run):
    jobs = workflow("verify")["jobs"]
    return [
        inputs
        for name, (result, inputs) in run.items()
        if jobs[name].get("uses") == DEPLOY and result == "success"
    ]


@pytest.mark.parametrize("draft_created", ["", "false"])
def test_a_main_push_that_cuts_no_release_still_deploys_the_manual(draft_created):
    (deploy,) = deployments(simulate("push", draft_created))
    assert deploy["release_tag"] == ""
    assert deploy["version"] == PREVIEW
    assert deploy["package_version"] == PREVIEW_PACKAGE
    assert deploy["commit"] == SHA
    assert deploy["run"] == RUN
    assert deploy["attempt"] == ATTEMPT
    assert deploy["artifact_id"] == "123"
    assert deploy["digest"] == "d" * 64


def test_the_preview_manual_is_built_from_this_exact_main_commit_and_run():
    jobs = workflow("verify")["jobs"]
    run = simulate("push", "false")
    (build,) = [
        inputs
        for name, (result, inputs) in run.items()
        if jobs[name].get("uses") == BUILD and result == "success"
    ]
    assert build == {
        "version": PREVIEW,
        "package_version": PREVIEW_PACKAGE,
        "release_tag": "",
        "commit": SHA,
        "run": RUN,
        "attempt": ATTEMPT,
    }


@pytest.mark.parametrize("draft_created", ["false", "true"])
def test_re_running_failed_jobs_still_deploys_exactly_once(draft_created):
    """Re-run failed jobs keeps the planning jobs' attempt-1 outputs (PR 186 M2).

    A rerun of a failed manual build must rebuild and deploy, not go green silently.
    """
    jobs = workflow("verify")["jobs"]
    run = simulate("push", draft_created, run_attempt="2")
    (deploy,) = deployments(run)
    assert deploy["attempt"] == "2"
    (build,) = [
        inputs
        for name, (result, inputs) in run.items()
        if jobs[name].get("uses") == BUILD and result == "success"
    ]
    assert build["attempt"] == "2"
    assert build["run"] == RUN
    assert build["commit"] == SHA


def test_a_release_push_deploys_the_released_manual_exactly_once():
    (deploy,) = deployments(simulate("push", "true"))
    assert deploy["release_tag"] == f"v{RELEASED}"
    assert deploy["version"] == RELEASED
    assert deploy["commit"] == SHA


@pytest.mark.parametrize(
    "event,ref",
    [
        ("pull_request", "refs/pull/1/merge"),
        ("merge_group", "refs/heads/gh-readonly-queue/main/pr-1"),
        ("push", "refs/heads/feature"),
    ],
)
def test_pull_requests_queues_and_other_branches_never_deploy(event, ref):
    assert deployments(simulate(event, "", ref=ref)) == []


def test_every_deploy_shares_one_serialized_lock_and_the_current_main_guard():
    deploy = workflow("documentation-deploy")["jobs"]["deploy"]
    assert deploy["concurrency"] == {
        "group": "reporter-pages-deployment",
        "cancel-in-progress": False,
    }
    steps = deploy["steps"]
    names = [step.get("id") for step in steps]
    assert names.index("freshness") == names.index("deployment") - 1
    assert steps[-1]["if"] == "steps.freshness.outputs.current == 'true'"
    assert "inputs.release_tag" not in str(deploy["if"]).replace(
        "github.event.inputs.replay_tag == inputs.release_tag", ""
    )
    job_if = deploy["if"]
    context = {
        "github": {"ref": "refs/heads/main", "event_name": "push", "event": {}},
        "inputs": {"release_tag": ""},
    }
    assert evaluate(job_if, context, [])
    context["github"]["event_name"] = "pull_request"
    assert not evaluate(job_if, context, [])


@pytest.mark.parametrize("main_sha,current", [(SHA, "true"), ("b" * 40, "false")])
def test_freshness_guard_skips_a_superseded_revision(tmp_path, main_sha, current):
    step = next(
        step
        for step in workflow("documentation-deploy")["jobs"]["deploy"]["steps"]
        if step.get("id") == "freshness"
    )
    gh = tmp_path / "gh"
    gh.write_text(f"#!/bin/sh\necho {main_sha}\n")
    gh.chmod(0o755)
    output = tmp_path / "output"
    env = {
        **os.environ,
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
        "GH_REPO": "Living-Proof-Labs/livingproof-capability-report",
        "CANDIDATE_SHA": SHA,
    }
    subprocess.run(["bash", "-c", step["run"]], env=env, check=True)
    assert output.read_text().strip() == f"current={current}"


def identity_env(**changes):
    env = {
        **os.environ,
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_SHA": SHA,
        "GITHUB_RUN_ID": RUN,
        "GITHUB_RUN_ATTEMPT": ATTEMPT,
        "RELEASE_TAG": "",
        "VERSION": PREVIEW,
        "PACKAGE_VERSION": PREVIEW_PACKAGE,
        "SOURCE": SHA,
        "PLAN_RUN": RUN,
        "PLAN_ATTEMPT": ATTEMPT,
        "ARTIFACT_ID": "123",
        "REPLAY_TAG": "",
    }
    env.update(changes)
    return env


@pytest.mark.parametrize(
    "changes,ok",
    [
        ({}, True),
        ({"RELEASE_TAG": f"v{RELEASED}", "VERSION": RELEASED, "PACKAGE_VERSION": ""}, True),
        ({"VERSION": "3.26.2-pr.7.40.1"}, False),
        ({"VERSION": RELEASED}, False),
        ({"PACKAGE_VERSION": "3.26.3.dev40"}, False),
        ({"PACKAGE_VERSION": RELEASED}, False),
        ({"GITHUB_EVENT_NAME": "workflow_dispatch"}, False),
        ({"SOURCE": "b" * 40}, False),
        ({"PLAN_RUN": "1"}, False),
    ],
)
def test_deploy_identity_accepts_only_this_runs_main_preview_or_release(changes, ok):
    step = workflow("documentation-deploy")["jobs"]["deploy"]["steps"][0]
    result = subprocess.run(
        ["bash", "-c", step["run"]], env=identity_env(**changes), capture_output=True
    )
    assert (result.returncode == 0) is ok, result.stderr


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"edition": "release"},
        {"release_tag": f"v{RELEASED}"},
        {"version": "3.26.2-main.41.1"},
        {"package_version": RELEASED},
        {"source_commit": "b" * 40},
        {"run_attempt": "2"},
        {"wheel_sha256": "bad"},
    ],
)
def test_privileged_job_reads_only_a_matching_preview_manifest(tmp_path, changes):
    target = tmp_path / "verified-reporter"
    target.mkdir()
    archive = target / "artifact.tar"
    record = {
        "source_commit": SHA,
        "source_dirty": False,
        "edition": "preview",
        "version": PREVIEW,
        "package_version": PREVIEW_PACKAGE,
        "release_tag": None,
        "run_id": RUN,
        "run_attempt": ATTEMPT,
        "wheel_sha256": "c" * 64,
    }
    with tarfile.open(archive, "w") as tar:
        data = json.dumps(record | changes).encode()
        info = tarfile.TarInfo("./build.json")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    step = next(
        step
        for step in workflow("documentation-deploy")["jobs"]["deploy"]["steps"]
        if step.get("id") == "pages-package"
    )
    env = identity_env(
        RUNNER_TEMP=str(tmp_path),
        GITHUB_OUTPUT=str(tmp_path / "output"),
        DIGEST=hashlib.sha256(archive.read_bytes()).hexdigest(),
    )
    result = subprocess.run(["bash", "-c", step["run"]], env=env, capture_output=True)
    assert (result.returncode == 0) is (not changes), result.stderr


def test_main_preview_versions_are_a_preview_edition():
    edition = HELPER["edition"]
    assert edition(PREVIEW, PREVIEW_PACKAGE, "") == "preview"
    assert edition("3.26.2-pr.7.40.1", PREVIEW_PACKAGE, "") == "preview"
    with pytest.raises(ValueError):
        edition(PREVIEW, "3.26.3.dev40", "")
    with pytest.raises(ValueError):
        edition(PREVIEW, PREVIEW_PACKAGE, f"v{RELEASED}")


@pytest.mark.parametrize(
    "changes,ok",
    [
        ({}, True),
        ({"edition": "release"}, False),
        ({"release_tag": "v3.26.2"}, False),
        ({"version": "3.26.2-pr.7.40.1"}, False),
        ({"run_id": "1"}, False),
    ],
)
def test_build_seals_only_a_main_preview_of_this_run(monkeypatch, changes, ok):
    for name, value in {
        "PLAN_COMMIT": SHA,
        "MANUAL_VERSION": PREVIEW,
        "MANUAL_PACKAGE_VERSION": PREVIEW_PACKAGE,
        "MANUAL_RELEASE_TAG": "",
        "PLAN_RUN": RUN,
        "PLAN_ATTEMPT": ATTEMPT,
    }.items():
        monkeypatch.setenv(name, value)
    record = {
        "source_commit": SHA,
        "source_dirty": False,
        "edition": "preview",
        "version": PREVIEW,
        "package_version": PREVIEW_PACKAGE,
        "release_tag": None,
        "run_id": RUN,
        "run_attempt": ATTEMPT,
        "wheel_sha256": "c" * 64,
    } | changes
    if changes.get("version"):
        monkeypatch.setenv("MANUAL_VERSION", changes["version"])
    if ok:
        HELPER["require_manifest"](record)
    else:
        with pytest.raises((ValueError, KeyError)):
            HELPER["require_manifest"](record)


@pytest.mark.parametrize(
    "event,tag,version,ok",
    [
        ("push", "", PREVIEW, True),
        ("push", f"v{RELEASED}", RELEASED, True),
        ("push", "", RELEASED, False),
        ("push", "", "3.26.2-pr.7.40.1", False),
        ("workflow_dispatch", "", PREVIEW, False),
    ],
)
def test_build_source_check_allows_a_main_preview_only_on_push(tmp_path, event, tag, version, ok):
    step = next(
        step
        for step in workflow("documentation-build")["jobs"]["build"]["steps"]
        if step.get("name") == "Require the exact source, run and version selection"
    )
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            "x",
        ],
        check=True,
    )
    head = subprocess.check_output(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], text=True)
    head = head.strip()
    env = {
        **os.environ,
        "GITHUB_EVENT_NAME": event,
        "GITHUB_RUN_ID": RUN,
        "GITHUB_RUN_ATTEMPT": ATTEMPT,
        "GITHUB_REF": "refs/heads/main",
        "EXPECTED_SOURCE": head,
        "PR_BASE": "",
        "PLAN_COMMIT": head,
        "PLAN_RUN": RUN,
        "PLAN_ATTEMPT": ATTEMPT,
        "MANUAL_VERSION": version,
        "MANUAL_PACKAGE_VERSION": PREVIEW_PACKAGE if "-main." in version else version,
        "MANUAL_RELEASE_TAG": tag,
    }
    result = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, env=env, capture_output=True)
    assert (result.returncode == 0) is ok, result.stderr


def test_preview_builds_on_push_are_sealed_for_delivery():
    steps = workflow("documentation-build")["jobs"]["build"]["steps"]
    for step_id in ("seal", "manual-artifact"):
        (step,) = [step for step in steps if step.get("id") == step_id]
        for event, tag, sealed in [
            ("push", "", True),
            ("push", "v3.26.2", True),
            ("workflow_dispatch", "v3.26.2", True),
            ("pull_request", "", False),
        ]:
            context = {"github": {"event_name": event}, "inputs": {"release_tag": tag}}
            assert bool(evaluate(step["if"], context, [])) is sealed, (step_id, event)
