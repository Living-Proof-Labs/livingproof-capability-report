"""Trial rows link their media by ``original_result.index`` when trials are seedless.

``fixtures/verifier-v6-run/47594969604/report.json`` is the capability-report artifact
from verification-reports-action run 47594969604 (PR 211, head 9ece234). Its bundle
1.1.0 results store only ``original_result: {"index": n}`` and its decisions store
``failures: []``. The verifier's evidence links tag the trial video with ``"seed": 1``,
the trial index. The site publishes that video under a path, as the test does here.
"""

import copy
import json
from pathlib import Path

from livingproof_capability_report import sections
from livingproof_capability_report.core import render

REPORT = Path(__file__).parent / "fixtures/verifier-v6-run/47594969604/report.json"
VIDEO = "evidence/video/trial-01-fail.mp4"


def published():
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    report = copy.deepcopy(report)
    for entry in report["evidence_links"]["links"]:
        if entry.get("kind") == "video":
            entry.pop("url", None)
            entry["path"] = VIDEO
    return report


def failed_rows(page):
    table = page.split("<table class='failed'>", 1)[1].split("</table>", 1)[0]
    return table.split("<tbody>", 1)[1].split("</tr>")


def test_fixture_is_the_seedless_shape():
    report = published()
    result = report["source_bundle"]["results"][0]
    assert result["original_result"] == {"index": 1}
    assert report["decisions"][0]["failures"] == []
    video = [e for e in report["evidence_links"]["links"] if e.get("kind") == "video"]
    assert [(e["seed"], e["status"]) for e in video] == [(1, "FAIL")]


def test_trial_row_links_its_video_by_index():
    report = published()
    summary = report["summaries"][0]
    rows = failed_rows(sections.trials(report, summary))
    row = rows[0]
    assert f"title='{report['decisions'][0]['result_id']}'" in row
    assert ">trial 1<" in row
    assert f"<a href='{VIDEO}'>video</a>" in row


def test_full_page_trials_table_links_the_video():
    page = render(published(), "html")
    trials = page.split("<section class='trials'>", 1)[1].split("</section>", 1)[0]
    assert f"href='{VIDEO}'" in trials


def test_stored_seed_still_wins_over_index():
    """Legacy bundles key media by their stored seed, never by a position."""
    assert sections._seed({"original_result": {"seed": 7, "index": 2}}, {}) == 7
    failure = {"failures": [{"seed": 4}]}
    assert sections._seed({"original_result": {"index": 2}}, failure) == 4
    assert sections._seed({"original_result": {"index": 2}}, {"failures": []}) == 2
    assert sections._seed({}, {}) is None
