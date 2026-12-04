"""Exercise the browser mirror release contract without registry credentials or network."""

import hashlib
import importlib.util
import io
from email.message import Message
import json
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/browser-tooling.yml"
spec = importlib.util.spec_from_file_location("browser_tooling", ROOT / "tools/browser_tooling.py")
assert spec is not None and spec.loader is not None
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
MIRROR, REPOSITORY, UPSTREAM = tool.MIRROR, tool.REPOSITORY, tool.UPSTREAM


def _digest(raw):
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def _manifest(media_type, **fields):
    return json.dumps({"schemaVersion": 2, "mediaType": media_type, **fields}).encode()


@pytest.fixture
def manifests():
    image_type = "application/vnd.docker.distribution.manifest.v2+json"
    index_type = "application/vnd.docker.distribution.manifest.list.v2+json"
    refs, descriptors, digests = {}, [], {}
    for arch in ("amd64", "arm64"):
        image = _manifest(
            image_type,
            config={"digest": f"sha256:{'a' if arch == 'amd64' else 'b'}{'0' * 63}"},
            layers=[
                {
                    "digest": f"sha256:{'f' * 64}",
                    "mediaType": "application/vnd.docker.image.rootfs.diff.tar.gzip",
                }
            ],
        )
        digest = _digest(image)
        digests[arch] = digest
        refs[f"@{digest}"] = image
        descriptors.append(
            {
                "platform": {"os": "linux", "architecture": arch},
                "digest": digest,
                "size": len(image),
                "mediaType": image_type,
            }
        )
    index = _manifest(index_type, manifests=descriptors)
    data = {**tool.lock(), "index": _digest(index), "linux": digests}
    refs[f"@{data['index']}"] = index
    return data, refs, index


def test_copies_exact_bytes_once_and_retries_without_republishing(manifests):
    data, refs, index = manifests
    target = f":{data['version']}"
    output = {}
    copy = Mock(side_effect=lambda *_: output.update({**refs, target: index}))
    tool.publish(
        data,
        lambda r: refs[r.removeprefix(UPSTREAM)],
        lambda r: output.get(r.removeprefix(MIRROR)),
        copy,
        lambda tag: output.get(f":{tag}"),
    )
    tool.publish(
        data,
        lambda r: refs[r.removeprefix(UPSTREAM)],
        lambda r: output.get(r.removeprefix(MIRROR)),
        copy,
        lambda tag: output.get(f":{tag}"),
    )
    copy.assert_called_once_with(f"{UPSTREAM}@{data['index']}", f"{MIRROR}{target}")


@pytest.mark.parametrize(
    "failure", ["source-child", "existing-tag", "lookup-error", "dest-child", "dest-digest"]
)
def test_refuses_changed_or_ambiguous_registry_bytes(manifests, failure):
    data, refs, index = manifests
    target = f":{data['version']}"
    child = f"@{data['linux']['amd64']}"
    output = {**refs, target: index}
    if failure == "source-child":
        refs[child] += b"\n"
    if failure == "existing-tag":
        output[target] += b"\n"
    if failure == "dest-child":
        output[child] += b"\n"
    if failure == "dest-digest":
        output[f"@{data['index']}"] += b"\n"
    copy = Mock()
    error = "Manifest differs|Platform manifest size differs|registry lookup failed"

    def lookup(tag):
        if failure == "lookup-error":
            raise ValueError("registry lookup failed")
        return output[f":{tag}"]

    with pytest.raises(ValueError, match=error):
        tool.publish(
            data,
            lambda r: refs[r.removeprefix(UPSTREAM)],
            lambda r: output[r.removeprefix(MIRROR)],
            copy,
            lookup,
        )
    copy.assert_not_called()


