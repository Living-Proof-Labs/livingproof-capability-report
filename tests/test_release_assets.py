"""Public releases retain packages while image transfers remain CI artifacts."""

import hashlib
import importlib.util
import re
import io
import os
import platform
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_assets", ROOT / "tools/release_assets.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def populate(root):
    names = [
        "livingproof_capability_report-1.2.0.whl",
        "livingproof_common-1.0.0.whl",
        "livingproof_capability_report-1.2.0.tar.gz",
        "livingproof-capability-report_1.2.0_all.deb",
        "python3-livingproof-common_1.0.0_all.deb",
        "requirements.txt",
    ]
    for arch in ("amd64", "arm64"):
        names += [
            f"wheelhouse-{arch}.tar.gz",
            f"compatibility-{arch}.json",
            f"compatibility-{arch}.md",
        ]
    for name in names + [
        "image-amd64.tar",
        "image-arm64.tar",
        "image-id-amd64.txt",
        "image-id-arm64.txt",
        "SHA256SUMS",
        "SHA256SUMS-amd64",
        "SHA256SUMS-arm64",
    ]:
        (root / name).write_text(name)
    for arch in ("amd64", "arm64"):
        with tarfile.open(root / f"wheelhouse-{arch}.tar.gz", "w:gz") as archive:
            for filename in (
                "livingproof_common-1.0.0.whl",
                "livingproof_capability_report-1.2.0.whl",
            ):
                data = filename.encode()
                entry = tarfile.TarInfo("wheels/" + filename)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
    return [
        n for n in names if not n.startswith(("livingproof_common-", "python3-livingproof-common_"))
    ]


def write_debian_proofs(source):
    (candidate,) = source.glob("livingproof-capability-report_*_all.deb")
    proof_dir = source / "proofs"
    record = f"{hashlib.sha256(candidate.read_bytes()).hexdigest()}  {candidate.name}\n"
    for arch in ("amd64", "arm64"):
        path = proof_dir / arch / "SHA256SUMS"
        path.parent.mkdir(parents=True)
        path.write_text(record)
    return candidate, proof_dir


