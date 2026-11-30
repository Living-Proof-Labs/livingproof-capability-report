"""An advisory-only trial the site gate accepts must not publish a placeholder evaluator (#176).

The gate's own refusal says a trial without an evaluator result "would show a
placeholder evaluator". #176 asks for one Health evaluator card and no
synthesized grading result. Once the gate accepts a trial-bound advisory
contribution, the page it publishes has to show that advisory card alone, not
an extra "Evaluator" mark with "No evaluator descriptor was stored."
"""

import copy
import json
import re
from pathlib import Path

from livingproof_capability_report.core import render
from livingproof_capability_report.evaluators import NO_DESCRIPTOR
from livingproof_capability_report.site.assemble import check_evaluators
from test_sections import bundle, report, top

FIXTURE = Path(__file__).parent / "fixtures/advisory/example-observation/result.json"


def advisory_only_report():
    data = copy.deepcopy(bundle("g1"))
    for result in data["results"]:
        assert not result.get("evaluator_results")
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    document["advisory"]["trials"] = [
        {"index": index, "observation_sha256": result["evidence"][0]["sha256"]}
        for index, result in enumerate(data["results"], start=1)
    ]
    data["assessment"]["advisory_results"] = {document["evaluator"]["id"]: document}
    return report(data), document["evaluator"]["id"]


def test_gate_accepts_the_trial_bound_advisory_only_report():
    value, _ = advisory_only_report()
    check_evaluators(value, FIXTURE)


def test_accepted_advisory_only_page_shows_only_the_advisory_card():
    value, identity = advisory_only_report()
    check_evaluators(value, FIXTURE)
    page = top(render(value, "html"))
    marks = re.findall(r"id='evaluator-([^']+)'", page)
    assert marks == [identity]
    assert NO_DESCRIPTOR not in page


def test_advisory_card_does_not_host_the_stored_run_record():
    value, identity = advisory_only_report()
    page = render(value, "html")
    tab = re.search(
        rf"id='evaluator-{re.escape(identity)}'[^>]*><summary[^>]*id='([^']+)'", page
    ).group(1)
    panel = page.split(f"aria-labelledby='{tab}'>", 1)[1].split("<div class='eval-tabpanel'", 1)[0]
    # A card shows only what its evaluator declared (#207).
    assert "<div class='stored-run'></div>" in panel
    assert "<h2>This run</h2>" not in page
