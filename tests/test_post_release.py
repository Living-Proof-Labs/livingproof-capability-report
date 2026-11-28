# SPDX-License-Identifier: Apache-2.0
"""The post-release job checks the published release the way verification did by hand.

tools/post_release.py runs after deploy-manual on every release push. These tests feed
it fake GitHub API answers, fake downloaded assets and a fake live manual, and show
each check refusing the drift it exists to catch.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import subprocess
import json
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("post_release", ROOT / "tools/post_release.py")
post_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(post_release)
CheckError = post_release.CheckError

VERSION = "3.22.0"
COMMIT = "e9263cfdf22903fa7c2d824fb1bbfa376f993d12"
URL = "https://docs.example.invalid/livingproof-capability-report/"


# Version bump: the version is the semantic-release bump of the commits since the last tag.


@pytest.mark.parametrize(
    ("messages", "previous", "version"),
    [
        (["test: pin edges"], "3.22.0", "3.22.1"),
        (["ci: add a job", "Merge pull request #1 from x/y\n\nci: add a job"], "3.22.0", "3.22.1"),
        (["fix(site): x", "feat: y"], "3.21.5", "3.22.0"),
        (["refactor!: drop z"], "3.22.0", "4.0.0"),
        (["docs: x\n\nBREAKING CHANGE: the CLI moved"], "3.22.0", "4.0.0"),
        (["Merge pull request #9\n\nfeat: y", "feat: y"], "3.9.9", "3.10.0"),
    ],
)
def test_the_version_matches_the_commit_types(messages, previous, version):
    assert post_release.check_bump(version, previous, messages).endswith(version)


@pytest.mark.parametrize(
    ("messages", "version"),
    [
        (["feat: y"], "3.22.1"),  # minor needed, patch released
        (["fix: y"], "3.23.0"),  # patch needed, minor released
        (["feat!: y"], "3.23.0"),  # major needed
        (["test: y"], "3.22.2"),  # skipped a number
    ],
)
def test_a_version_that_does_not_match_the_commit_types_is_refused(messages, version):
    with pytest.raises(CheckError, match="bump of 3.22.0"):
        post_release.check_bump(version, "3.22.0", messages)


@pytest.mark.parametrize("messages", [[], ["Merge pull request #1"], ["wip: x"], ["Feat: x"]])
def test_a_release_with_no_releasing_commit_is_refused(messages):
    with pytest.raises(CheckError, match="no commit"):
        post_release.check_bump("3.22.1", "3.22.0", messages)


@pytest.mark.parametrize("version", ["v3.22.0", "3.22", "3.22.0-rc.1", "03.1.0"])
def test_only_stable_versions_are_accepted(version):
    with pytest.raises(CheckError, match="stable semantic version"):
        post_release.check_bump(version, "3.21.0", ["feat: x"])


def test_every_earlier_release_in_this_repository_matches_its_commits():
    """Replays the rule over the repository's own tags when the checkout has them."""
    tags = subprocess.run(
        ["git", "tag", "--list", "v*"], cwd=ROOT, capture_output=True, text=True
    ).stdout.split()
    if len(tags) < 2:
        pytest.skip("shallow checkout without release tags")
    for tag in tags:
        version = tag[1:]
        if not post_release.SEMVER.fullmatch(version):
            continue
        commit = subprocess.run(
            ["git", "rev-parse", f"{tag}^{{commit}}"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()
        previous = post_release.previous_version(version, commit, cwd=ROOT)
        if previous is not None:
            messages = post_release.git_messages(previous, commit, cwd=ROOT)
            post_release.check_bump(version, previous, messages)


# Release: tag at the merge commit, published, stable and Latest.


def fake_api(**changes):
    answers = {
        f"git/ref/tags/v{VERSION}": {
            "ref": f"refs/tags/v{VERSION}",
            "object": {"type": "commit", "sha": COMMIT},
        },
        f"releases/tags/v{VERSION}": {
            "tag_name": f"v{VERSION}",
            "draft": False,
            "prerelease": False,
            "published_at": "2026-11-28T19:44:19Z",
            "assets": [],
        },
        "releases/latest": {"tag_name": f"v{VERSION}"},
    }
    for path, value in changes.items():
        answers[path.replace("_", "/").replace("TAG", f"v{VERSION}")] = value
    return lambda path: answers[path]


def test_a_published_stable_latest_release_at_the_merge_commit_passes():
    assert post_release.check_release(fake_api(), VERSION, COMMIT)["tag_name"] == f"v{VERSION}"


def test_an_annotated_tag_is_peeled_to_its_commit():
    api = fake_api(
        **{
            "git_ref_tags_TAG": {
                "ref": f"refs/tags/v{VERSION}",
                "object": {"type": "tag", "sha": "a" * 40},
            }
        }
    )
    answers = {f"git/tags/{'a' * 40}": {"object": {"type": "commit", "sha": COMMIT}}}
    assert post_release.check_release(lambda p: answers.get(p) or api(p), VERSION, COMMIT)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("git_ref_tags_TAG", {"ref": "refs/tags/vX", "object": {}}, "Tag ref"),
        (
            "git_ref_tags_TAG",
            {"ref": f"refs/tags/v{VERSION}", "object": {"type": "commit", "sha": "b" * 40}},
            "not the released commit",
        ),
        ("releases_latest", {"tag_name": "v3.21.5"}, "Latest release is"),
        ("releases_latest", {"tag_name": None}, "Latest release is"),
    ],
)
def test_a_wrong_tag_or_latest_is_refused(path, value, message):
    with pytest.raises(CheckError, match=message):
        post_release.check_release(fake_api(**{path: value}), VERSION, COMMIT)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("draft", True, "draft"),
        ("draft", None, "draft"),
        ("prerelease", True, "pre-release"),
        ("published_at", None, "publication"),
        ("tag_name", "v3.21.5", "is tagged"),
    ],
)
def test_a_draft_prerelease_or_unpublished_release_is_refused(field, value, message):
    release = fake_api()(f"releases/tags/v{VERSION}") | {field: value}
    with pytest.raises(CheckError, match=message):
        post_release.check_release(fake_api(**{"releases_tags_TAG": release}), VERSION, COMMIT)


