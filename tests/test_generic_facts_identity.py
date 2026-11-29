# SPDX-License-Identifier: Apache-2.0
"""Facts rows on an advisory card change only that card (#140, verification).

Pins two hand checks from the PR 180 review so they stay automatic:

- A descriptor whose ``facts`` give no usable row (an empty list, or rows with
  no visible label) renders exactly like a descriptor with no ``facts``, in
  HTML, Markdown and the text table.
- When one advisory card gains a checklist, the rest of the visible page, the
  Markdown comment and the text table stay byte-identical, so sibling cards
  and grades are untouched.
"""

from __future__ import annotations

import copy

import pytest

from livingproof_capability_report.core import render
from test_advisory import _card, load_advisory, with_advisory
from test_sections import bundle, top

OBSERVATION = "example-observation"
FORMATS = ("html", "markdown", "table")


def _without_facts():
    document = load_advisory(OBSERVATION)
    del document["descriptor"]["facts"]
    return document


def _stored(document):
    return with_advisory(
        bundle("g1"),
        {
            "battery-thermal": load_advisory("battery-thermal"),
            "gait-noise": load_advisory("gait-noise"),
            OBSERVATION: document,
        },
    )


def _visible(stored, fmt):
    text = render(stored, fmt)
    return top(text) if fmt == "html" else text


@pytest.mark.parametrize(
    "facts",
    [
        [],
        [{"state": "passed"}],
        [{"state": "failed", "label": "   ", "detail": "No visible label."}],
        ["not a row", 3, None],
    ],
    ids=["empty", "no-label", "blank-label", "not-objects"],
)
def test_facts_with_no_usable_row_render_like_no_facts(facts):
    expected = _stored(_without_facts())
    document = _without_facts()
    document["descriptor"]["facts"] = copy.deepcopy(facts)
    stored = _stored(document)
    for fmt in FORMATS:
        assert _visible(stored, fmt) == _visible(expected, fmt), fmt
    assert "<div class='eval-checklist'>" not in top(render(stored, "html"))


def test_a_facts_checklist_changes_only_its_own_advisory_panel():
    with_facts = _stored(load_advisory(OBSERVATION))
    without = _stored(_without_facts())
    for fmt in ("markdown", "table"):
        assert render(with_facts, fmt) == render(without, fmt), fmt
    page_with = top(render(with_facts, "html"))
    page_without = top(render(without, "html"))
    card_with = _card(page_with, OBSERVATION)
    card_without = _card(page_without, OBSERVATION)
    assert "<div class='eval-checklist'>" in card_with
    assert "<div class='eval-checklist'>" not in card_without
    # _card joins the tab mark and its panel; they sit apart on the page.
    mark_with, panel_with = card_with.split("</details>", 1)
    mark_without, panel_without = card_without.split("</details>", 1)
    assert mark_with == mark_without
    assert page_with.count(panel_with) == 1
    assert page_without.count(panel_without) == 1
    assert page_with.replace(panel_with, "") == page_without.replace(panel_without, "")
    for sibling in ("battery-thermal", "gait-noise"):
        assert _card(page_with, sibling) == _card(page_without, sibling)
        assert "<div class='eval-checklist'>" not in _card(page_with, sibling)


def test_the_details_paragraph_follows_the_checklist_on_an_advisory_card():
    card = _card(top(render(_stored(load_advisory(OBSERVATION)), "html")), OBSERVATION)
    checklist = card.index("<div class='eval-checklist'>")
    summary = card.index("The rows below are measured observations.")
    details = card.index("A fixture evaluator used only to show generic facts rows")
    assert summary < checklist < details
    assert card.count("A fixture evaluator used only to show generic facts rows") == 1
