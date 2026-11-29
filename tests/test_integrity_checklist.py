"""Evaluator rows read as a checklist: Passed, Failed, Not checked and Setting (#166).

A row is a state, a short label and one line of detail. A descriptor that sends
its rows (``facts``) is shown as sent. Until evaluators send them, a Run
Integrity result is read from the sentences it stores today, and nothing is
added to those sentences. Failed rows come first, a group with no rows has no
heading, and the state is always in words as well as shape and colour.
"""

import copy
import json
import re
from pathlib import Path

import pytest

from livingproof_capability_report import core, html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_evaluator_cards import _chromium

HERE = Path(__file__).parent
REAL_G1 = (
    HERE / "fixtures/site-real-g1/46122371783/unitree-g1-stock-mujoco-hallway/stock/report.json"
)
FAILED = json.loads((HERE / "fixtures/integrity/failed.json").read_text(encoding="utf-8"))

ROWS = [
    {"state": "passed", "label": "Every trial has its data", "detail": "1 of 1 planned trials."},
    {"state": "setting", "label": "Longest allowed gap", "detail": "0.05 s"},
    {"state": "failed", "label": "Trials ended for allowed reasons", "detail": "Trial 1 broke."},
    {"state": "not_checked", "label": "Verifier", "detail": "The run did not record it."},
    {"state": "setting", "label": "Channels", "detail": "/base_pose", "default": True},
    {"state": "passed", "label": "Set-up matches the lock", "detail": "Runner and world match."},
]

# The real G1 run as structured rows (agreed with Cody): 5 Passed, 2 Not checked, 3 Setting.
G1_ROWS = [
    {"state": "passed", "label": "Trial evidence is complete", "detail": "1 of 1 planned trials."},
    {
        "state": "passed",
        "label": "Runner, world and settings match the lock",
        "detail": "Runner, world and configuration match the lock.",
    },
    {"state": "passed", "label": "Trials match the plan", "detail": "All three say 1 trial."},
    {
        "state": "passed",
        "label": "Trials ended for allowed reasons",
        "detail": "Every trial that ended on its own stopped for a reason the plan allows.",
    },
    {
        "state": "passed",
        "label": "Recordings are usable",
        "detail": "Every recording opens, matches media.json, and has no gap longer than 0.05 s.",
    },
    {
        "state": "not_checked",
        "label": "Spec files",
        "detail": "The run did not record which spec files it used.",
    },
    {
        "state": "not_checked",
        "label": "Verifier",
        "detail": "The run did not record which verifier it used.",
    },
    {
        "state": "setting",
        "label": "Stop reasons allowed",
        "detail": "The default list. simulation-broken is never allowed.",
        "default": True,
    },
    {
        "state": "setting",
        "label": "Channels every recording needs",
        "detail": "/base_pose, /joint_states",
        "default": True,
    },
    {"state": "setting", "label": "Longest gap allowed", "detail": "0.05 s"},
]


def _real_g1():
    return json.loads(REAL_G1.read_text(encoding="utf-8"))


def _real_integrity():
    stored = _real_g1()["source_bundle"]["assessment"]["integrity_results"]
    return copy.deepcopy(stored["livingproof-run-integrity"])


def _with_rows(rows):
    document = _real_integrity()
    document["descriptor"]["facts"] = copy.deepcopy(rows)
    return document


def _failing_document():
    """The real result with two checks failed, each with the finding it stored."""
    document = _real_integrity()
    document["integrity"]["run"].update(test_system_status="ERROR", success=False, percentage=0.0)
    found = {
        "termination": "Trial 1 stopped with simulation-broken, which is never allowed.",
        "recording": "Trial 1's recording has no messages on the required channel /joint_states.",
    }
    for check in document["integrity"]["checks"]:
        if check["id"] in found:
            check.update(success=False, percentage=0.0)
            check["findings"] = [{"summary": found[check["id"]], "trial_id": "trial-01"}]
    document["descriptor"]["details_copy"] = (
        "Every planned trial has its observation file. "
        "Matched the verification lock: runner, world, configuration. "
        "The plan, the trials and the lock agree on the trial count. "
        + found["termination"]
        + " "
        + found["recording"]
        + " Not checked: specs, verifier."
    )
    return document


def _items(panel):
    """``[(state class, sr word, label, tag, detail)]`` for every checklist row."""
    found = re.findall(
        r"<li class='eval-check is-([a-z-]+)'>.*?<span class='visually-hidden'>([^<]*)</span>"
        r"(.*?)(?:<span class='eval-check-tag' aria-hidden='true'>([^<]*)</span>)?"
        r"(?:<span class='eval-check-trial'>[^<]*</span>)?</p>"
        r"(?:<p class='eval-check-detail'>(.*?)</p>)?</div></li>",
        panel,
    )
    return [(a, b, c, d, e) for a, b, c, d, e in found]