def test_a_later_release_may_already_be_latest():
    api = fake_api(releases_latest={"tag_name": "v3.22.1"})
    assert post_release.check_release(api, VERSION, COMMIT)


# Assets: SHA256SUMS covers every asset and every line verifies.


def wheel_bytes(name="livingproof-capability-report", version=VERSION) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as wheel:
        wheel.writestr(
            f"livingproof_capability_report-{version}.dist-info/METADATA",
            f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n\nVersion: 0.0.0\n",
        )
        wheel.writestr("livingproof_capability_report/__init__.py", "")
    return buffer.getvalue()


def release_dir(tmp_path, wheel=None) -> Path:
    files = {
        f"livingproof_capability_report-{VERSION}-py3-none-any.whl": wheel or wheel_bytes(),
        f"livingproof_capability_report-{VERSION}.tar.gz": b"sdist",
        "requirements.txt": b"click==8\n",
        "wheelhouse-amd64.tar.gz": b"amd",
        "wheelhouse-arm64.tar.gz": b"arm",
    }
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)

    def sums(names):
        return "".join(f"{hashlib.sha256(files[n]).hexdigest()}  {n}\n" for n in names)

    amd64 = [n for n in files if "arm64" not in n]
    (tmp_path / "SHA256SUMS-amd64").write_text(sums(amd64))
    (tmp_path / "SHA256SUMS-arm64").write_text(sums(["wheelhouse-arm64.tar.gz"]))
    (tmp_path / "SHA256SUMS").write_text(sums(amd64) + sums(["wheelhouse-arm64.tar.gz"]))
    return tmp_path


def github_release(directory):
    return {
        "assets": [
            {
                "name": p.name,
                "digest": "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest(),
            }
            for p in directory.iterdir()
        ]
    }


def test_matching_checksums_pass(tmp_path):
    directory = release_dir(tmp_path)
    assert post_release.check_assets(directory, github_release(directory)) == [
        "SHA256SUMS: 5 of 5 OK",
        "SHA256SUMS-amd64: 4 of 4 OK",
        "SHA256SUMS-arm64: 1 of 1 OK",
    ]


