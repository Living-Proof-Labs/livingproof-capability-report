"""The trial list draws the trial, its stored decision and its evidence links only (#231).

The reporter writes no failure sentence and no failure column of its own: no hallway
wording (``legacy_evidence.failure_words``), no ``words`` text built from a stored
failure, and no "Primary failure, then the others" column.
"""

import re

import pytest
from test_publish import example, stored
from test_run_page_narrow_trials import LINKS
from test_sections import bundle, report, top

from livingproof_capability_report import legacy_evidence, sections
from livingproof_capability_report.core import render

# Sentences the reporter used to write for a stored hallway failure.
HALLWAY = re.compile(
    r"drifted [\d.]+ m|touched the (?:left |right )?wall|touched a wall|left the hallway"
    r"|crossed the exit line|did not reach the exit|reached the exit at|base dropped to"
    r"| not measured"
)


def _trials(page: str) -> str:
    return re.search(r"<section class='trials'>.*?</section>", page, re.S).group(0)


@pytest.mark.parametrize("name, failed", [("g1", 8), ("go1", None), ("t1", 20)])
def test_every_trial_keeps_its_stored_decision_and_no_failure_wording(name, failed):
    stored_report = report(bundle(name))
    trials = _trials(top(render(stored_report, "html")))
    ids = [d["result_id"] for d in stored_report["decisions"]]
    for rid in ids:
        assert f"title='{rid}'" in trials, rid
    statuses = re.findall(r"<td data-label='Status'>([^<]*)</td>", trials)
    passed = trials.count("<li class='chip pass'")
    assert len(statuses) + passed == len(ids)
    expected = [d["status"] for d in stored_report["decisions"] if d["status"] != "PASS"]
    assert statuses == expected
    if failed is not None:
        assert len(statuses) == failed
    # The stored step rationales (#401) are the evaluator's own text, not reporter wording.
    own = re.sub(r"<div class='trial-checks'.*?</ul></div>", "", trials, flags=re.S)
    assert "class='trial-checks'" in trials and "class='trial-checks'" not in own
    assert not HALLWAY.search(own), HALLWAY.search(own)
    assert "Primary failure" not in trials
    assert "data-label='Primary failure" not in trials
    assert "class='muted'>then " not in trials


def test_failed_trials_keep_their_evidence_links(tmp_path):
    trials = _trials(render(stored(example(tmp_path), LINKS), "html", retention=7))
    assert (
        "<td data-label='Evidence'><span class='cell-value'>"
        "<a href='evidence/seed-04.mp4'>video</a> · "
        "<a href='evidence/seed-04.mcap'>recording</a></span></td>"
    ) in trials
    assert "<a href='evidence/seed-01.mp4'>video</a>" in trials
    assert "Primary failure" not in trials


def test_the_reporter_failure_wording_is_gone():
    assert not hasattr(sections, "words")
    assert not hasattr(legacy_evidence, "failure_words")