def _headings(panel):
    return re.findall(r"<h5 class='eval-group'>(.*?)</h5>", panel)


def test_the_stored_sentences_become_a_checklist_with_the_words_before_each_label():
    panel = _panel(resolve_one(_real_integrity()))
    items = _items(panel)
    assert [i[0] for i in items] == ["passed"] * 5 + ["not-checked"] * 2 + ["setting"] * 2
    assert [i[1] for i in items] == ["Passed: "] * 5 + ["Not checked: "] * 2 + ["Setting: "] * 2
    assert items[0][2] == "Every planned trial has its observation file"
    assert items[5][2:] == ("specs", "Not checked", "Not recorded by the run.")
    assert items[7][2] == "Stop reasons"
    assert items[7][4].startswith("The default allowed list, which excludes simulation-broken")
    assert _headings(panel) == ["Checks", "Not checked", "Settings used"]


def test_the_checklist_replaces_the_paragraph_and_adds_no_words_of_its_own():
    panel = _panel(resolve_one(_real_integrity()))
    assert "<p class='more'>Every planned trial" not in panel
    visible = re.sub(r"<[^>]+>", " ", panel)
    document = _real_integrity()
    for sentence in re.split(r"(?<=\.)\s", document["descriptor"]["details_copy"]):
        if sentence.startswith("Not checked:"):
            continue
        assert sentence.rstrip(".").split(":")[0][:30] in visible
    # The reason is the stored code in words, and nothing else was invented.
    assert "Not recorded by the run." in panel
    assert panel.count("Default") == 0


def test_it_is_a_real_list_and_the_icons_are_hidden_from_screen_readers():
    panel = _panel(resolve_one(_real_integrity()))
    assert panel.count("<ul class='eval-checks'>") == 3
    assert panel.count("<li class='eval-check ") == 9
    for icon in re.findall(r"<span class='eval-check-icon'([^>]*)>", panel):
        assert icon == " aria-hidden='true'"
    # The visible tag repeats the spoken word, so a reader hears it once.
    assert panel.count("<span class='eval-check-tag' aria-hidden='true'>Not checked</span>") == 2


def test_the_four_states_use_four_different_shapes():
    panel = _panel(resolve_one(_with_rows(ROWS)))
    shapes = {}
    for klass, svg in re.findall(
        r"<li class='eval-check is-([a-z-]+)'><span class='eval-check-icon' aria-hidden='true'>"
        r"(<svg.*?</svg>)",
        panel,
    ):
        shapes.setdefault(klass, set()).add(svg)
    assert set(shapes) == {"passed", "failed", "not-checked", "setting"}
    assert all(len(group) == 1 for group in shapes.values())
    assert len({next(iter(group)) for group in shapes.values()}) == 4


def test_structured_rows_are_shown_as_sent_with_failed_rows_first_in_checks():
    panel = _panel(resolve_one(_with_rows(ROWS)))
    items = _items(panel)
    assert [(i[0], i[2]) for i in items] == [
        ("failed", "Trials ended for allowed reasons"),
        ("passed", "Every trial has its data"),
        ("passed", "Set-up matches the lock"),
        ("not-checked", "Verifier"),
        ("setting", "Longest allowed gap"),
        ("setting", "Channels"),
    ]
    assert [i[1] for i in items] == [
        "Failed: ",
        "Passed: ",
        "Passed: ",
        "Not checked: ",
        "Setting: ",
        "Setting: ",
    ]
    assert items[0][3] == "Failed" and items[0][4] == "Trial 1 broke."
    assert items[3][3:] == ("Not checked", "The run did not record it.")
    assert _headings(panel) == ["Checks", "Not checked", "Settings used"]


def test_the_real_g1_rows_show_five_passed_two_not_checked_and_three_settings():
    panel = _panel(resolve_one(_with_rows(G1_ROWS)))
    items = _items(panel)
    assert [i[0] for i in items] == ["passed"] * 5 + ["not-checked"] * 2 + ["setting"] * 3
    assert [i[2] for i in items[:5]] == [
        "Trial evidence is complete",
        "Runner, world and settings match the lock",
        "Trials match the plan",
        "Trials ended for allowed reasons",
        "Recordings are usable",
    ]
    assert [i[2] for i in items[5:7]] == ["Spec files", "Verifier"]
    assert [i[2] for i in items[7:]] == [
        "Stop reasons allowed",
        "Channels every recording needs",
        "Longest gap allowed",
    ]
    # Default is a word in a pill, on the two rows that took the default, and not on the third.
    pills = re.findall(r"<span class='eval-check-pill'>([^<]*)</span>", panel)
    assert pills == ["Default", "Default"]
    assert "0.05 s</p>" in panel and "0.05 s<span" not in panel


