"""Demo reports use plainly mock evaluators, not real evaluator ids and text (#198)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402

# Real evaluator ids. Matched as whole tokens so the scenario-description
# format name is not treated as livingproof-scenario.
REAL_IDS = (
    "livingproof-run-integrity",
    "livingproof-scenario",
    "livingproof-health",
    "livingproof-evaluator-health",
)
ID_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_-])(?:" + "|".join(re.escape(i) for i in REAL_IDS) + r")(?![A-Za-z0-9_-])"
)

# Sentences copied from the real Run Integrity output into the mocks.
REAL_PHRASES = (
    "Matched the verification lock: runner, world, configuration.",
    "Every planned trial has its observation file.",
    "The plan, the trials and the lock agree on the trial count.",
    "Every trial that ended on its own stopped for a reason the plan allows.",
    "Every recording read is a usable MCAP file that matches media.json",
    "required channels are the default /base_pose, /joint_states",
    "Longest gap allowed",
    "Channels every recording needs",
    "/base_pose, /joint_states",
)


def _hits(text: str) -> list[str]:
    found = [m.group(0) for m in ID_TOKEN.finditer(text)]
    found.extend(phrase for phrase in REAL_PHRASES if phrase in text)
    return found


def test_the_mock_builder_and_demo_reports_do_not_use_real_evaluator_ids_or_wording(
    tmp_path,
):
    source = (TOOLS / "mock_reports.py").read_text(encoding="utf-8")
    assert _hits(source) == []

    reports = mock_reports.build_docs_reports(tmp_path / "html")
    leftovers = []
    for path in sorted(reports.rglob("*")):
        if not path.is_file() or path.suffix not in {".html", ".json", ".md", ".txt"}:
            continue
        hits = _hits(path.read_text(encoding="utf-8"))
        if hits:
            leftovers.append((str(path.relative_to(reports)), hits[:4]))
    assert leftovers == []
