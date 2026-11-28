"""The evaluator Source line keeps commit IDs out of visible report text (#149, va#90).

Exact provenance stays in ``source_bundle.assessment.advisory_provenance`` and in the
lossless record. Only the human-facing Source line changes: a verified release tag
stands alone, and a commit-only reference gets a neutral label.
"""

import copy
import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from livingproof_capability_report.core import render
from test_advisory import (
    BATTERY_COMMIT,
    GAIT_COMMIT,
    _card,
    bundle,
    load_advisory,
    provenance_record,
    with_maps,
)

ROOT = Path(__file__).resolve().parents[1]
REAL_G1 = ROOT / "tests/fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock"

TAG_LINE = "Source living-proof/battery-thermal@v0.1.0"
COMMIT_LINE = "Source living-proof/gait-noise (no release tag; commit recorded in provenance)"

# 7 to 64 hex characters that mix digits and letters, standing alone.
HEX = re.compile(
    r"(?<![0-9A-Za-z])(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,64}(?![0-9A-Za-z])"
)
# The one digest the heading shows on purpose: the verification lock file, not a commit.
LOCK_DIGEST = re.compile(r"`verification\.lock\.json @ [0-9a-f]{7}`")


class _VisibleText(HTMLParser):
    """Text a reader sees: no scripts, styles or <pre> data, and no attribute values."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self._hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "pre"):
            self._hidden.append(tag)

    def handle_endtag(self, tag):
        if self._hidden and self._hidden[-1] == tag:
            self._hidden.pop()

    def handle_data(self, data):
        if not self._hidden:
            self.parts.append(data)


def visible_text(rendered, fmt):
    if fmt == "html":
        parser = _VisibleText()
        parser.feed(rendered)
        return " ".join(parser.parts)
    # Markdown and text carry the lossless record as JSON data lines; hrefs and titles
    # are link targets and tooltips, not prose.
    lines = [line for line in rendered.splitlines() if not line.lstrip().startswith("{")]
    text = "\n".join(lines)
    text = re.sub(r"<a [^>]*>(.*?)</a>", r"\1", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    return LOCK_DIGEST.sub("", text)


def hexes(rendered, fmt):
    return HEX.findall(visible_text(rendered, fmt))


def owned(tag_ref="v0.1.0", gait_ref=GAIT_COMMIT):
    return {
        "battery-thermal": provenance_record(
            "living-proof/battery-thermal", tag_ref, BATTERY_COMMIT
        ),
        "gait-noise": provenance_record("living-proof/gait-noise", gait_ref, GAIT_COMMIT),
    }


def stored_with(provenance):
    return with_maps(
        bundle("g1"),
        results={
            "battery-thermal": load_advisory("battery-thermal"),
            "gait-noise": load_advisory("gait-noise"),
        },
        provenance=provenance,
    )


def source_lines(rendered):
    return [line.strip() for line in rendered.splitlines() if line.strip().startswith("Source ")]


def test_a_release_tag_is_the_whole_source_line_in_every_format():
    stored = stored_with(owned())
    page = render(stored, "html")
    for fmt, rendered in (
        ("markdown", render(stored, "markdown")),
        ("table", render(stored, "table")),
    ):
        assert TAG_LINE in source_lines(rendered), fmt
    card = _card(page, "battery-thermal")
    assert f"<dt>Source</dt><dd>{TAG_LINE.removeprefix('Source ')}</dd>" in card
    for fmt, rendered in (("html", card), ("markdown", render(stored, "markdown"))):
        assert BATTERY_COMMIT[:12] not in visible_text(rendered, fmt)


def test_a_commit_only_reference_gets_a_neutral_label_in_every_format():
    stored = stored_with(owned())
    page = render(stored, "html")
    card = _card(page, "gait-noise")
    assert f"<dt>Source</dt><dd>{COMMIT_LINE.removeprefix('Source ')}</dd>" in card
    for fmt in ("markdown", "table"):
        assert COMMIT_LINE in source_lines(render(stored, fmt)), fmt
    for fmt, rendered in (
        ("html", card),
        ("markdown", render(stored, "markdown")),
        ("table", render(stored, "table")),
    ):
        text = visible_text(rendered, fmt)
        assert GAIT_COMMIT not in text, fmt
        assert GAIT_COMMIT[:12] not in text, fmt
        assert "fabricated" not in text


def test_a_commit_only_reference_with_a_different_ref_commit_pair_is_labelled_the_same():
    other_ref = "d" * 40
    stored = stored_with(owned(gait_ref=other_ref))
    for fmt in ("markdown", "table"):
        rendered = render(stored, fmt)
        assert COMMIT_LINE in source_lines(rendered)
        assert other_ref not in visible_text(rendered, fmt)


@pytest.mark.parametrize("fmt", ["html", "markdown", "table"])
def test_no_commit_id_shows_in_the_visible_text_of_a_report_with_provenance(fmt):
    rendered = render(stored_with(owned()), fmt)
    assert hexes(rendered, fmt) == []


@pytest.mark.parametrize("fmt", ["html", "markdown", "table"])
def test_the_hex_scan_would_notice_a_commit_id(fmt):
    # The HTML panel shows the Source line in its details row (#162).
    line = "<dd>living-proof/gait-noise" if fmt == "html" else "Source living-proof/gait-noise"
    leaked = render(stored_with(owned()), fmt).replace(line, f"{line} (0123456789ab)", 1)
    assert hexes(leaked, fmt) == ["0123456789ab"]


def test_exact_provenance_is_unchanged_and_only_the_source_line_differs():
    stored = stored_with(owned())
    before = copy.deepcopy(stored)
    markdown = render(stored, "markdown")
    page = render(stored, "html")
    assert stored == before
    recorded = stored["source_bundle"]["assessment"]["advisory_provenance"]
    assert recorded["battery-thermal"]["commit"] == BATTERY_COMMIT
    assert recorded["gait-noise"]["ref"] == GAIT_COMMIT
    # The lossless record in the page still holds the exact values.
    assert BATTERY_COMMIT in page and GAIT_COMMIT in page
    assert json.dumps(recorded["battery-thermal"]["descriptor_sha256"]) in page.replace(
        "&quot;", '"'
    )
    plain = render(
        with_maps(
            bundle("g1"),
            results={
                "battery-thermal": load_advisory("battery-thermal"),
                "gait-noise": load_advisory("gait-noise"),
            },
        ),
        "markdown",
    )
    without_lines = "\n".join(
        line for line in markdown.splitlines() if not line.startswith("Source ")
    )
    assert without_lines.strip() == plain.strip()
    assert re.findall(r"data-grade='[A-Z]+'", page) == re.findall(
        r"data-grade='[A-Z]+'", render(stored_with(None), "html")
    )
    assert stored["source_bundle_sha256"] == before["source_bundle_sha256"]


@pytest.mark.parametrize(
    ("field", "value", "match"),
    [("commit", "e" * 39, "commit"), ("repo", "x", "repo"), ("ref", "v1.2", "ref")],
)
def test_the_refusals_still_stand(field, value, match):
    record = owned()
    record["battery-thermal"][field] = value
    for fmt in ("html", "markdown", "table"):
        with pytest.raises(ValueError, match=match):
            render(stored_with(record), fmt)


@pytest.mark.parametrize("fmt", ["html", "markdown", "table"])
def test_a_new_real_g1_report_shows_no_commit_id_in_its_visible_text(fmt):
    """The stored G1 run report, rendered again by the current reporter."""
    report = json.loads((REAL_G1 / "report.json").read_text(encoding="utf-8"))
    rendered = render(report, fmt)
    assert hexes(rendered, fmt) == []
    if fmt != "html":
        assert "Source Living-Proof-Labs/livingproof-evaluator-health@v1.2.0" in source_lines(
            rendered
        )