def test_rows_replace_the_sentence_and_a_default_pill_only_follows_the_row_flag():
    panel = _panel(resolve_one(_with_rows(ROWS)))
    assert "Every planned trial has its observation file" not in panel
    assert "Stop reasons" not in panel
    assert panel.count("<span class='eval-check-pill'>Default</span>") == 1
    assert "/base_pose<span class='eval-check-pill'>Default</span>" in panel


def test_a_group_with_no_rows_has_no_heading():
    only_checks = _panel(resolve_one(_with_rows(ROWS[:1])))
    assert _headings(only_checks) == ["Checks"]
    only_settings = _panel(resolve_one(_with_rows(ROWS[1:2])))
    assert _headings(only_settings) == ["Settings used"]
    none_not_checked = _real_integrity()
    none_not_checked["descriptor"]["details_copy"] = "Every planned trial has its file."
    none_not_checked["descriptor"]["success_copy"] = ""
    panel = _panel(resolve_one(none_not_checked))
    assert _headings(panel) == ["Checks"]


def test_a_state_the_report_does_not_know_is_a_setting_never_a_pass():
    rows = [
        {"state": "wonderful", "label": "Odd", "detail": "x"},
        {"state": "info", "label": "Quiet", "detail": "y"},
        {"state": "pass", "label": "Fine", "detail": "z"},
        {"label": "No state", "detail": "w"},
        {"state": "passed", "label": "   ", "detail": "no label, skipped"},
    ]
    items = _items(_panel(resolve_one(_with_rows(rows))))
    assert [(i[0], i[2]) for i in items] == [
        ("passed", "Fine"),
        ("setting", "Odd"),
        ("setting", "Quiet"),
        ("setting", "No state"),
    ]


def test_every_row_value_is_escaped():
    rows = [{"state": "failed", "label": "<b>x</b>", "detail": "<img src=x onerror=1>"}]
    panel = _panel(resolve_one(_with_rows(rows)))
    assert "&lt;b&gt;x&lt;/b&gt;" in panel and "&lt;img src=x onerror=1&gt;" in panel
    assert "<b>" not in panel and "<img" not in panel


def test_a_failing_run_lists_its_findings_first_and_never_claims_the_other_sentences_passed():
    panel = _panel(resolve_one(_failing_document()))
    items = _items(panel)
    assert [i[0] for i in items] == ["failed", "failed", "not-checked", "not-checked"]
    assert items[0][1] == "Failed: " and items[0][3] == "Failed"
    assert items[0][2].startswith("Trial 1 stopped with simulation-broken")
    assert "Passed: " not in panel
    # The sentences it can't attribute stay as the paragraph that was there before.
    assert "<p class='more'>Every planned trial has its observation file." in panel
    assert panel.count("Trial 1 stopped with simulation-broken") == 1
    assert "<span class='eval-check-trial'>Trial 1</span>" in panel


def test_a_stored_v1_failure_is_one_failed_row_with_its_trial_and_no_pass():
    panel = _panel(resolve_one(copy.deepcopy(FAILED)))
    items = _items(panel)
    assert [(i[0], i[1], i[2]) for i in items] == [
        ("failed", "Failed: ", "Planned trial trial-01 has no trial evidence.")
    ]
    assert "<span class='eval-check-trial'>Trial 1</span>" in panel
    assert "Passed: " not in panel


def test_an_inconclusive_run_and_a_result_with_no_integrity_keep_the_paragraph():
    document = _real_integrity()
    document["integrity"]["run"]["test_system_status"] = "INCONCLUSIVE"
    panel = _panel(resolve_one(document))
    assert "eval-checklist" not in panel
    assert "<p class='more'>Every planned trial" in panel
    plain = _real_integrity()
    del plain["integrity"]
    panel = _panel(resolve_one(plain))
    assert "eval-checklist" not in panel
    assert "<p class='more'>Every planned trial" in panel


def test_no_commit_id_or_time_is_added_by_the_checklist():
    panel = _panel(resolve_one(_with_rows(ROWS)))
    block = panel[
        panel.index("<div class='eval-checklist'>") : panel.index("<dl class='eval-details'>")
    ]
    text = re.sub(r"<[^>]+>", " ", block)
    assert not re.search(r"\b[0-9a-f]{12,40}\b", text)
    assert "<time" not in block


def test_the_checklist_style_uses_theme_tokens_and_nothing_that_print_would_dark():
    css = html_theme.stylesheet()
    start = css.index("/* Evaluator checklist (#166)")
    block = css[start : css.index("/* One labelled row of facts", start)]
    assert (
        ".eval-check.is-failed {" in block
        and "border-left: 3px solid var(--chip-fail-fg);" in block
    )
    assert "var(--chip-pass-bg)" in block and "var(--chip-muted-bg)" in block
    rules = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    assert not re.search(r":[^;]*(#[0-9a-fA-F]{3,8}\b|rgb\()", rules), (
        "colours come from theme tokens"
    )
    # --border-strong has no light value in the print block, so a dark page would keep its dark one.
    assert "--border-strong" not in block