def test_public_assets_preserve_packages_and_checksums_without_images(tmp_path):
    names = populate(tmp_path)
    target = tmp_path / "public"
    candidate, proofs = write_debian_proofs(tmp_path)
    notes = tmp_path / "debian-notes.md"
    module.stage(tmp_path, target, debian_proofs=proofs, debian_notes=notes)
    assert (target / candidate.name).read_bytes() == candidate.read_bytes()
    assert candidate.name in notes.read_text() and "passed native" in notes.read_text()
    assert {p.name for p in target.iterdir()} == set(names) | {
        "SHA256SUMS",
        "SHA256SUMS-amd64",
        "SHA256SUMS-arm64",
    }
    assert (tmp_path / "image-amd64.tar").exists()
    assert (tmp_path / "image-arm64.tar").exists()
    assert "image-" not in (target / "SHA256SUMS").read_text()
    assert not list(target.glob("image-*"))
    for arch in ("amd64", "arm64"):
        with tarfile.open(target / f"wheelhouse-{arch}.tar.gz") as archive:
            assert archive.getnames() == ["wheels/livingproof_capability_report-1.2.0.whl"]
        with tarfile.open(tmp_path / f"wheelhouse-{arch}.tar.gz") as archive:
            assert "wheels/livingproof_common-1.0.0.whl" in archive.getnames()
    assert (tmp_path / "python3-livingproof-common_1.0.0_all.deb").exists()
    for line in (target / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split("  ")
        assert checksum == hashlib.sha256((target / name).read_bytes()).hexdigest()
    assert len((target / "SHA256SUMS").read_text().splitlines()) == len(names)


def test_missing_architecture_package_blocks_staging(tmp_path):
    populate(tmp_path)
    (tmp_path / "wheelhouse-arm64.tar.gz").unlink()
    with pytest.raises(ValueError, match="wheelhouse-arm64"):
        module.stage(tmp_path, tmp_path / "public")
    assert not (tmp_path / "public").exists()


def assert_workflow_gates_public_assets(text):
    jobs = yaml.safe_load(text)["jobs"]
    assert "verify-registry" in jobs
    for job, dependencies in {
        "release": {"verify"},
        "publish": {"release"},
        "manifest": {"release", "publish"},
        "verify-registry": {"release", "manifest"},
        "publish-release": {"release", "verify-registry"},
    }.items():
        needs = jobs[job]["needs"]
        assert dependencies <= set([needs] if isinstance(needs, str) else needs)
    assert "gh release upload" not in str(jobs["publish"])
    assert "gh release upload" not in str(jobs["manifest"])
    assert "tools/release_assets.py" in str(jobs["publish-release"])
    assert "tools/registry_release.py resolve" in str(jobs["manifest"])
    assert "tools/registry_release.py notes" in str(jobs["publish-release"])
    # Check the workflow identity and exact version pin, not Renovate's chosen patch.
    assert re.fullmatch(
        r"Living-Proof-Labs/collaboration-guidelines/\.github/workflows/"
        r"semantic-release\.yml@v[0-9]+\.[0-9]+\.[0-9]+",
        jobs["release"]["uses"],
    )
    assert jobs["release"]["with"]["draft-release"] is True
    for job in ("verify", "publish"):
        transfers = [s for s in jobs[job]["steps"] if s.get("with", {}).get("path") == "dist/"]
        assert transfers and all(s["with"]["retention-days"] == 14 for s in transfers)
    smoke = next(
        step["run"]
        for step in jobs["verify-registry"]["steps"]
        if "docker pull" in step.get("run", "")
    )
    assert 'DOCKER_CONFIG="$(mktemp -d)"' in smoke
    assert 'docker pull --platform "linux/${{ matrix.architecture }}" "$reference"' in smoke
    assert "image-id-${{ matrix.architecture }}.txt" in smoke
    assert "defusedxml" in smoke
    assert "debian:13-slim" in str(jobs["optional-debian-proof"])
    publish_steps = [
        step
        for step in jobs["publish-release"]["steps"]
        if str(step.get("uses", "")).startswith(
            "Living-Proof-Labs/collaboration-guidelines/.github/actions/publish-draft-release@"
        )
    ]
    assert len(publish_steps) == 1
    assert publish_steps[0]["with"]["assets"] == "public/*"
    assert publish_steps[0]["with"]["asset-policy"] == "strict"


def test_workflow_gates_public_assets_on_registry_verification():
    assert_workflow_gates_public_assets((ROOT / ".github/workflows/verify.yml").read_text())


@pytest.mark.parametrize("version", ["v9.6.3", "v9.6.5", "v9.6.6"])
def test_workflow_gate_accepts_guidelines_patch_updates(version):
    text = (ROOT / ".github/workflows/verify.yml").read_text()
    text, count = re.subn(
        r"semantic-release\.yml@v[0-9.]+", f"semantic-release.yml@{version}", text
    )
    assert count == 1
    assert_workflow_gates_public_assets(text)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("  verify-registry:\n", "  unverified-registry:\n"),
        ("  release:\n    needs: verify\n", "  release:\n    needs: []\n"),
        ("needs: release\n", "needs: []\n"),
        ("  manifest:\n    needs: [release, publish]", "  manifest:\n    needs: [release]"),
        ("needs: [release, manifest]", "needs: [release]"),
        (
            "needs: [release, verify-registry, optional-debian-build, optional-debian-proof]",
            "needs: [release]",
        ),
        ("draft-release: true", "draft-release: false"),
        ("asset-policy: strict", "asset-policy: clobber"),
        ("tools/registry_release.py resolve", "echo resolve"),
        ("docker pull --platform", "echo --platform"),
        ("semantic-release.yml@", "other-release.yml@"),
        (
            "Living-Proof-Labs/collaboration-guidelines/.github/workflows/semantic-release.yml",
            "other-owner/collaboration-guidelines/.github/workflows/semantic-release.yml",
        ),
    ],
)
def test_workflow_gate_rejects_missing_safety_contract(before, after):
    text = (ROOT / ".github/workflows/verify.yml").read_text()
    assert text.count(before) == 1
    with pytest.raises((AssertionError, StopIteration)):
        assert_workflow_gates_public_assets(text.replace(before, after))


@pytest.mark.parametrize("ref", ["main", "v9", "v9.6", "v9.6.5-extra"])
def test_workflow_gate_rejects_non_exact_release_pin(ref):
    text = (ROOT / ".github/workflows/verify.yml").read_text()
    text, count = re.subn(r"semantic-release\.yml@v[0-9.]+", f"semantic-release.yml@{ref}", text)
    assert count == 1
    with pytest.raises(AssertionError):
        assert_workflow_gates_public_assets(text)


