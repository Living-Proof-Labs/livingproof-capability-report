"""Stage public packages after registry verification; keep CI image archives internal."""

import argparse
import gzip
import hashlib
import re
import shutil
import sys
import tarfile
from pathlib import Path


ARCHITECTURES = ("amd64", "arm64")
DEBIAN = "livingproof-capability-report_*_all.deb"
REPORTER_WHEEL = "livingproof_capability_report-*.whl"


def _wheelhouse_members(archive: tarfile.TarFile):
    seen = set()
    for entry in sorted(archive.getmembers(), key=lambda member: member.name):
        name = Path(entry.name)
        if entry.isdir() and entry.name == "wheels":
            continue
        if (not entry.isfile() or len(name.parts) != 2
                or name.parts[0] != "wheels" or name.suffix != ".whl"
                or entry.name != name.as_posix() or entry.name in seen):
            raise ValueError("Unexpected wheelhouse member: " + entry.name)
        seen.add(entry.name)
        yield entry


def stage_wheelhouse(source: Path, target: Path) -> None:
    """Write the public offline archive without redistributing Common."""
    with tarfile.open(source, "r:gz") as incoming, target.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as outgoing:
                for entry in _wheelhouse_members(incoming):
                    if Path(entry.name).name.startswith("livingproof_common-"):
                        continue
                    # Do not inherit build-host timestamps, ownership or PAX headers.
                    canonical = tarfile.TarInfo(entry.name)
                    canonical.size = entry.size
                    canonical.mode = 0o644
                    outgoing.addfile(canonical, incoming.extractfile(entry))


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare_render_wheelhouse(source: Path, target: Path, architecture: str) -> str:
    """Verify the same-run native wheel and internal wheelhouse before using them offline."""
    if architecture not in ARCHITECTURES:
        raise ValueError(f"Unsupported wheelhouse architecture: {architecture}")
    wheel, = source.glob(REPORTER_WHEEL)
    archive = source / f"wheelhouse-{architecture}.tar.gz"
    manifest = source / f"SHA256SUMS-{architecture}"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError(f"Missing native checksum manifest: {manifest.name}")
    lines = manifest.read_text().splitlines()
    for path in (wheel, archive):
        checksum = [line for line in lines if line.endswith(f"  {path.name}")]
        if (path.is_symlink() or not path.is_file()
                or checksum != [f"{_digest(path)}  {path.name}"]):
            raise ValueError(f"Missing or invalid native checksum for {path.name}")

    with tarfile.open(archive, "r:gz") as incoming:
        members = list(_wheelhouse_members(incoming))
        candidate = next((entry for entry in members if entry.name == f"wheels/{wheel.name}"), None)
        if (candidate is None
                or hashlib.file_digest(incoming.extractfile(candidate), "sha256").hexdigest()
                != _digest(wheel)):
            raise ValueError("The native wheelhouse does not contain the exact candidate wheel")
        target.mkdir(exist_ok=False)
        for entry in members:
            with (target / Path(entry.name).name).open("xb") as stream:
                shutil.copyfileobj(incoming.extractfile(entry), stream)
    return wheel.name


def _verified_debian(source: Path, proof_dir: Path | None) -> tuple[Path, bytes] | None:
    candidates = list(source.glob(DEBIAN))
    wheels = list(source.glob(REPORTER_WHEEL))
    if (proof_dir is None or proof_dir.is_symlink()
            or len(candidates) != 1 or len(wheels) != 1):
        return None
    candidate = candidates[0]
    match = re.fullmatch(r"livingproof-capability-report_([0-9]+\.[0-9]+\.[0-9]+)_all\.deb",
                         candidate.name)
    if (match is None or not re.fullmatch(
            rf"livingproof_capability_report-{re.escape(match[1])}(?:-[^.]+)*\.whl",
            wheels[0].name
        ) or candidate.is_symlink() or not candidate.is_file()):
        return None
    try:
        payload = candidate.read_bytes()
        expected = [f"{hashlib.sha256(payload).hexdigest()}  {candidate.name}"]
        for architecture in ARCHITECTURES:
            proof = proof_dir / architecture / "SHA256SUMS"
            if (proof.parent.is_symlink() or proof.is_symlink()
                    or not proof.is_file() or proof.stat().st_size > 256
                    or proof.read_text().splitlines() != expected):
                return None
    except (OSError, UnicodeError):
        return None
    return candidate, payload


