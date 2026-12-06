"""No partial, malformed or previous Debian outcome can become current evidence."""

from datetime import datetime, timedelta, timezone
import importlib.util
import json
import platform
from pathlib import Path
import runpy
from subprocess import TimeoutExpired

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
spec = importlib.util.spec_from_file_location("debian_evidence", TOOLS / "debian_evidence.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
MACHINE = platform.machine()


def put_records(path, *, fault=None):
    for index, (image, (os_id, version)) in enumerate(module.RUNTIMES.items()):
        target = path / f"{image.replace(':', '-')}.json"
        when = datetime.now(timezone.utc)
        if index == 0:
            if fault == "timeout":
                target.write_text("{}")
                raise TimeoutExpired("docker", 1)
            if fault == "partial":
                continue
            if fault == "malformed":
                target.write_text("[}")
                continue
            if fault == "stale":
                when -= timedelta(minutes=1)
        target.write_text(
            json.dumps(
                {
                    "architecture": MACHINE,
                    "evidence": "this attempt",
                    "execution": "native",
                    "host_machine": MACHINE,
                    "install_method": "distribution-managed-deb",
                    "os_details": {"ID": os_id},
                    "os_version": version,
                    "outcome": "PASS",
                    "recorded_at": when.isoformat(),
                    "versions": {"livingproof-capability-report": "0.0.0"},
                }
            )
        )


@pytest.mark.parametrize("fault", ["timeout", "partial", "malformed", "stale"])
def test_does_not_promote_interrupted_or_untrusted_optional_records(tmp_path, fault):
    old = tmp_path / "compatibility-debian"
    old.mkdir()
    put_records(old)
    required = tmp_path / "compatibility"
    required.mkdir()
    marker = required / "wheel.json"
    marker.write_text("required evidence")
    with pytest.raises((TimeoutExpired, ValueError)):
        with module.stage_debian_evidence(
            tmp_path, machine=MACHINE, version="0.0.0", evidence="this attempt"
        ) as staged:
            assert not old.exists()
            put_records(staged, fault=fault)
    assert not old.exists()
    assert not list(tmp_path.glob(".debian-smoke-*"))
    assert marker.read_text() == "required evidence"


def test_only_complete_optional_evidence_promotes_atomically(tmp_path):
    with module.stage_debian_evidence(
        tmp_path, machine=MACHINE, version="0.0.0", evidence="this attempt"
    ) as staged:
        put_records(staged)
        assert not (tmp_path / "compatibility-debian").exists()
    assert len(list((tmp_path / "compatibility-debian").glob("*.json"))) == 3
    assert not list(tmp_path.glob(".debian-smoke-*"))


def test_required_summary_ignores_optional_records_but_rejects_corrupt_python(tmp_path):
    tool = tmp_path / "tools/compatibility_summary.py"
    tool.parent.mkdir()
    tool.write_text((TOOLS / tool.name).read_text())
    dist = tmp_path / "dist"
    required = dist / "compatibility"
    optional = dist / "compatibility-debian"
    required.mkdir(parents=True)
    optional.mkdir()
    for context in ("image", "wheel", "source"):
        (required / f"{context}.json").write_text(json.dumps({"probe": context, "outcome": "PASS"}))
    put_records(optional)
    (optional / "ubuntu-24.04.json").write_text("[}")
    # Also ignore stale Debian records left by older tooling in the old path.
    (required / "ubuntu-24.04.json").write_text("[}")
    runpy.run_path(str(tool))
    (summary,) = dist.glob("compatibility-*.json")
    assert [r["probe"] for r in json.loads(summary.read_text())["records"]] == [
        "image",
        "wheel",
        "source",
    ]
    (required / "wheel.json").write_text("[}")
    with pytest.raises(ValueError):
        runpy.run_path(str(tool))
