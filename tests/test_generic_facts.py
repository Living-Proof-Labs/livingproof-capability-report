# SPDX-License-Identifier: Apache-2.0
"""A non-integrity evaluator's descriptor.facts rows render on its card (#140).

The checklist itself shipped in #174. These tests prove any descriptor can
supply the rows, including one that is not Run Integrity, and that HTML in
the row text is escaped. They also require the vendored evaluator-result
schema to be the current contract (livingproof-evaluator v1.13.0).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from livingproof_capability_report.core import render
from test_advisory import TODAY, _card, _result_validator, both, load_advisory, with_advisory
from test_integrity_checklist import _headings, _items
from test_sections import bundle

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures/advisory"
SCHEMA = FIXTURES / "schema"
CONTRACT_TAG = "v1.13.0"
CONTRACT_COMMIT = "109f25cbe83ad0f01f6f773737c10e7fb5092dec"
# Byte-identical copies of the evaluator-result closure at CONTRACT_COMMIT.
VENDORED_SCHEMA = {
    "defs.schema.json": "ca61a01f85a63950f5a1794a5d190ce032e382fe9cc54ab53435184cec3a9555",
    "descriptor.schema.json": "b795e906ee6d138434dfee2078c768da412a92c179d20af1a0bdf065297b8529",
    "evaluator-result.schema.json": "f254c2c91e8913c969c215a0866431c40a294225db44af28dc68512e9d203228",
    "integrity/checks/ci-publisher.schema.json": "488412d097028ac9cc986cdb22803bb3d02d9e1a42363b13b2234fcee72fe20c",
    "integrity/checks/completeness.schema.json": "549b43f73890c08ca3ebe0f80411545f6bbe225f82e3dacbc362e8a6e8cdbc61",
    "integrity/checks/pins.schema.json": "738aa0d34f9124dfed3dcaa85f448cf12d4e3eef2f665ba0b2fc54a9a9ae4c91",
    "integrity/checks/plan-conformance.schema.json": "e8c32a9368c2213213d0d9581cba676bbbcb8c64c8409782b4d3b750a2e844ba",
    "integrity/checks/recording.schema.json": "3fc8da4d4736dab5c1390cef93400717f78b1a7e02525fb7e78adc85ccd01316",
    "integrity/checks/same-input-agreement.schema.json": "45cbb1d815d48984f4300cedefd3448fbb12da8d260ecb550e9936e6d34b83e5",
    "integrity/checks/termination.schema.json": "82d8241d2c964b55a1572ca77be3ed7f386a3b53515dc3759d2b2fc3f9243f5f",
    "integrity/result.schema.json": "42e4de992c7eb142f3a2f415a809ac9812dd434ee2de2a56e8535e040f8b0622",
    "scenario/result.schema.json": "92a3982e32bdbca75098abba0523ba56731f8f800cd5132d309aff500d03d7e4",
}
OBSERVATION = "example-observation"


def _page(document=None):
    document = load_advisory(OBSERVATION) if document is None else document
    return render(with_advisory(bundle("g1"), {OBSERVATION: document}), "html")


def _observation_card(document=None):
    return _card(_page(document), OBSERVATION)


def test_a_non_integrity_evaluator_renders_each_facts_state_and_a_default_pill():
    card = _observation_card()
    document = load_advisory(OBSERVATION)
    assert document["evaluator"]["kind"] == "advisory"
    assert "integrity" not in document
    items = _items(card)
    assert [(item[0], item[2], item[4]) for item in items] == [
        ("failed", "Peak stayed in band", "Trial 2 went over the recorded limit."),
        ("passed", "Sensor was calibrated", "The meter matched its last check."),
        ("not-checked", "Ambient baseline", "The run did not record a quiet period."),
        ("setting", "Window used", "0.20 s<span class='eval-check-pill'>Default</span>"),
    ]
    assert items[0][1] == "Failed: "
    assert items[1][1] == "Passed: "
    assert items[2][1] == "Not checked: "
    assert items[3][1] == "Setting: "
    assert _headings(card) == ["Checks", "Not checked", "Settings used"]
    assert "Example observation" in card
    assert "Reports measured values as facts rows." in card
    assert "The rows below are measured observations." in card
    assert "A fixture evaluator used only to show generic facts rows" in card


def test_html_in_a_facts_label_detail_and_default_row_is_escaped():
    document = load_advisory(OBSERVATION)
    document["descriptor"]["facts"] = [
        {
            "state": "failed",
            "label": "<b>Peak</b>",
            "detail": "<img src=x onerror=1>",
        },
        {
            "state": "setting",
            "label": "<script>alert(1)</script>",
            "detail": "0.20 s & more",
            "default": True,
        },
    ]
    card = _observation_card(document)
    assert "&lt;b&gt;Peak&lt;/b&gt;" in card
    assert "&lt;img src=x onerror=1&gt;" in card
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in card
    assert "0.20 s &amp; more" in card
    assert "<span class='eval-check-pill'>Default</span>" in card
    assert "<b>" not in card
    assert "<img" not in card
    assert "<script>" not in card
    # A non-boolean default is not printed and cannot carry markup.
    document["descriptor"]["facts"] = [
        {
            "state": "setting",
            "label": "Window used",
            "detail": "0.20 s",
            "default": "<svg onload=alert(1)>",
        }
    ]
    card = _observation_card(document)
    # State icons may use SVG; a string default is not rendered at all.
    assert "<svg onload" not in card
    assert "onload=alert" not in card
    assert "alert(1)" not in card
    assert "eval-check-pill" not in card


def test_existing_advisory_cards_without_facts_keep_their_published_html():
    stored = both()
    page = render(stored, "html")
    assert "eval-checklist" not in _card(page, "battery-thermal")
    assert "eval-checklist" not in _card(page, "gait-noise")
    for fmt, digest in TODAY.items():
        assert hashlib.sha256(render(stored, fmt).encode()).hexdigest() == digest


def test_the_example_observation_fixture_matches_the_current_contract_schema():
    errors = list(_result_validator().iter_errors(load_advisory(OBSERVATION)))
    assert errors == []


def test_vendored_schemas_and_provenance_match_evaluator_v1_13_0():
    note = (FIXTURES / "PROVENANCE.md").read_text(encoding="utf-8")
    assert CONTRACT_TAG in note
    assert CONTRACT_COMMIT in note
    found = {
        path.relative_to(SCHEMA).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in SCHEMA.rglob("*.json")
    }
    assert found == VENDORED_SCHEMA