def test_readme_describes_verified_public_assets():
    readme = (ROOT / "README.md").read_text()
    assert "registry manifest digest" in readme
    assert "retained for 14 days" in readme
    assert "recover-registry.yml" in readme
    assert "Saved `image-amd64.tar`" not in readme
    assert "wheelhouses, saved images" not in readme


@pytest.mark.parametrize(
    "missing",
    [
        "livingproof_capability_report-1.2.0.whl",
        "livingproof_capability_report-1.2.0.tar.gz",
    ],
)
def test_missing_shared_package_blocks_staging(tmp_path, missing):
    populate(tmp_path)
    (tmp_path / missing).unlink()
    with pytest.raises(ValueError, match="Missing required release asset"):
        module.stage(tmp_path, tmp_path / "public")


@pytest.mark.parametrize(
    "name", ["../escape.whl", "wheels/nested/common.whl", "wheels/not-a-wheel.txt"]
)
def test_public_wheelhouse_rejects_unexpected_members(tmp_path, name):
    populate(tmp_path)
    with tarfile.open(tmp_path / "wheelhouse-amd64.tar.gz", "w:gz") as archive:
        entry = tarfile.TarInfo(name)
        entry.size = 1
        archive.addfile(entry, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="Unexpected wheelhouse"):
        module.stage(tmp_path, tmp_path / "public")


def test_installed_smoke_uses_public_wheelhouse_and_separate_common():
    smoke = (ROOT / "tools/smoke.py").read_text()
    assert 'stage_wheelhouse(dist / f"wheelhouse-{architecture}.tar.gz", public_archive)' in smoke
    assert (
        "--no-index --find-links=/packages/public-smoke/wheels /packages/livingproof_common-*.whl"
        in smoke
    )


def test_retry_staging_is_byte_identical_at_different_times(tmp_path, monkeypatch):
    import time

    source = tmp_path / "source"
    source.mkdir()
    populate(source)
    monkeypatch.setattr(time, "time", lambda: 1700000000)
    first = tmp_path / "first"
    module.stage(source, first)
    monkeypatch.setattr(time, "time", lambda: 1800000000)
    second = tmp_path / "second"
    module.stage(source, second)
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {
        p.name: p.read_bytes() for p in second.iterdir()
    }
    for archive in first.glob("wheelhouse-*.tar.gz"):
        header = archive.read_bytes()[:10]
        assert header[3] & 8 == 0  # No gzip original filename.
        assert header[4:8] == b"\0" * 4
        with tarfile.open(archive) as contents:
            assert all("livingproof_common" not in m.name for m in contents)


def test_public_archive_canonicalizes_order_and_metadata(tmp_path):
    def write(path, reverse, stamp):
        with tarfile.open(path, "w:gz") as archive:
            names = ["wheels/z-1.whl", "wheels/a-1.whl"]
            for name in reversed(names) if reverse else names:
                entry = tarfile.TarInfo(name)
                entry.size = 1
                entry.mtime = stamp
                entry.uid = entry.gid = stamp
                entry.uname = entry.gname = str(stamp)
                entry.mode = 0o600
                entry.pax_headers = {"comment": str(stamp)}
                archive.addfile(entry, io.BytesIO(b"x"))

    first, second = tmp_path / "one.tar.gz", tmp_path / "two.tar.gz"
    write(first, False, 10)
    write(second, True, 20)
    one, two = tmp_path / "output-one.tar.gz", tmp_path / "output-two.tar.gz"
    module.stage_wheelhouse(first, one)
    module.stage_wheelhouse(second, two)
    assert one.read_bytes() == two.read_bytes()
    with tarfile.open(one) as archive:
        assert archive.getnames() == ["wheels/a-1.whl", "wheels/z-1.whl"]
        assert all(
            m.mtime == 0
            and m.uid == m.gid == 0
            and m.mode == 0o644
            and not m.uname
            and not m.gname
            and not m.pax_headers
            for m in archive
        )