def _fixture_reports():
    passing = _real_g1()
    failing = _real_g1()
    stored = failing["source_bundle"]["assessment"]["integrity_results"]
    stored["livingproof-run-integrity"] = _failing_document()
    failing["source_bundle_sha256"] = core.digest(failing["source_bundle"])
    rows = _real_g1()
    rows["source_bundle"]["assessment"]["integrity_results"]["livingproof-run-integrity"] = (
        _with_rows(G1_ROWS)
    )
    rows["source_bundle_sha256"] = core.digest(rows["source_bundle"])
    mixed = _real_g1()
    mixed["source_bundle"]["assessment"]["integrity_results"]["livingproof-run-integrity"] = (
        _with_rows(ROWS)
    )
    mixed["source_bundle_sha256"] = core.digest(mixed["source_bundle"])
    return (("pass", passing), ("fail", failing), ("rows", rows), ("mixed", mixed))


_MEASURE = """() => {
  const lum = c => {
    const unit = c.startsWith('color(') ? 1 : 255;
    const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(v => {
      v = v / unit;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (a, b) => {
    const [x, y] = [lum(a), lum(b)];
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  };
  const solid = el => {
    for (let n = el; n; n = n.parentElement) {
      const c = getComputedStyle(n).backgroundColor;
      if (c && !/rgba?\\(.*, 0\\)$/.test(c) && c !== 'transparent') return c;
    }
    return 'rgb(255, 255, 255)';
  };
  const list = document.querySelector('.eval-checklist');
  const panel = list.closest('.eval-panel');
  const text = [], icons = [], tags = [];
  list.querySelectorAll('.eval-check').forEach(li => {
    const bg = solid(li);
    li.querySelectorAll('.eval-check-title, .eval-check-detail').forEach(p => {
      const sr = p.querySelector('.visually-hidden');
      if (sr) sr.remove();
      text.push(ratio(getComputedStyle(p).color, bg));
    });
    const icon = li.querySelector('.eval-check-icon');
    const ib = getComputedStyle(icon).backgroundColor;
    icons.push(ratio(getComputedStyle(icon).color, ib));
    li.querySelectorAll('.eval-check-tag, .eval-check-trial, .eval-check-pill').forEach(t => {
      tags.push(ratio(getComputedStyle(t).color, getComputedStyle(t).backgroundColor));
    });
  });
  const vw = document.documentElement.clientWidth;
  const over = [...list.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > vw + 0.5);
  return {
    rows: list.querySelectorAll('.eval-check').length,
    scroll: panel.scrollWidth - panel.clientWidth,
    over: over.length,
    text: Math.min(...text),
    icon: Math.min(...icons),
    tag: tags.length ? Math.min(...tags) : 99,
  };
}"""


@pytest.mark.parametrize("width", [320, 390, 721, 1280])
def test_in_a_browser_the_checklist_fits_and_reads_at_aa_in_light_dark_and_print(tmp_path, width):
    manager, browser = _chromium()
    try:
        for state, report in _fixture_reports():
            path = tmp_path / f"{state}.html"
            path.write_text(core.render(report, "html"), encoding="utf-8")
            for scheme in ("light", "dark"):
                page = browser.new_page(
                    viewport={"width": width, "height": 900}, color_scheme=scheme
                )
                page.goto(path.as_uri())
                page.evaluate(
                    "document.getElementById('evaluator-livingproof-run-integrity').open = true"
                )
                found = page.evaluate(_MEASURE)
                where = (state, scheme, width, found)
                assert found["rows"] >= 4, where
                assert found["scroll"] <= 0 and found["over"] == 0, where
                assert found["text"] >= 4.5, where
                assert found["tag"] >= 4.5, where
                assert found["icon"] >= 3, where
                page.close()
            # Print stays light, even when the page was set to dark.
            page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme="dark")
            page.goto(path.as_uri())
            page.evaluate(
                "document.getElementById('evaluator-livingproof-run-integrity').open = true"
            )
            page.emulate_media(media="print")
            found = page.evaluate(_MEASURE)
            assert found["text"] >= 4.5 and found["tag"] >= 4.5, (state, "print", found)
            lightness = page.evaluate(
                "() => getComputedStyle(document.querySelector('.eval-check-title')).color"
            )
            assert [int(v) for v in re.findall(r"\d+", lightness)[:3]] < [128, 128, 128], lightness
            page.close()
    finally:
        browser.close()
        manager.stop()
