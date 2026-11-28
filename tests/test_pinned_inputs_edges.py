# SPDX-License-Identifier: Apache-2.0
"""Edge cases for the Pinned inputs section that the first tests leave to manual checks.

The G1 fixture only has ``resolved`` pins, so the other three status phrases are pinned
here against the Action's own ``pinnedInputsHtml`` output. Hostile pin text, the empty
list on the command line, and the other formats' refusal of an empty list are pinned too.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from test_publish import example, stored

from livingproof_capability_report.cli import report as cli
from livingproof_capability_report.core import render
from livingproof_capability_report.pinned_inputs import section
from livingproof_capability_report.site.pages import checked_report_html

# Captured from verification-reports-action ``pinnedInputsHtml`` (src/report.mjs at main,
# 1d25fc4) for these four pins, one per status. To refresh after the Action changes:
#   node -e "import('./src/report.mjs').then(m=>console.log(JSON.stringify(
#     m.pinnedInputsHtml(<the four pins below>))))"
ACTION_FOUR_STATUSES = (
    '<section id="pinned-inputs">\n<h2>Pinned inputs</h2>\n'
    "<p>livingproof-capability-report: verified (attestation matched)</p>\n"
    "<p>livingproof-capability-verifier: not-published "
    "(no attestation published; commit checked)</p>\n"
    "<p>livingproof-worlds: resolved (no published commit; tag peeled)</p>\n"
    "<p>livingproof-sim-mujoco: fixture (this repository's fixture; release not checked)</p>\n"
    "</section>\n"
)
FOUR = [
    {"name": "livingproof-capability-report", "status": "verified"},
    {"name": "livingproof-capability-verifier", "status": "not-published"},
    {"name": "livingproof-worlds", "status": "resolved"},
    {"name": "livingproof-sim-mujoco", "status": "fixture"},
]
HOSTILE = [
    {"name": "<script>alert(1)</script>", "status": "verified", "extra": "<i>never read</i>"},
    {"name": "a\"b'c&d\ne", "status": "fixture"},
    {"name": '</section><section id="pinned-inputs">', "status": "weird<"},
]


def _run(manifest, *args):
    return CliRunner().invoke(cli, ["render", str(manifest), *args])


def test_all_four_status_phrases_match_the_actions_section_byte_for_byte():
    assert section(FOUR) == ACTION_FOUR_STATUSES


def test_hostile_pin_text_is_escaped_and_cannot_close_or_add_a_section(tmp_path):
    page = render(stored(example(tmp_path)), "html", pinned_inputs=HOSTILE)
    assert "<script>alert(1)</script>" not in page
    assert "<i>never read</i>" not in page and "never read" not in page
    assert page.count('<section id="pinned-inputs">') == 1
    start = page.index('<section id="pinned-inputs">')
    block = page[start : page.index("</section>", start) + len("</section>")]
    assert block.count("<p>") == 3 and block.count("</p>") == 3
    assert "<p>&lt;script&gt;alert(1)&lt;/script&gt;: verified (attestation matched)</p>" in block
    assert (
        "<p>a\"b'c&amp;d\ne: fixture (this repository's fixture; release not checked)</p>" in block
    )
    assert (
        '<p>&lt;/section&gt;&lt;section id="pinned-inputs"&gt;: weird&lt;</p>\n</section>' in block
    )
    assert checked_report_html(page, "report.html") == page


def test_an_unknown_status_word_is_shown_as_given_like_the_action():
    pins = [{"name": "x", "status": "weird"}]
    assert section(pins) == (
        '<section id="pinned-inputs">\n<h2>Pinned inputs</h2>\n<p>x: weird</p>\n</section>\n'
    )


@pytest.mark.parametrize(
    "pins",
    [
        [{"name": "   ", "status": "verified"}],
        [{"name": "x", "status": " \n"}],
        [{"name": "x", "status": "verified"}, None],
    ],
)
def test_blank_or_non_object_pins_are_refused(tmp_path, pins):
    with pytest.raises(ValueError, match="pinned"):
        render(stored(example(tmp_path)), "html", pinned_inputs=pins)


@pytest.mark.parametrize("fmt", ["json", "markdown", "table", "csv"])
def test_an_empty_list_is_refused_by_the_other_formats_too(tmp_path, fmt):
    with pytest.raises(ValueError, match="HTML"):
        render(stored(example(tmp_path)), fmt, pinned_inputs=[], retention=7)
    pins = tmp_path / "pins.json"
    pins.write_text("[]", encoding="utf-8")
    result = _run(example(tmp_path), "--format", fmt, "--pinned-inputs", str(pins))
    assert result.exit_code != 0 and "HTML" in result.output


def test_an_empty_pins_file_renders_the_same_page_as_no_flag(tmp_path):
    manifest = example(tmp_path)
    pins = tmp_path / "pins.json"
    pins.write_text("[]", encoding="utf-8")
    plain, empty = tmp_path / "plain.html", tmp_path / "empty.html"
    assert _run(manifest, "--format", "html", "-o", str(plain)).exit_code == 0
    given = _run(manifest, "--format", "html", "--pinned-inputs", str(pins), "-o", str(empty))
    assert given.exit_code == 0, given.output
    assert empty.read_bytes() == plain.read_bytes()
    assert b"pinned-inputs" not in empty.read_bytes()


def test_the_command_takes_pins_when_rendering_a_saved_report_json(tmp_path):
    manifest = example(tmp_path)
    saved = tmp_path / "report.json"
    assert _run(manifest, "--format", "json", "-o", str(saved)).exit_code == 0
    pins = tmp_path / "pins.json"
    pins.write_text(json.dumps(FOUR), encoding="utf-8")
    out = tmp_path / "saved.html"
    result = _run(saved, "--format", "html", "--pinned-inputs", str(pins), "-o", str(out))
    assert result.exit_code == 0, result.output
    assert ACTION_FOUR_STATUSES in out.read_text(encoding="utf-8")


def test_the_command_refuses_a_pins_file_that_is_not_json(tmp_path):
    pins = tmp_path / "pins.json"
    pins.write_text("not json", encoding="utf-8")
    result = _run(example(tmp_path), "--format", "html", "--pinned-inputs", str(pins))
    assert result.exit_code != 0
