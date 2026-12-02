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


def test_only_debian_commands_can_warn_instead_of_failing_native_builds():
    for job in ("verify", "publish"):
        for cmd in ("task package", "task smoke"):
            assert not step(job, command=cmd).get("continue-on-error")
        optional = step(job, step_id="debian")
        assert optional["continue-on-error"] is True
        assert "task package:debian && task smoke:debian" in optional["run"]
        assert "timeout" in optional["run"]
        warn = next(
            s for s in JOBS[job]["steps"] if s.get("if") == "steps.debian.outcome == 'failure'"
        )
        assert "::warning" in warn["run"] and "rm -f" in warn["run"]
    assert step("verify", step_id="apt-smoke")["continue-on-error"] is True
    assert "tests/test_apt_resilience_docker.py" in step("verify", step_id="apt-smoke")["run"]
    assert not JOBS["verify"].get("continue-on-error")
    assert not JOBS["verify-registry"].get("continue-on-error")
    assert "verify-registry" in JOBS["publish-release"]["needs"]
    assert "registry-render-smoke" in JOBS["verification-gate"]["needs"]


def test_exact_native_debian_proof_is_the_only_optional_asset_path():
    proof = step("verify-registry", step_id="debian-proof")
    assert proof["if"] == "steps.debian-render.outcome == 'success'"
    assert (
        proof["with"]["name"] == "debian-proof-${{ matrix.architecture }}-${{ github.run_attempt }}"
    )
    assert proof["with"]["path"] == "debian-proof/SHA256SUMS"
    assert any(
        "--debian-proofs debian-proofs --debian-notes debian-notes.md" in item.get("run", "")
        for item in JOBS["publish-release"]["steps"]
    )
    assert any(
        "cat debian-notes.md >> registry-notes.md" in item.get("run", "")
        for item in JOBS["publish-release"]["steps"]
    )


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
        if argv[:2] == ["uv", "build"]:
            (dist / "livingproof_capability_report-0.0.0-py3-none-any.whl").write_bytes(b"wheel")
            (dist / "livingproof_capability_report-0.0.0.tar.gz").write_bytes(b"source")
        elif argv[:2] == ["docker", "run"] and "python:3.12.12-slim-bookworm" in argv:
            (dist / "wheels").mkdir()
        elif argv[:2] == ["docker", "save"]:
            Path(argv[3]).write_bytes(b"image")
        elif argv[:2] == ["uv", "export"]:
            Path(argv[-1]).write_text("click==8.4.1\n")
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


def test_optional_package_fails_before_install_when_common_is_unavailable(tmp_path, monkeypatch):
    assert run_package(tmp_path, monkeypatch, debian=True, fail_common=True) == [
        "Common Debian metadata"
    ]
    assert not list((tmp_path / "dist").glob("*.deb"))