def stage(
    source: Path, target: Path, *, debian_proofs: Path | None = None, debian_notes: Path | None = None
) -> list[Path]:
    patterns = (
        REPORTER_WHEEL,
        "livingproof_capability_report-*.tar.gz",
        "requirements.txt",
        "wheelhouse-*.tar.gz",
        "compatibility-*.json",
        "compatibility-*.md",
    )
    assets = sorted({path for pattern in patterns for path in source.glob(pattern)})
    for required in (
        REPORTER_WHEEL,
        "livingproof_capability_report-*.tar.gz",
        "requirements.txt",
        "wheelhouse-amd64.tar.gz",
        "wheelhouse-arm64.tar.gz",
        "compatibility-amd64.json",
        "compatibility-arm64.json",
        "compatibility-amd64.md",
        "compatibility-arm64.md",
    ):
        if not list(source.glob(required)):
            raise ValueError(f"Missing required release asset: {required}")
    leaked = [
        path.name for path in assets if path.name.startswith("image-") and path.suffix == ".tar"
    ]
    if leaked:
        raise ValueError("Image archives stay in CI artifacts: " + ", ".join(leaked))
    debian = _verified_debian(source, debian_proofs)
    if debian is not None:
        assets = sorted([*assets, debian[0]])
    target.mkdir(exist_ok=False)
    for path in assets:
        if debian is not None and path == debian[0]:
            (target / path.name).write_bytes(debian[1])
        elif path.name.startswith("wheelhouse-"):
            # Internal wheelhouses remain complete. Public archives require Common
            # to be acquired independently from its canonical upstream release.
            stage_wheelhouse(path, target / path.name)
        else:
            shutil.copyfile(path, target / path.name)
    checksums = {}
    for path in assets:
        checksums[path.name] = _digest(target / path.name)
    for architecture in ARCHITECTURES:
        selected = [
            p
            for p in assets
            if architecture in p.name
            or (architecture == "amd64" and not any(a in p.name for a in ("amd64", "arm64")))
        ]
        (target / f"SHA256SUMS-{architecture}").write_text(
            "".join(f"{checksums[path.name]}  {path.name}\n" for path in selected)
        )
    (target / "SHA256SUMS").write_text(
        "".join(
            (target / f"SHA256SUMS-{architecture}").read_text()
            for architecture in ARCHITECTURES
        )
    )
    if debian is None:
        note = ("Optional Debian package was not published: exact matching amd64 and arm64 "
                "install/render proof was not available. Python distributions and images are unaffected.")
        print(f"::warning title=Optional Debian release asset::{note}", file=sys.stderr)
    else:
        note = f"Debian package: `{debian[0].name}` passed native amd64 and arm64 install/render checks."
    if debian_notes is not None:
        debian_notes.write_text(f"\n### Debian package\n\n{note}\n")
    return assets


if __name__ == "__main__":
    if sys.argv[1:2] == ["--prepare-render-wheelhouse"]:
        _, _, source, target, architecture = sys.argv
        print(prepare_render_wheelhouse(Path(source), Path(target), architecture))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("source", type=Path)
        parser.add_argument("target", type=Path)
        parser.add_argument("--debian-proofs", type=Path)
        parser.add_argument("--debian-notes", type=Path)
        args = parser.parse_args()
        stage(args.source, args.target, debian_proofs=args.debian_proofs, debian_notes=args.debian_notes)