@pytest.mark.parametrize(
    "fault",
    [
        "missing-package",
        "missing-amd64",
        "missing-arm64",
        "wrong-name",
        "wrong-version",
        "wrong-digest",
        "different-candidate",
        "extra-record",
        "symlink",
    ],
)
def test_optional_debian_is_omitted_when_exact_native_proof_is_missing(tmp_path, capsys, fault):
    populate(tmp_path)
    candidate, proofs = write_debian_proofs(tmp_path)
    if fault == "missing-package":
        candidate.unlink()
    if fault.startswith("missing-") and fault != "missing-package":
        (proofs / fault.removeprefix("missing-") / "SHA256SUMS").unlink()
    if fault == "wrong-name":
        proof = proofs / "arm64" / "SHA256SUMS"
        proof.write_text(
            proof.read_text().replace("livingproof-capability-report", "python3-livingproof-common")
        )
    if fault == "wrong-version":
        candidate.rename(candidate.with_name(candidate.name.replace("1.2.0", "1.3.0")))
        for proof in proofs.glob("*/SHA256SUMS"):
            proof.write_text(proof.read_text().replace("1.2.0", "1.3.0"))
    if fault == "wrong-digest":
        proof = proofs / "arm64" / "SHA256SUMS"
        proof.write_text(proof.read_text().replace(proof.read_text()[:64], "f" * 64))
    if fault == "different-candidate":
        candidate.write_text("candidate changed after architectures tested it")
    if fault == "extra-record":
        proof = proofs / "arm64" / "SHA256SUMS"
        proof.write_text(proof.read_text() * 2)
    if fault == "symlink":
        proof = proofs / "arm64" / "SHA256SUMS"
        proof.unlink()
        proof.symlink_to(proofs / "amd64" / "SHA256SUMS")
    public = tmp_path / "public"
    notes = tmp_path / "notes.md"
    module.stage(tmp_path, public, debian_proofs=proofs, debian_notes=notes)
    assert not list(public.glob("*.deb"))
    assert ".deb" not in (public / "SHA256SUMS").read_text()
    assert list(public.glob("livingproof_capability_report-*.whl"))
    assert "was not published" in notes.read_text()
    assert "::warning title=Optional Debian release asset" in capsys.readouterr().err


def prepare_render_fixture(source, arch, wheel_fault=None):
    reporter = "livingproof_capability_report-1.2.0-py3-none-any.whl"
    (source / reporter).write_bytes(b"exact candidate")
    archive = source / f"wheelhouse-{arch}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name, data in [
            (f"wheels/{reporter}", b"exact candidate" if not wheel_fault else b"different"),
            ("wheels/livingproof_common-1.0.0-py3-none-any.whl", b"locked Common"),
        ]:
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    manifest = source / f"SHA256SUMS-{arch}"
    manifest.write_text(
        "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
            for path in (archive, source / reporter)
        )
    )
    return reporter


@pytest.mark.parametrize("fault", ["archive", "candidate", "archive-candidate", "manifest"])
def test_wheel_render_fails_before_extracting_unverified_inputs(tmp_path, fault):
    arch = "arm64"
    reporter = prepare_render_fixture(tmp_path, arch, wheel_fault=(fault == "archive-candidate"))
    if fault != "archive-candidate":
        target = {
            "archive": tmp_path / f"wheelhouse-{arch}.tar.gz",
            "candidate": tmp_path / reporter,
            "manifest": tmp_path / f"SHA256SUMS-{arch}",
        }[fault]
        target.write_bytes(b"tampered")
    extracted = tmp_path / "wheels"
    with pytest.raises(ValueError):
        module.prepare_render_wheelhouse(tmp_path, extracted, arch)
    assert not extracted.exists()


CURL_STUB = """#!/bin/sh
set -eu
: > "$CURL_LOG"
dest=""
prev=""
for arg in "$@"; do
  printf '%s\\n' "$arg" >> "$CURL_LOG"
  if [ "$prev" = "-o" ] || [ "$prev" = "--output" ]; then dest=$arg; fi
  prev=$arg
done
[ -n "$dest" ]
printf '{}' > "$dest"
"""

DOCKER_STUB = """#!/bin/sh
printf '%s\\n' "$*" > "$DOCKER_LOG"
echo "registry render smoke must not call docker" >&2
exit 99
"""

VENV_PYTHON_STUB = """import os
import sys

open(os.environ["SMOKE_LOG"], "a", encoding="utf-8").write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["-m", "pip"]:
    raise SystemExit(0)
raise SystemExit("unexpected venv python: " + " ".join(sys.argv[1:]))
"""