def test_a_changed_asset_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    (directory / "requirements.txt").write_bytes(b"click==9\n")
    with pytest.raises(CheckError, match="requirements.txt does not match"):
        post_release.check_assets(directory)


def test_an_asset_missing_from_sha256sums_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    (directory / "extra.deb").write_bytes(b"x")
    with pytest.raises(CheckError, match="missing from SHA256SUMS: extra.deb"):
        post_release.check_assets(directory)


def test_a_listed_file_that_was_not_released_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    (directory / "requirements.txt").unlink()
    with pytest.raises(CheckError, match="lists requirements.txt"):
        post_release.check_assets(directory)


def test_a_duplicate_line_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    sums = directory / "SHA256SUMS"
    sums.write_text(sums.read_text() + sums.read_text().splitlines(True)[0])
    with pytest.raises(CheckError, match="more than once"):
        post_release.check_assets(directory)


@pytest.mark.parametrize("line", ["garbage\n", f"{'0' * 64} \n", f"{'A' * 64}  x\n"])
def test_a_malformed_line_is_refused(tmp_path, line):
    directory = release_dir(tmp_path)
    (directory / "SHA256SUMS-arm64").write_text(line)
    with pytest.raises(CheckError, match="SHA256SUMS-arm64 line 1"):
        post_release.check_assets(directory)


def test_missing_or_empty_sha256sums_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    (directory / "SHA256SUMS-arm64").write_text("")
    with pytest.raises(CheckError, match="SHA256SUMS-arm64 is empty"):
        post_release.check_assets(directory)
    (directory / "SHA256SUMS").unlink()
    with pytest.raises(CheckError, match="no SHA256SUMS"):
        post_release.check_assets(directory)


def test_githubs_asset_digest_must_match_the_download(tmp_path):
    directory = release_dir(tmp_path)
    release = github_release(directory)
    release["assets"][0]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(CheckError, match="GitHub's digest"):
        post_release.check_assets(directory, release)


def test_every_release_asset_must_be_downloaded(tmp_path):
    directory = release_dir(tmp_path)
    release = github_release(directory)
    release["assets"].append({"name": "late.deb", "digest": None})
    with pytest.raises(CheckError, match="late.deb was not downloaded"):
        post_release.check_assets(directory, release)


# Wheel: METADATA names this package at exactly the tagged version.


def test_the_wheel_metadata_version_equals_the_tag(tmp_path):
    directory = release_dir(tmp_path)
    wheel = directory / f"livingproof_capability_report-{VERSION}-py3-none-any.whl"
    assert (
        post_release.check_wheel(directory, VERSION)
        == hashlib.sha256(wheel.read_bytes()).hexdigest()
    )


@pytest.mark.parametrize(
    ("wheel", "message"),
    [
        (wheel_bytes(version="0.0.0"), "Version is '0.0.0', not 3.22.0"),
        (wheel_bytes(version="3.22.0.dev1"), "Version is '3.22.0.dev1'"),
        (wheel_bytes(name="livingproof-common"), "Name is 'livingproof-common'"),
    ],
)
def test_a_wheel_with_the_wrong_metadata_is_refused(tmp_path, wheel, message):
    directory = release_dir(tmp_path, wheel)
    with pytest.raises(CheckError, match=message):
        post_release.check_wheel(directory, VERSION)


def test_a_missing_or_extra_reporter_wheel_is_refused(tmp_path):
    directory = release_dir(tmp_path)
    with pytest.raises(CheckError, match="Expected exactly"):
        post_release.check_wheel(directory, "3.22.1")
    (directory / "livingproof_capability_report-3.21.5-py3-none-any.whl").write_bytes(b"")
    with pytest.raises(CheckError, match="Expected exactly"):
        post_release.check_wheel(directory, VERSION)


# Manual: the live build.json and page are this release's build.

WHEEL_SHA = "6" * 64


def build_record(**changes):
    return {
        "edition": "release",
        "version": VERSION,
        "package_version": VERSION,
        "release_tag": f"v{VERSION}",
        "source_commit": COMMIT,
        "source_dirty": False,
        "docs_label": f"Docs: v{VERSION}",
        "wheel": f"livingproof_capability_report-{VERSION}-py3-none-any.whl",
        "wheel_sha256": WHEEL_SHA,
    } | changes