@pytest.mark.parametrize(
    ("status", "content_type", "data", "expected"),
    [
        (404, "application/json", {"errors": [{"code": "MANIFEST_UNKNOWN"}]}, True),
        (
            404,
            "application/json",
            {"errors": [{"code": "MANIFEST_UNKNOWN"}, {"code": "DENIED"}]},
            False,
        ),
        (401, "application/json", {"errors": [{"code": "MANIFEST_UNKNOWN"}]}, False),
        (503, "application/json", {"errors": [{"code": "MANIFEST_UNKNOWN"}]}, False),
        (404, "text/plain", {"errors": [{"code": "MANIFEST_UNKNOWN"}]}, False),
        (
            404,
            "application/json",
            {"errors": [{"code": "UNAUTHORIZED", "message": "manifest unknown"}]},
            False,
        ),
        (404, "application/json", "manifest unknown", False),
    ],
)
def test_only_authoritative_registry_response_allows_first_copy(
    status, content_type, data, expected
):
    headers = Message()
    headers["Content-Type"] = content_type
    error = HTTPError(
        "https://ghcr.io/v2/example/manifests/version",
        status,
        "response",
        headers,
        io.BytesIO(json.dumps(data).encode()),
    )
    assert tool.missing_tag(error) is expected


def test_no_write_route_from_pr_fork_unprotected_or_other_branch():
    values = {
        "GITHUB_REPOSITORY": REPOSITORY,
        "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REF_PROTECTED": "true",
    }
    assert tool.protected_main(values)
    for key, bad in (
        ("GITHUB_REPOSITORY", "example/fork"),
        ("GITHUB_EVENT_NAME", "pull_request"),
        ("GITHUB_EVENT_NAME", "pull_request_target"),
        ("GITHUB_EVENT_NAME", "workflow_dispatch"),
        ("GITHUB_REF", "refs/heads/topic"),
        ("GITHUB_REF_PROTECTED", "false"),
    ):
        assert not tool.protected_main({**values, key: bad})


def test_publisher_only_follows_protected_main_native_verification():
    workflow = yaml.safe_load((ROOT / WORKFLOW).read_text())
    assert workflow.get(True, workflow.get("on")) == {
        "push": {
            "branches": ["main"],
            "paths": [
                WORKFLOW,
                "tools/browser-tooling.json",
                "tools/browser_tooling.py",
                "tools/smoke_browser_tooling.sh",
            ],
        }
    }
    assert workflow["permissions"] == {}
    verify, release = (workflow["jobs"][name] for name in ("verify", "publish"))
    assert verify["permissions"] == {"contents": "read"}
    assert release["permissions"] == {"contents": "read", "packages": "write"}
    assert release["needs"] == "verify"
    assert workflow["concurrency"]["cancel-in-progress"] is False
    for job in (verify, release):
        assert (
            job["if"].split()
            == (
                f"github.repository == '{REPOSITORY}' && github.event_name == 'push' && "
                "github.ref == 'refs/heads/main' && github.ref_protected"
            ).split()
        )
        assert "continue-on-error" not in job
        assert job["steps"][0]["with"]["persist-credentials"] is False
    assert {row["arch"] for row in verify["strategy"]["matrix"]["include"]} == {"amd64", "arm64"}
    assert "tools/smoke_browser_tooling.sh" in verify["steps"][-1]["run"]
    assert release["steps"][-1]["env"] == {"GH_TOKEN": "${{ github.token }}"}


def test_review_evidence_applies_only_to_this_index():
    data = tool.lock()
    approved = {
        "index": data["index"],
        "evidence": f"https://github.com/{REPOSITORY}/pull/1#pullrequestreview-1",
    }
    tool.require_redistribution_review({**data, "redistribution_review": approved})
    for review in (
        None,
        {**approved, "index": "sha256:" + "1" * 64},
        {**approved, "evidence": f"https://example.invalid/{REPOSITORY}/pull/1#issuecomment-1"},
    ):
        with pytest.raises(ValueError, match="requires recorded notice"):
            tool.require_redistribution_review({**data, "redistribution_review": review})


def test_unreviewed_publish_refuses_before_invoking_registry(monkeypatch):
    data = {**tool.lock(), "redistribution_review": None}
    monkeypatch.setattr(tool, "lock", lambda: data)
    monkeypatch.setattr("sys.argv", ["browser_tooling.py", "publish"])
    monkeypatch.setenv("GITHUB_REPOSITORY", REPOSITORY)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REF_PROTECTED", "true")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="requires recorded notice"):
        tool.main()
