"""Validate all optional Debian evidence before retaining it separately."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

RUNTIMES = {
    "ubuntu:24.04": ("ubuntu", "24.04"),
    "debian:12-slim": ("debian", "12"),
    "debian:13-slim": ("debian", "13"),
}


def _validate(staged, *, started, machine, version, evidence):
    paths = {f"{image.replace(':', '-')}.json": target for image, target in RUNTIMES.items()}
    if {path.name for path in staged.iterdir()} != set(paths):
        raise ValueError("Optional Debian evidence is incomplete or unexpected")
    for name, (os_id, os_version) in paths.items():
        path = staged / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Optional Debian evidence is not a regular file: {name}")
        record = json.loads(path.read_text())
        if not isinstance(record, dict):
            raise ValueError(f"Malformed optional Debian evidence: {name}")
        try:
            recorded = datetime.fromisoformat(record["recorded_at"])
            valid = (
                started <= recorded <= datetime.now(timezone.utc)
                and record["outcome"] == "PASS"
                and record["architecture"] == record["host_machine"] == machine
                and record["install_method"] == "distribution-managed-deb"
                and record["execution"] == "native"
                and record["os_details"]["ID"] == os_id
                and record["os_version"] == os_version
                and record["versions"]["livingproof-capability-report"] == version
                and record["evidence"] == evidence
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Malformed optional Debian evidence: {name}") from error
        if not valid:
            raise ValueError(f"Stale or mismatched optional Debian evidence: {name}")


@contextmanager
def stage_debian_evidence(dist: Path, *, machine: str, version: str, evidence: str):
    """Never expose partial results; none of these files enter the Python summary."""
    target = dist / "compatibility-debian"
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError("Expected an isolated optional Debian evidence directory")
    if target.exists():
        shutil.rmtree(target)  # Old generated output is not proof of this attempt.
    started = datetime.now(timezone.utc)
    with TemporaryDirectory(dir=dist, prefix=".debian-smoke-") as name:
        staged = Path(name)
        yield staged
        _validate(staged, started=started, machine=machine, version=version, evidence=evidence)
        staged.rename(target)
