"""The Debian lane warns without weakening required Python/release gates."""

from pathlib import Path
from shutil import copyfile
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
JOBS = yaml.safe_load((ROOT / ".github/workflows/verify.yml").read_text())["jobs"]


def step(job, *, step_id=None, command=None):
    return next(
        item
        for item in JOBS[job]["steps"]
        if (step_id is not None and item.get("id") == step_id)
        or (command is not None and item.get("run") == command)
    )


def test_debian_jobs_have_their_own_budget_and_do_not_gate_python():
    independent = {"optional-debian-verify", "optional-debian-build", "optional-debian-proof"}
    assert {name for name, job in JOBS.items() if job.get("continue-on-error")} == independent
    for name in independent:
        steps = JOBS[name]["steps"]
        assert JOBS[name]["permissions"] == {"contents": "read"}
        assert JOBS[name]["timeout-minutes"] <= 12
        runs = [item.get("run", "") for item in steps]
        assert any("timeout -k 10" in run for run in runs)
        assert any("::warning" in run for run in runs)
    for job in ("verify", "publish"):
        for cmd in ("task package", "task smoke"):
            assert not step(job, command=cmd).get("continue-on-error")
        assert "task package:debian" not in str(JOBS[job])
        assert "test_apt_resilience_docker.py" not in str(JOBS[job])
    assert (
        "tests/test_apt_resilience_docker.py"
        in step("optional-debian-verify", step_id="apt-smoke")["run"]
    )
    assert independent.isdisjoint(JOBS["verification-gate"]["needs"])
    assert independent.isdisjoint(JOBS["verify-registry"]["needs"])


def test_release_waits_for_optional_evidence_but_only_requires_green_python():
    publish = JOBS["publish-release"]
    assert {"optional-debian-build", "optional-debian-proof"} <= set(publish["needs"])
    assert "needs.release.result == 'success'" in publish["if"]
    assert "needs.verify-registry.result == 'success'" in publish["if"]
    assert "optional-debian" not in publish["if"]
    proof = next(
        s for s in JOBS["optional-debian-proof"]["steps"] if "upload-artifact@" in s.get("uses", "")
    )
    assert (
        proof["with"]["name"] == "debian-proof-${{ matrix.architecture }}-${{ github.run_attempt }}"
    )
    assert proof["with"]["path"] == "debian-proof/"
    for command in (
        "--debian-proofs debian-proofs --debian-notes debian-notes.md",
        "cat debian-notes.md >> registry-notes.md",
    ):
        assert any(command in item.get("run", "") for item in publish["steps"])


def is_uv(argv, subcommand):
    """The Python archives are built in the shared development image, never on the runner."""
    if argv[:3] != ["docker", "compose", "run"]:
        return False
    at = argv.index("development")
    return argv[at + 1 : at + 3] == ["uv", subcommand]


def run_package(tmp_path, monkeypatch, *, debian, fail_common=False):
    tool_dir = tmp_path / "tools"
    tool_dir.mkdir()
    package = tool_dir / "package.py"
    copyfile(ROOT / "tools/package.py", package)
    calls = []

    def wheel(dirpath):
        calls.append("PyPI wheel only")
        (dirpath / "livingproof_common-1.0.51-py3-none-any.whl").write_bytes(b"common wheel")

    def common_deb(dirpath):
        calls.append("Common Debian metadata")
        if fail_common:
            raise ValueError("GitHub metadata unavailable")
        (dirpath / "python3-livingproof-common_1.0.51_all.deb").write_bytes(b"common deb")

    def command(argv, **kwargs):
        calls.append(argv)
        dist = tmp_path / "dist"
        if is_uv(argv, "build"):
            (dist / "livingproof_capability_report-0.0.0-py3-none-any.whl").write_bytes(b"wheel")
            (dist / "livingproof_capability_report-0.0.0.tar.gz").write_bytes(b"source")
        elif argv[:2] == ["docker", "run"] and "python:3.12.12-slim-bookworm" in argv:
            (dist / "wheels").mkdir()
        elif argv[:2] == ["docker", "save"]:
            Path(argv[3]).write_bytes(b"image")
        elif is_uv(argv, "export"):
            (tmp_path / argv[-1]).write_text("click==8.4.1\n")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setitem(
        sys.modules, "fetch_common", SimpleNamespace(fetch=common_deb, fetch_wheel=wheel)
    )
    monkeypatch.setattr(subprocess, "run", command)
    monkeypatch.setenv("VERSION", "0.0.0")
    monkeypatch.setattr(sys, "argv", [str(package)] + (["--debian"] if debian else []))
    if debian:
        (tmp_path / "dist").mkdir()
        with pytest.raises(ValueError, match="metadata unavailable"):
            runpy.run_path(str(package))
    else:
        runpy.run_path(str(package))
    return calls


def test_required_package_completes_without_common_debian_or_apt(tmp_path, monkeypatch):
    calls = run_package(tmp_path, monkeypatch, debian=False)
    assert calls[0] == "PyPI wheel only"
    assert "Common Debian metadata" not in calls
    assert not any("tools/Dockerfile.packages" in call for call in calls[1:])
    dist = tmp_path / "dist"
    assert len(list(dist.glob("livingproof_capability_report-*.whl"))) == 1
    assert len(list(dist.glob("livingproof_capability_report-*.tar.gz"))) == 1
    assert any(dist.glob("wheelhouse-*.tar.gz"))
    assert not list(dist.glob("*.deb"))
    (native_sum,) = dist.glob("SHA256SUMS-*")
    assert "livingproof_capability_report-0.0.0-py3-none-any.whl" in native_sum.read_text()


def test_python_archives_are_built_in_the_shared_development_image(tmp_path, monkeypatch):
    calls = [c for c in run_package(tmp_path, monkeypatch, debian=False) if isinstance(c, list)]
    assert not any(call[0] == "uv" for call in calls)
    (build,) = [call for call in calls if is_uv(call, "build")]
    assert "--user" in build and "SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0" in build
    assert any(is_uv(call, "export") for call in calls)


def test_optional_package_fails_before_install_when_common_is_unavailable(tmp_path, monkeypatch):
    assert run_package(tmp_path, monkeypatch, debian=True, fail_common=True) == [
        "Common Debian metadata"
    ]
    assert not list((tmp_path / "dist").glob("*.deb"))
