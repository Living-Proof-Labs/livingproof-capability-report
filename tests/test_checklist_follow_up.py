"""Checklist follow-up (#179): reason matching, trial tags, and one hidden-text class."""

from __future__ import annotations

import re

from livingproof_capability_report import html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_integrity_checklist import _failing_document, _real_integrity


def _corner_lock_document():
    """A sentence that says 'lock command speed' and a stored hyphenated subject."""
    document = _real_integrity()
    for check in document["integrity"]["checks"]:
        if check["id"] == "pins":
            check["not_checked"] = list(check.get("not_checked") or []) + [
                {"subject": "lock-command-speed", "reason": "not-declared"}
            ]
    document["descriptor"]["details_copy"] = (
        document["descriptor"]["details_copy"].rsplit("Not checked:", 1)[0]
        + "Not checked: lock command speed, specs, verifier."
    )
    return document


def test_a_not_checked_reason_still_shows_when_spaces_and_hyphens_differ():
    panel = _panel(resolve_one(_corner_lock_document()))
    # One spelling, the stored subject, in the verdict and the row label.
    assert "lock-command-speed" in panel
    assert "lock command speed" not in re.sub(r"<[^>]+>", " ", panel)
    items = re.findall(
        r"<li class='eval-check is-not-checked'>.*?</li>",
        panel,
    )
    lock = next(item for item in items if "lock-command-speed" in item)
    assert "Not declared." in lock
    # The other two rows still keep their recorded reasons.
    assert panel.count("Not recorded by the run.") == 2


def test_a_trial_id_such_as_trial_01_is_shown_as_trial_1():
    panel = _panel(resolve_one(_failing_document()))
    assert "<span class='eval-check-trial'>Trial 1</span>" in panel
    assert "<span class='eval-check-trial'>trial-01</span>" not in panel

    document = _failing_document()
    for check in document["integrity"]["checks"]:
        for finding in check.get("findings") or []:
            finding["trial_id"] = "trial-12"
    panel = _panel(resolve_one(document))
    assert "<span class='eval-check-trial'>Trial 12</span>" in panel



def test_checklist_state_words_use_visually_hidden_and_eval_sr_is_gone():
    panel = _panel(resolve_one(_real_integrity()))
    assert "<span class='visually-hidden'>Passed: </span>" in panel
    assert "eval-sr" not in panel
    css = html_theme.stylesheet()
    # Comments are not a class. The rule itself must be gone.
    stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert ".eval-sr" not in stripped
    assert ".visually-hidden {" in css


# Vera's verification of PR 192: pin the trial-id spellings the PR body names and the
# boundaries of the space/hyphen match, so a narrower regex or a looser key fails here.
def test_trial_ids_named_in_the_pr_body_all_read_trial_n():
    from livingproof_capability_report.evaluators import _trial_tag

    for stored, shown in {
        3: "Trial 3",
        "trial-01": "Trial 1",
        "trial_01": "Trial 1",
        "01": "Trial 1",
        "TRIAL-07": "Trial 7",
        " trial-10 ": "Trial 10",
    }.items():
        assert _trial_tag(stored) == shown, stored
    # Unrecognised strings are left as they are; empty values show no tag.
    assert _trial_tag("warm-up") == "warm-up"
    assert _trial_tag("trial-1a") == "trial-1a"
    assert _trial_tag("") is None
    assert _trial_tag(None) is None


def test_trial_tag_formatting_does_not_rewrite_the_finding_text():
    document = _failing_document()
    for check in document["integrity"]["checks"]:
        for finding in check.get("findings") or []:
            finding["summary"] = "Planned trial trial-01 has no trial evidence."
    document["descriptor"]["details_copy"] = document["descriptor"]["details_copy"].replace(
        "Trial 1 stopped", "Planned trial trial-01 has no trial evidence. Trial 1 stopped"
    )
    panel = _panel(resolve_one(document))
    assert "<span class='eval-check-trial'>Trial 1</span>" in panel
    assert "Planned trial trial-01 has no trial evidence." in panel


def test_reason_match_is_only_spaces_versus_hyphens_not_a_prefix():
    document = _corner_lock_document()
    document["descriptor"]["details_copy"] = (
        document["descriptor"]["details_copy"].rsplit("Not checked:", 1)[0]
        + "Not checked: lock command, specs, verifier."
    )
    panel = _panel(resolve_one(document))
    items = re.findall(r"<li class='eval-check is-not-checked'>.*?</li>", panel)
    lock = next(item for item in items if "lock command<" in item)
    # A different subject keeps its own label and does not borrow another reason.
    assert "Not declared" not in lock