VENV_CLI_STUB = """#!/bin/sh
set -eu
printf '%s\\n' "$*" >> "$SMOKE_LOG"
if [ "$1" = --version ]; then echo 0.0.0; exit 0; fi
out=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "-o" ]; then out=$arg; fi
  prev=$arg
done
if [ -n "$out" ]; then
  printf '%s\\n' '{"decisions":[1,2,3,4,5,6,7,8]}' > "$out"
  printf 'decisions\\n' >> "$SMOKE_LOG"
  exit 0
fi
printf 'Separate contexts\\n' >> "$SMOKE_LOG"
printf 'Separate contexts\\n'
"""

PYTHON3_WRAPPER = """
import os
import pathlib
import sys

real = os.environ["REAL_PYTHON"]
if sys.argv[1:3] == ["-m", "venv"]:
    dest = pathlib.Path(sys.argv[-1]) / "bin"
    dest.mkdir(parents=True)
    python = dest / "python"
    body = pathlib.Path(os.environ["VENV_PYTHON_STUB"]).read_text(encoding="utf-8")
    if body.startswith("#!"):
        body = chr(10).join(body.splitlines()[1:])
    python.write_text("#!" + real + chr(10) + body + chr(10))
    python.chmod(0o700)
    cli = dest / "livingproof-capability-report"
    cli.write_text(pathlib.Path(os.environ["VENV_CLI_STUB"]).read_text(encoding="utf-8"))
    cli.chmod(0o700)
    raise SystemExit(0)
os.execv(real, [real, *sys.argv[1:]])
"""


def test_required_wheel_smoke_uses_exact_native_wheel_offline(tmp_path):
    """#336: the required wheel smoke must not pull python:*-slim-bookworm from docker.io.

    It uses the job's own Python in a clean venv, and the remaining report fetch is
    retried, time-bounded, and authenticated.
    """
    arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}[platform.machine()]
    reporter = prepare_render_fixture(tmp_path, arch)
    binaries = tmp_path / "bin"
    binaries.mkdir()
    curl_log = tmp_path / "curl.log"
    docker_log = tmp_path / "docker.log"
    log = tmp_path / "smoke.log"
    real_python = os.path.realpath(sys.executable)
    venv_python_stub = tmp_path / "venv-python.py"
    venv_cli_stub = tmp_path / "venv-cli.sh"
    venv_python_stub.write_text(VENV_PYTHON_STUB)
    venv_cli_stub.write_text(VENV_CLI_STUB)
    (binaries / "curl").write_text(CURL_STUB)
    (binaries / "docker").write_text(DOCKER_STUB)
    (binaries / "python3").write_text("#!%s\n" % real_python + PYTHON3_WRAPPER)
    for executable in binaries.iterdir():
        executable.chmod(0o700)
    result = subprocess.run(
        [str(ROOT / "tools/registry_render_smoke.sh"), "--wheel", str(tmp_path)],
        env={
            **os.environ,
            "PATH": f"{binaries}:{os.environ['PATH']}",
            "SMOKE_LOG": str(log),
            "CURL_LOG": str(curl_log),
            "DOCKER_LOG": str(docker_log),
            "REAL_PYTHON": real_python,
            "VENV_PYTHON_STUB": str(venv_python_stub),
            "VENV_CLI_STUB": str(venv_cli_stub),
            "GITHUB_TOKEN": "test-token",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert not docker_log.exists(), docker_log.read_text() if docker_log.exists() else ""
    command = log.read_text()
    assert reporter in command
    assert "-m pip install --no-index --find-links=" in command or (
        "pip install --no-index --find-links=" in command
    )
    assert "Separate contexts" in command and "decisions" in command
    assert "apt-install" not in command
    assert "slim-bookworm" not in command and "docker.io" not in command
    curl_args = [line for line in curl_log.read_text().splitlines() if line]

    def option(name: str) -> str:
        return curl_args[curl_args.index(name) + 1]

    assert int(option("--retry")) >= 3
    connect = int(option("--connect-timeout"))
    maximum = int(option("--max-time"))
    assert connect > 0 and maximum > 0 and maximum <= 300
    assert "Authorization: Bearer test-token" in curl_args
