"""A card shows only what its evaluator declared (#207).

The mock evaluators come from livingproof-evaluator, locked in uv.lock at its
v1.15.0 release, and are run here, not copied. They declare card information
only, so neither card may carry reporter-built content: the scenario panels
are gone, and the rest of the run record stays at run level, outside the cards.
"""

import copy
import hashlib
import json
import re
import subprocess
import sys

from livingproof_capability_report.core import render
from test_sections import bundle, report

MOCKS = ("a", "b")
RUN_RECORD = ("<h2>This run</h2>", "This run's constants", "Steps, by success")
REST = ("aria-label='Test context'", "Full lossless report")


def mock_report(tmp_path):
    data = copy.deepcopy(bundle("g1"))
    trials = []
    for index, result in enumerate(data["results"], start=1):
        observation = tmp_path / f"trial-{index}.json"
        observation.write_text(json.dumps({"trial": index}), encoding="utf-8")
        digest = hashlib.sha256(observation.read_bytes()).hexdigest()
        result["evidence"][0]["sha256"] = digest
        trials.append({"index": index, "path": observation.name, "sha256": digest})
    manifest = tmp_path / "evidence.json"
    manifest.write_text(
        json.dumps({"format": "livingproof-hallway-evidence/2.0.0", "trials": {"results": trials}}),
        encoding="utf-8",
    )
    results = {}
    for name in MOCKS:
        out = tmp_path / f"mock-{name}.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "livingproof_evaluator_mock",
                "--mock",
                name,
                manifest,
                "--out",
                out,
            ],
            check=True,
        )
        document = json.loads(out.read_text(encoding="utf-8"))
        results[document["evaluator"]["id"]] = document
    data["assessment"]["advisory_results"] = results
    return report(data), sorted(results)


def panel(page, identity):
    tab = re.search(
        rf"id='evaluator-{re.escape(identity)}'[^>]*><summary[^>]*id='([^']+)'", page
    ).group(1)
    rest = page.split(f"aria-labelledby='{tab}'>", 1)[1]
    return rest.split("<div class='eval-tabpanel'", 1)[0].split("</article>", 1)[0]


def test_mock_cards_show_card_information_only(tmp_path):
    value, identities = mock_report(tmp_path)
    page = render(value, "html")
    assert identities == ["mock-evaluator-a", "mock-evaluator-b"]
    for identity in identities:
        card = panel(page, identity)
        assert "Demo data from mock evaluators." in card
        assert "<div class='stored-run'></div>" in card
        for text in RUN_RECORD + REST:
            assert text not in card, (identity, text)


def test_scenario_panels_are_removed_and_the_run_record_stays_at_run_level(tmp_path):
    value, _ = mock_report(tmp_path)
    page = render(value, "html")
    for text in RUN_RECORD:
        assert text not in page
    cards_end = page.index("</article>")
    for text in REST:
        assert page.count(text) == 1, text
        assert page.index(text) > cards_end, text


def test_no_undeclared_run_outcome_card_is_rendered(tmp_path):
    """The reporter never renders a run outcome card that no evaluator declared (#219)."""
    value, _ = mock_report(tmp_path)
    page = render(value, "html")
    assert "<section class='verdict'" not in page
    assert "<strong>Expected:</strong>" not in page
    assert "<strong>Actual:</strong>" not in page
    assert "</article><div class='card'><section id='summary'>" in page

