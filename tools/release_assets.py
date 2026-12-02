"""Stage public packages after registry verification; keep CI image archives internal."""

import hashlib
import shutil
import sys
import tarfile
from pathlib import Path


def stage_wheelhouse(source: Path, target: Path) -> None:
    """Write the public offline archive without redistributing Common."""
    with tarfile.open(source, "r:gz") as incoming, tarfile.open(
        target, "w:gz"
    ) as outgoing:
        seen = set()
        for entry in incoming:
            name = Path(entry.name)
            if entry.isdir() and entry.name == "wheels":
                continue
            if (not entry.isfile() or len(name.parts) != 2
                    or name.parts[0] != "wheels" or name.suffix != ".whl"
                    or entry.name in seen):
                raise ValueError("Unexpected wheelhouse member: " + entry.name)
            seen.add(entry.name)
            if name.name.startswith("livingproof_common-"):
                continue
            outgoing.addfile(entry, incoming.extractfile(entry))


def stage(source: Path, target: Path) -> list[Path]:
    patterns = (
        "livingproof_capability_report-*.whl",
        "livingproof_capability_report-*.tar.gz",
        "livingproof-capability-report_*_all.deb",
        "requirements.txt",
        "wheelhouse-*.tar.gz",
        "compatibility-*.json",
        "compatibility-*.md",
    )
    assets = sorted({path for pattern in patterns for path in source.glob(pattern)})
    for required in (
        "livingproof_capability_report-*.whl",
        "livingproof_capability_report-*.tar.gz",
        "livingproof-capability-report_*_all.deb",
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
    target.mkdir(exist_ok=False)
    for path in assets:
        if path.name.startswith("wheelhouse-"):
            # Internal wheelhouses remain complete. Public archives require Common
            # to be acquired independently from its canonical upstream release.
            stage_wheelhouse(path, target / path.name)
        else:
            shutil.copyfile(path, target / path.name)
    checksums = {}
    for path in assets:
        with (target / path.name).open("rb") as stream:
            checksums[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    for architecture in ("amd64", "arm64"):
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
            for architecture in ("amd64", "arm64")
        )
    )
    return assets


if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]))
