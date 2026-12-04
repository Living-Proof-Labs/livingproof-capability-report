"""Checklist follow-up (#179): one hidden-text class for the state words."""

from __future__ import annotations

import re

from livingproof_capability_report import html_theme
from livingproof_capability_report.evaluators import _panel, resolve_one
from test_integrity_checklist import ROWS, _with_rows


def test_checklist_state_words_use_visually_hidden_and_eval_sr_is_gone():
    panel = _panel(resolve_one(_with_rows(ROWS)))
    assert "<span class='visually-hidden'>Passed: </span>" in panel
    assert "eval-sr" not in panel
    css = html_theme.stylesheet()
    # Comments are not a class. The rule itself must be gone.
    stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    assert ".eval-sr" not in stripped
    assert ".visually-hidden {" in css
