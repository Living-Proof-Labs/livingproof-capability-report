# SPDX-License-Identifier: Apache-2.0
"""Local retained-run experiment. Requires the exact downloaded public fixture; no network or approval issuance."""

import sys
import json
import hashlib
import shutil
from pathlib import Path

from livingproof_capability_report import site
from livingproof_capability_report.trusted_viewer import TrustedViewer, PAGE_FLOW_END
from livingproof_capability_report.viewer_page import (
    validate_viewer_page,
    compose_viewer_page,
    shell_after_removing_viewer,
)
from livingproof_capability_report.site.assemble import _VIEWER_FRAME

source = Path(sys.argv[1])
root = Path(sys.argv[2])
root.mkdir(parents=True, exist_ok=False)
# Exact public fixture, verified before copying; no regenerated manifest on the old run.
manifest = (source / "SHA256SUMS").read_bytes()
assert (
    hashlib.sha256(manifest).hexdigest()
    == "deb74fdb4243bcb6c03c64c1cb82f8ba3de26f0b07122fcd9934471db117c8a1"
)
listed = set()
for line in manifest.decode().splitlines():
    digest, name = line.split("  ")
    path = Path(name)
    assert not path.is_absolute() and ".." not in path.parts
    assert not (source / path).is_symlink()
    assert hashlib.sha256((source / path).read_bytes()).hexdigest() == digest
    listed.add(name)
assert {p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()} == listed | {
    "SHA256SUMS"
}
reports = root / "reports"
rel = "unitree-g1/stock-mujoco-hallway/runs/46230888758"
old = reports / rel
shutil.copytree(source, old)


def digests(p):
    return {
        f.relative_to(p).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in p.rglob("*")
        if f.is_file()
    }


original = digests(old)
report = json.loads((old / "report.json").read_bytes())
# Preserve caller approval as a supplied, existing exact pin. This experiment does not authenticate deployment.
pin = TrustedViewer(
    "livingproof-health",
    "1.4.1",
    "Living Proof Labs",
    "trusted-viewer/viewer.html",
    "9c08b355bd6a90f80a79f1d4369282050473db5ae092ae7ddb41ecf46f490995",
    "livingproof-evaluator-health/1",
)


def validate(p):
    return site.checked_report_html(p, "preserved report")


page = (old / "index.html").read_text()
validate_viewer_page(page, report, trusted_viewers=[pin], asset_root=old, validate_shell=validate)
# A local alternate presentation of the same genuine report; not a new simulation/run claim.
newrel = rel.replace("46230888758", "46230888759")
new = reports / newrel
shutil.copytree(old, new)
frame = _VIEWER_FRAME.findall(page)[0]
shell = shell_after_removing_viewer(page, report, frame)
newpage = compose_viewer_page(
    shell, report, trusted_viewers=[pin], asset_root=new, validate_shell=validate
)
assert PAGE_FLOW_END in newpage
(new / "index.html").write_text(newpage)
record = json.loads((new / "run.json").read_bytes())
record["run"].update(
    id="46230888759",
    url="https://github.com/Living-Proof-Labs/verification-reports-action/actions/runs/46230888759",
    created="2026-11-29T06:58:42Z",
)
(new / "run.json").write_text(json.dumps(record))
site.write_published_checksums(new)
neworiginal = digests(new)
for i in range(2):
    incoming = root / f"incoming-{i}" / "unitree-g1" / "stock-mujoco-hallway"
    shutil.copytree(source, incoming)
    shutil.rmtree(incoming / "trusted-viewer")
    (incoming / "index.html").unlink()
    record = json.loads((incoming / "run.json").read_bytes())
    rid = str(46230888760 + i)
    record["run"].update(
        id=rid,
        url=f"https://github.com/Living-Proof-Labs/verification-reports-action/actions/runs/{rid}",
        created=f"2026-11-29T{7 + i:02}:58:42Z",
    )
    (incoming / "run.json").write_text(json.dumps(record))
    site.write_published_checksums(incoming)
    for folder in (old, new):
        validate_viewer_page(
            (folder / "index.html").read_text(),
            report,
            trusted_viewers=[pin],
            asset_root=folder,
            validate_shell=validate,
        )
    site.build(
        reports,
        incoming.parent.parent,
        repository="Living-Proof-Labs/verification-reports-action",
        validated_viewer_runs=[rel, newrel],
        now="2026-11-29T10:00:00Z",
    )
    assert digests(old) == original
    assert digests(new) == neworiginal
    print("mixed restore cycle", i + 1, "old/new unchanged", len(original), len(neworiginal))
print("old index", original["index.html"], "recording", original["health.json"])
