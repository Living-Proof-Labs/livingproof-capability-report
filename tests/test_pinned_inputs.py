# SPDX-License-Identifier: Apache-2.0
"""The Pinned inputs block on the run page comes from the reporter (action issue 87).

The Action used to splice this section into report.html itself. It now hands the pin
records to the reporter, which renders the same section. Only HTML carries it here;
the Action keeps stamping the Markdown and text files.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner
from test_publish import example, stored

from livingproof_capability_report.cli import report as cli
from livingproof_capability_report.core import render
from livingproof_capability_report.pinned_inputs import section
from livingproof_capability_report.site.pages import checked_report_html

ROOT = Path(__file__).resolve().parents[1]
REAL_G1 = ROOT / "tests/fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock"

# The Action's spliceHtml matches this and replaces it with pinnedInputsHtml(inputs).
# pinnedInputsHtml includes the trailing newline after </section>.
_ACTION_SECTION = re.compile(r'<section id="pinned-inputs">[\s\S]*?</section>\n?')

PINS = [
    {"name": "livingproof-capability-report", "status": "verified"},
    {"name": "livingproof-capability-verifier", "status": "not-published"},
    {"name": "livingproof-worlds", "status": "resolved"},
    {"name": "livingproof-sim-mujoco", "status": "fixture"},
]
LINES = [
    "livingproof-capability-report: verified (attestation matched)",
    "livingproof-capability-verifier: not-published (no attestation published; commit checked)",
    "livingproof-worlds: resolved (no published commit; tag peeled)",
    "livingproof-sim-mujoco: fixture (this repository's fixture; release not checked)",
]


def _page(tmp_path, pins=PINS, **kwargs):
    return render(stored(example(tmp_path)), "html", pinned_inputs=pins, **kwargs)


def test_the_section_lists_one_line_per_pin_with_the_status_phrase(tmp_path):
    page = _page(tmp_path)
    start = page.index('<section id="pinned-inputs">')
    block = page[start : page.index("</section>", start) + len("</section>")]
    assert block == (
        '<section id="pinned-inputs">\n<h2>Pinned inputs</h2>\n'
        + "\n".join(f"<p>{line}</p>" for line in LINES)
        + "\n</section>"
    )
    assert page.count('id="pinned-inputs"') == 1


def test_a_page_without_pins_is_unchanged(tmp_path):
    manifest = example(tmp_path)
    plain = render(stored(manifest), "html")
    assert render(stored(manifest), "html", pinned_inputs=None) == plain
    assert render(stored(manifest), "html", pinned_inputs=[]) == plain
    assert "pinned-inputs" not in plain


def test_non_empty_pins_match_the_action_splice_on_the_real_g1_page(tmp_path):
    """The section is byte-identical to the Action's pinnedInputsHtml output on G1."""
    html = (REAL_G1 / "report.html").read_text(encoding="utf-8")
    inputs = json.loads((REAL_G1 / "report.json").read_text(encoding="utf-8"))["inputs"]
    spliced = _ACTION_SECTION.search(html)
    assert spliced is not None
    assert section(inputs) == spliced.group(0)
    page = render(stored(example(tmp_path)), "html", pinned_inputs=inputs)
    assert spliced.group(0) in page


def test_the_section_sits_after_the_evidence_and_before_the_lossless_report(tmp_path):
    page = _page(tmp_path)
    here = page.index('id="pinned-inputs"')
    assert "<h2>Evidence</h2>" not in page or page.index("<h2>Evidence</h2>") < here
    assert here < page.index("Full lossless report")


def test_pin_text_is_escaped(tmp_path):
    pins = [{"name": "<script>x</script>&", "status": "<b>odd</b>"}]
    page = _page(tmp_path, pins)
    assert "<script>x</script>" not in page
    assert "&lt;script&gt;x&lt;/script&gt;&amp;: &lt;b&gt;odd&lt;/b&gt;" in page


@pytest.mark.parametrize(
    "bad",
    [
        "verified",
        {"name": "x", "status": "verified"},
        ["x"],
        [{"name": "x"}],
        [{"status": "verified"}],
        [{"name": 3, "status": "verified"}],
        [{"name": "x", "status": None}],
        [{"name": "", "status": "verified"}],
    ],
)
def test_malformed_pins_are_refused(tmp_path, bad):
    with pytest.raises(ValueError, match="pinned"):
        _page(tmp_path, bad)


@pytest.mark.parametrize("fmt", ["json", "markdown", "table", "csv"])
def test_pins_are_for_html_only(tmp_path, fmt):
    with pytest.raises(ValueError, match="HTML"):
        render(stored(example(tmp_path)), fmt, pinned_inputs=PINS, retention=7)


def test_the_published_page_policy_accepts_the_section(tmp_path):
    page = _page(tmp_path)
    assert checked_report_html(page, "report.html") == page


def test_the_command_takes_a_pins_file(tmp_path):
    manifest = example(tmp_path)
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps(PINS), encoding="utf-8")
    out = tmp_path / "report.html"
    result = CliRunner().invoke(
        cli,
        ["render", str(manifest), "--format", "html", "--pinned-inputs", str(pins), "-o", str(out)],
    )
    assert result.exit_code == 0, result.output
    page = out.read_text(encoding="utf-8")
    for line in LINES:
        assert f"<p>{line}</p>" in page


def test_the_command_refuses_pins_for_another_format(tmp_path):
    manifest = example(tmp_path)
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps(PINS), encoding="utf-8")
    result = CliRunner().invoke(
        cli, ["render", str(manifest), "--format", "markdown", "--pinned-inputs", str(pins)]
    )
    assert result.exit_code != 0
    assert "HTML" in result.output


def test_the_command_refuses_a_pins_file_that_is_not_a_list(tmp_path):
    manifest = example(tmp_path)
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps({"name": "x"}), encoding="utf-8")
    result = CliRunner().invoke(
        cli, ["render", str(manifest), "--format", "html", "--pinned-inputs", str(pins)]
    )
    assert result.exit_code != 0
    assert "pinned" in result.output.lower()
