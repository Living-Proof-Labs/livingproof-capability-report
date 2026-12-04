"""Every evaluator card renders generically: nothing is written for one evaluator (#199).

The reporter used to write a trust sentence for a result with an ``integrity``
payload, link it to a Run Integrity glossary, and parse its English sentences
into checklist rows. A card now shows only what the evaluator declared: its
title, purpose, declared rows and details.
"""

import copy
import json
import re
from pathlib import Path

from livingproof_capability_report.evaluators import _panel, resolve_one

HERE = Path(__file__).parent
SRC = HERE.parent / "src"
REAL_G1 = (
    HERE / "fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock/report.json"
)
GLOSSARY_URL = "reading-reports.html#run-integrity-checks-and-terms"
SENTENCES = (
    "Every planned trial has its observation file. "
    "Matched the verification lock: runner, world, configuration. "
    "Stop reasons: the default allowed list. "
    "Not checked: specs, verifier."
)


def _integrity():
    stored = json.loads(REAL_G1.read_text(encoding="utf-8"))["source_bundle"]["assessment"]
    return copy.deepcopy(stored["integrity_results"]["livingproof-run-integrity"])


def _sentence_result(status="COMPLETED"):
    """An integrity result whose descriptor sends sentences and no rows."""
    document = _integrity()
    document["descriptor"].pop("facts", None)
    document["descriptor"]["details_copy"] = SENTENCES
    document["integrity"]["run"]["test_system_status"] = status
    if status == "ERROR":
        document["integrity"]["run"].update(success=False, percentage=0.0)
        for check in document["integrity"]["checks"]:
            check.update(success=False, percentage=0.0)
    return document


def _visible(panel):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", panel))


def test_sentence_style_details_with_no_rows_render_as_the_details_only():
    for status in ("COMPLETED", "ERROR"):
        panel = _panel(resolve_one(_sentence_result(status)))
        text = _visible(panel)
        # No trust sentence or band.
        assert "eval-verdict" not in panel
        for sentence in (
            "This run can be trusted.",
            "This run can't be trusted.",
            "This run can&#x27;t be trusted.",
            "checks passed",
            "Treat this run as inconclusive",
            "This is about the test system, not the robot",
        ):
            assert sentence not in panel, (status, sentence)
        # No glossary link.
        assert "eval-glossary" not in panel
        assert "What do these terms mean?" not in text
        assert "reading-reports" not in panel
        # No rows parsed out of the sentences.
        assert "eval-checklist" not in panel
        assert "eval-checks" not in panel
        assert "eval-group" not in panel
        # The evaluator's own details survive as one paragraph.
        assert f"<p class='more'>{SENTENCES}</p>" in panel


def test_declared_rows_render_only_those_rows():
    document = _sentence_result()
    document["descriptor"]["facts"] = [
        {"state": "passed", "label": "Observation files", "detail": "One per trial"},
        {"state": "not_checked", "label": "specs", "detail": "Not declared."},
    ]
    panel = _panel(resolve_one(document))
    labels = re.findall(r"<li class='eval-check [^']*'>.*?</li>", panel)
    assert len(labels) == 2
    assert "Observation files" in labels[0] and "specs" in labels[1]
    assert "Matched the verification lock" not in panel
    assert "eval-verdict" not in panel
    assert "eval-glossary" not in panel


def test_nothing_in_src_names_run_integrity_or_its_glossary():
    found = []
    for path in sorted(SRC.rglob("*")):
        if not path.is_file() or path.suffix in {".pyc", ".woff", ".woff2", ".png", ".ico"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if GLOSSARY_URL in text or re.search(r"run[ -]integrity", text, re.IGNORECASE):
            found.append(str(path.relative_to(SRC)))
    assert found == []