def fake_site(record, page=f"<footer>Docs: v{VERSION}</footer>"):
    pages = {URL + "build.json": json.dumps(record).encode(), URL: page.encode()}
    return lambda url: pages[url]


def test_the_live_manual_of_this_release_passes():
    assert "is v3.22.0" in post_release.check_manual(
        fake_site(build_record()), URL, VERSION, COMMIT, WHEEL_SHA
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"version": "3.21.5"},
        {"source_commit": "c" * 40},
        {"wheel_sha256": "7" * 64},
        {"edition": "candidate"},
        {"source_dirty": True},
        {"release_tag": "v3.21.5"},
    ],
)
def test_a_live_manual_from_another_build_is_refused(changes):
    with pytest.raises(CheckError, match="differs from the release"):
        post_release.check_manual(
            fake_site(build_record(**changes)), URL, VERSION, COMMIT, WHEEL_SHA
        )


def test_the_page_must_show_the_version_label():
    with pytest.raises(CheckError, match="does not show"):
        post_release.check_manual(
            fake_site(build_record(), page="Docs: v3.21.5"), URL, VERSION, COMMIT, WHEEL_SHA
        )


def test_a_later_release_may_already_be_live():
    later = build_record(version="3.22.1", release_tag="v3.22.1")
    assert "later v3.22.1" in post_release.check_manual(
        fake_site(later), URL, VERSION, COMMIT, WHEEL_SHA
    )


def test_the_manual_is_retried_then_fails_loudly():
    slept = []
    with pytest.raises(CheckError, match="never showed v3.22.0 after 3 attempts"):
        post_release.poll_manual(
            fake_site(build_record(version="3.21.5")),
            URL,
            VERSION,
            COMMIT,
            WHEEL_SHA,
            attempts=3,
            delay=7,
            sleep=slept.append,
        )
    assert slept == [7, 7]


def test_a_manual_that_catches_up_passes_on_a_retry():
    answers = iter([build_record(version="3.21.5"), build_record()])
    state = {}

    def fetch(url):
        if url.endswith("build.json"):
            state["record"] = next(answers)
            return json.dumps(state["record"]).encode()
        return f"Docs: v{state['record']['version']}".encode()

    assert post_release.poll_manual(
        fetch, URL, VERSION, COMMIT, WHEEL_SHA, attempts=3, delay=0, sleep=lambda _: None
    )


def test_a_missed_manual_fails_while_main_is_still_this_commit():
    def poll():
        raise CheckError("never showed")

    api = fake_api(branches_main={"commit": {"sha": COMMIT}})
    with pytest.raises(CheckError, match="never showed"):
        post_release.manual_or_superseded(poll, api, COMMIT)


def test_a_missed_manual_is_a_warning_once_main_has_moved_on(capsys):
    def poll():
        raise CheckError("never showed")

    api = fake_api(branches_main={"commit": {"sha": "d" * 40}})
    assert "main moved on" in post_release.manual_or_superseded(poll, api, COMMIT)
    assert "::warning" in capsys.readouterr().err


# Workflow: the job runs after every released deploy and cannot be silently skipped.


def test_the_post_release_job_runs_after_the_manual_deploy_on_every_release():
    jobs = yaml.safe_load((ROOT / ".github/workflows/verify.yml").read_text())["jobs"]
    job = jobs["post-release-check"]
    assert set(job["needs"]) == {"release", "publish-release", "deploy-manual"}
    condition = " ".join(job["if"].split())
    assert condition.startswith("!cancelled() && ")
    assert "needs.release.outputs.draft-created == 'true'" in condition
    assert job["permissions"] == {"contents": "read"}
    assert "continue-on-error" not in job
    assert all("continue-on-error" not in step for step in job["steps"])
    script = "\n".join(step.get("run", "") for step in job["steps"])
    assert 'test "$PUBLISH_RESULT" = success' in script
    assert 'test "$DEPLOY_RESULT" = success' in script
    assert "python3 tools/post_release.py" in script
    assert "https://docs.livingprooflabs.com/livingproof-capability-report/" in script
    assert "secrets." not in str(job)
