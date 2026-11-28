# SPDX-License-Identifier: Apache-2.0
"""The reporter's Pinned inputs section is byte-identical to the Action's own function.

verification-reports-action renders the same section with pinnedInputsHtml() in
src/report.mjs. Instead of comparing against a stored copy, this runs that function
with node at a pinned Action commit and diffs its output with section(). Network
opt-in (LIVINGPROOF_NETWORK=1); CI runs it in its own step, where a missing node fails.

Refresh: when the Action changes pinnedInputsHtml, set ACTION_COMMIT to the commit of
the Action release the reporter must match (git ls-remote
https://github.com/Living-Proof-Labs/verification-reports-action 'refs/tags/vX.Y.Z')
and update section() until this passes. Pin text that needs HTML escaping is left
out: the reporter escapes it and the Action interpolates it raw, by design.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path

import pytest
import yaml

from livingproof_capability_report.pinned_inputs import section

ROOT = Path(__file__).resolve().parents[1]
ACTION = "Living-Proof-Labs/verification-reports-action"
ACTION_COMMIT = "1d25fc42ebe85f68663240b5908a4bfa5652892e"  # v3.12.4
SOURCES = ("report.mjs", "definitions.mjs", "provenance.mjs")
REAL_G1 = ROOT / "tests/fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock"

network = pytest.mark.skipif(os.environ.get("LIVINGPROOF_NETWORK") != "1", reason="network opt-in")

CASES = {
    "one per status": [
        {"name": "livingproof-capability-report", "status": "verified"},
        {"name": "livingproof-capability-verifier", "status": "not-published"},
        {"name": "livingproof-worlds", "status": "resolved"},
        {"name": "livingproof-sim-mujoco", "status": "fixture"},
    ],
    "single": [{"name": "livingproof-worlds", "status": "verified"}],
    "unknown status": [{"name": "livingproof-worlds", "status": "weird"}],
    "extra keys": [{"name": "x", "status": "resolved", "ref": "v1.2.3", "sha": "abc"}],
    "real G1": json.loads((REAL_G1 / "report.json").read_text(encoding="utf-8"))["inputs"],
}


@pytest.fixture(scope="module")
def action_html(tmp_path_factory):
    node = shutil.which("node")
    assert node, "node is required for the Action parity check"
    src = tmp_path_factory.mktemp("action") / "src"
    src.mkdir()
    for name in SOURCES:
        url = f"https://raw.githubusercontent.com/{ACTION}/{ACTION_COMMIT}/src/{name}"
        with urllib.request.urlopen(url, timeout=30) as response:
            (src / name).write_bytes(response.read())
    script = (
        "const { pinnedInputsHtml } = await import(process.argv[1]);"
        "const cases = JSON.parse(process.argv[2]);"
        "const out = Object.fromEntries("
        "Object.entries(cases).map(([k, v]) => [k, pinnedInputsHtml(v)]));"
        "process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            script,
            (src / "report.mjs").as_uri(),
            json.dumps(CASES),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


@network
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_section_is_byte_identical_to_the_actions_pinned_inputs_html(action_html, case):
    assert section(CASES[case]) == action_html[case]


def test_ci_runs_the_parity_check_with_the_network_enabled():
    steps = yaml.safe_load((ROOT / ".github/workflows/verify.yml").read_text())["jobs"]["verify"][
        "steps"
    ]
    step = next(s for s in steps if "test_pinned_inputs_action_parity.py" in s.get("run", ""))
    assert step["env"]["LIVINGPROOF_NETWORK"] == "1"
    assert "continue-on-error" not in step
