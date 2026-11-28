"""Recheck of #145 at 92a156b: what the composed-panel check and the checksum helper leave open.

- A listed run is meant to be checked like `validate_viewer_page`. For where the panel sits in
  the page, `site` and `validate_viewer_page` give the same verdict on every variant below.
- The fragment values (sha256, run, configuration, trial) are only checked for shape, so a
  well-formed value that does not belong to the run's report is accepted although
  `validate_viewer_page` refuses it. These are strict xfails: they start to fail loudly
  (XPASS) once `site` binds the values to the run's report.
- The fragment shape is exact: digest length and case, empty or odd values, the trial number,
  the recording file name, whitespace and entity forms are all refused.
- `shell_after_removing_viewer`, which `site` now calls, gets direct tests.
- `write_published_checksums`: a dangling or directory SHA256SUMS is refused, a failed rename
  keeps the old file and leaves no temporary file, and the file keeps the mode a plain write
  would give it (the temporary file is created 0600 and renamed over it; strict xfail).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat

import pytest

from livingproof_capability_report.evaluators import _panel, advisory_views
from livingproof_capability_report.trusted_viewer import TrustedViewer
from livingproof_capability_report.viewer_page import validate_viewer_page

from test_site_validated_viewer_runs import RUN, VIEWER, _history, _next, _site
from test_site_validated_viewer_runs_gaps import _frame, _rewrite, _swap
from livingproof_capability_report.viewer_page import shell_after_removing_viewer


def _panels(reports):
    page = (reports / RUN / "index.html").read_text(encoding="utf-8")
    report = json.loads((reports / RUN / "report.json").read_bytes())
    frame = _frame(page)
    for view in advisory_views(report):
        decorated = _panel(dict(view, trusted_viewer_html=frame), show_time=False)
        if decorated in page:
            return frame, _panel(view, show_time=False), decorated
    raise AssertionError("the fixture page holds no decorated panel")


def _validate_viewer_page_accepts(reports) -> bool:
    run = reports / RUN
    pin = TrustedViewer(
        "livingproof-health",
        "1.2.0",
        "Living Proof Labs",
        "trusted-viewer/viewer.html",
        hashlib.sha256(VIEWER).hexdigest(),
        "livingproof-evaluator-health/1",
    )
    try:
        validate_viewer_page(
            (run / "index.html").read_text(encoding="utf-8"),
            json.loads((run / "report.json").read_bytes()),
            trusted_viewers=[pin],
            asset_root=run,
            validate_shell=lambda value: _site().checked_report_html(value, "restored shell"),
        )
    except (ValueError, _site().SiteError):
        return False
    return True


def _site_accepts(tmp_path, reports) -> bool:
    try:
        _next(tmp_path, reports, validated_viewer_runs=[RUN])
    except _site().SiteError:
        return False
    return True


# Each variant rewrites the page from (page, frame, original panel, decorated panel).
POSITIONS = {
    "as composed": lambda page, f, o, d: page,
    "in a div": lambda page, f, o, d: page.replace(d, f"<div>{d}</div>", 1),
    "in a details": lambda page, f, o, d: page.replace(d, f"<details>{d}</details>", 1),
    "in a link": lambda page, f, o, d: page.replace(d, f"<a href='x'>{d}</a>", 1),
    "in a table": lambda page, f, o, d: page.replace(d, f"<table>{d}</table>", 1),
    "in a textarea": lambda page, f, o, d: page.replace(d, f"<textarea>{d}</textarea>", 1),
    "in a template": lambda page, f, o, d: page.replace(d, f"<template>{d}</template>", 1),
    "in a noscript": lambda page, f, o, d: page.replace(d, f"<noscript>{d}</noscript>", 1),
    "in a title": lambda page, f, o, d: page.replace(d, f"<title>{d}</title>", 1),
    "in a style": lambda page, f, o, d: page.replace(d, f"<style>{d}</style>", 1),
    "in a select": lambda page, f, o, d: page.replace(d, f"<select>{d}</select>", 1),
    "in a button": lambda page, f, o, d: page.replace(d, f"<button>{d}</button>", 1),
    "in a comment": lambda page, f, o, d: page.replace(d, f"<!--{d}-->", 1),
    "in an unknown script": lambda page, f, o, d: page.replace(d, f"<script>{d}</script>", 1),
    "in an attribute value": lambda page, f, o, d: page.replace(d, f'<div title="{d}">', 1),
    "in a start tag": lambda page, f, o, d: page.replace(d, f"<a {d}>", 1),
    "before the doctype": lambda page, f, o, d: d + page.replace(d, o, 1),
    "after the closing html": lambda page, f, o, d: page.replace(d, o, 1) + d,
    "in the head": lambda page, f, o, d: page.replace(d, o, 1).replace("</head>", d + "</head>", 1),
    "frame outside the panel": lambda page, f, o, d: page.replace(d, o, 1).replace(
        "</body>", f + "</body>", 1
    ),
    "panel duplicated, both decorated": lambda page, f, o, d: page.replace(d, d + d, 1),
    "panel duplicated, one original": lambda page, f, o, d: page.replace(d, d + o, 1),
    "panel nested in another panel": lambda page, f, o, d: page.replace(
        d, f"<div class='eval-panel'>{d}</div>", 1
    ),
    "text after the panel": lambda page, f, o, d: page.replace(d, d + "<p>x</p>", 1),
    "panel text changed": lambda page, f, o, d: page.replace(
        d, d.replace("Health", "Healthy", 1), 1
    ),
    "no frame, plain panel": lambda page, f, o, d: page.replace(d, o, 1),
}


@pytest.mark.parametrize("variant", sorted(POSITIONS))
def test_a_listed_run_gets_the_verdict_validate_viewer_page_gives_for_the_panel_position(
    tmp_path, variant
):
    reports = _history(tmp_path)
    frame, original, decorated = _panels(reports)
    _rewrite(reports, lambda page: POSITIONS[variant](page, frame, original, decorated))
    assert _site_accepts(tmp_path, reports) == _validate_viewer_page_accepts(reports)


# --- fragment values: the shape is checked, the value is not bound to the run's report -----

VALUE_FAULTS = {
    "another sha256": _swap("sha256=ca250997", "sha256=00000000"),
    "another run": _swap("&amp;run=walk-hallway", "&amp;run=other-hallway"),
    "run is %2e%2e": _swap(
        "&amp;run=walk-hallway-unitree-g1-stock-20261128T074332Z", "&amp;run=%2e%2e"
    ),
    "run holds %00": _swap("&amp;run=walk-hallway", "&amp;run=walk%00hallway"),
    "another configuration": _swap("&amp;configuration=stock", "&amp;configuration=other"),
    "another trial": _swap("&amp;trial=1", "&amp;trial=2"),
    "a huge trial": _swap("&amp;trial=1", "&amp;trial=" + "9" * 40),
}


@pytest.mark.xfail(
    strict=True,
    reason="site checks the shape of the fragment values, not that they belong to the report",
)
@pytest.mark.parametrize("fault", sorted(VALUE_FAULTS))
def test_the_fragment_values_must_belong_to_the_runs_report(tmp_path, fault):
    reports = _history(tmp_path)
    page = (reports / RUN / "index.html").read_text(encoding="utf-8")
    frame = _frame(page)
    new = VALUE_FAULTS[fault](frame)
    _rewrite(reports, lambda text: text.replace(frame, new, 1))
    # the premise: validate_viewer_page, with the caller's pins and the run's assets, refuses it
    assert not _validate_viewer_page_accepts(reports)
    with pytest.raises(_site().SiteError):
        _next(tmp_path, reports, validated_viewer_runs=[RUN])


# --- write_published_checksums -------------------------------------------------------------


def _folder(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / "a.txt").write_text("a", encoding="utf-8")
    return folder


def test_a_dangling_symlinked_SHA256SUMS_is_refused_and_nothing_is_created(tmp_path):
    folder = _folder(tmp_path)
    (folder / "SHA256SUMS").symlink_to(tmp_path / "not-there")
    with pytest.raises(_site().SiteError, match="symlink"):
        _site().write_published_checksums(folder)
    assert not (tmp_path / "not-there").exists()
    assert sorted(p.name for p in folder.iterdir()) == ["SHA256SUMS", "a.txt"]


def test_a_SHA256SUMS_that_is_a_folder_is_refused(tmp_path):
    folder = _folder(tmp_path)
    (folder / "SHA256SUMS").mkdir()
    with pytest.raises(_site().SiteError, match="not a regular file"):
        _site().write_published_checksums(folder)


def test_a_failed_rename_keeps_the_old_SHA256SUMS_and_leaves_no_temporary(tmp_path, monkeypatch):
    folder = _folder(tmp_path)
    (folder / "SHA256SUMS").write_text("old\n", encoding="utf-8")

    def refuse(self, target):
        raise OSError("rename refused")

    monkeypatch.setattr(type(folder), "replace", refuse)
    with pytest.raises(OSError, match="rename refused"):
        _site().write_published_checksums(folder)
    monkeypatch.undo()
    assert (folder / "SHA256SUMS").read_text(encoding="utf-8") == "old\n"
    assert sorted(p.name for p in folder.iterdir()) == ["SHA256SUMS", "a.txt"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads unreadable files")
def test_an_unreadable_file_keeps_the_old_SHA256SUMS_and_leaves_no_temporary(tmp_path):
    folder = _folder(tmp_path)
    (folder / "SHA256SUMS").write_text("old\n", encoding="utf-8")
    (folder / "a.txt").chmod(0)
    try:
        with pytest.raises(PermissionError):
            _site().write_published_checksums(folder)
    finally:
        (folder / "a.txt").chmod(0o644)
    assert (folder / "SHA256SUMS").read_text(encoding="utf-8") == "old\n"
    assert sorted(p.name for p in folder.iterdir()) == ["SHA256SUMS", "a.txt"]


@pytest.mark.xfail(
    strict=True, reason="the temporary file is created 0600, so the renamed file keeps 0600"
)
def test_SHA256SUMS_keeps_the_mode_a_plain_file_gets(tmp_path):
    folder = _folder(tmp_path)
    plain = folder / "plain"
    plain.write_text("x", encoding="utf-8")
    _site().write_published_checksums(folder)
    assert stat.S_IMODE((folder / "SHA256SUMS").stat().st_mode) == stat.S_IMODE(
        plain.stat().st_mode
    )


def test_write_published_checksums_on_an_empty_folder_writes_an_empty_file(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    _site().write_published_checksums(folder)
    assert (folder / "SHA256SUMS").read_bytes() == b""
    assert [p.name for p in folder.iterdir()] == ["SHA256SUMS"]


def test_the_temporary_file_is_made_in_the_folder_so_the_rename_stays_atomic(tmp_path, monkeypatch):
    import tempfile

    folder = _folder(tmp_path)
    seen = []
    real = tempfile.mkstemp

    def record(*args, **kwargs):
        seen.append(kwargs.get("dir"))
        return real(*args, **kwargs)

    monkeypatch.setattr(tempfile, "mkstemp", record)
    _site().write_published_checksums(folder)
    assert seen == [folder]


# --- the shape of the fragment, value by value ----------------------------------------------

SHAPE_FAULTS = {}


def _swap_fragment(old: str, new: str):
    def change(frame: str) -> str:
        assert old in frame
        return frame.replace(old, new, 1)

    return change


def _digest_of(frame: str) -> str:
    return frame.split("&amp;sha256=")[1].split("&amp;")[0]


SHAPE_FAULTS.update(
    {
        "recording name with another character for the dot": _swap_fragment(
            "data%2Frecording.json", "data%2Frecordingxjson"
        ),
        "digest one short": lambda frame: frame.replace(_digest_of(frame), _digest_of(frame)[:-1]),
        "digest one long": lambda frame: frame.replace(_digest_of(frame), _digest_of(frame) + "a"),
        "digest empty": lambda frame: frame.replace(_digest_of(frame), ""),
        "digest upper case": lambda frame: frame.replace(
            _digest_of(frame), _digest_of(frame).upper()
        ),
        "digest not hex": lambda frame: frame.replace(_digest_of(frame), "g" * 64),
        "run empty": _swap_fragment(
            "&amp;run=walk-hallway-unitree-g1-stock-20261128T074332Z", "&amp;run="
        ),
        "run with a plus": _swap_fragment("&amp;run=walk-hallway", "&amp;run=walk+hallway"),
        "run with a space": _swap_fragment("&amp;run=walk-hallway", "&amp;run=walk hallway"),
        "run with a slash": _swap_fragment("&amp;run=walk-hallway", "&amp;run=walk/hallway"),
        "run with a unicode letter": _swap_fragment("&amp;run=walk", "&amp;run=w\u0430lk"),
        "run with a quote": _swap_fragment("&amp;run=walk-hallway", "&amp;run=walk'hallway"),
        "configuration empty": _swap_fragment("&amp;configuration=stock", "&amp;configuration="),
        "configuration with a plus": _swap_fragment(
            "&amp;configuration=stock", "&amp;configuration=st+ock"
        ),
        "configuration with a unicode letter": _swap_fragment(
            "&amp;configuration=stock", "&amp;configuration=st\u043eck"
        ),
        "trial zero": _swap_fragment("&amp;trial=1", "&amp;trial=0"),
        "trial leading zero": _swap_fragment("&amp;trial=1", "&amp;trial=01"),
        "trial negative": _swap_fragment("&amp;trial=1", "&amp;trial=-1"),
        "trial decimal": _swap_fragment("&amp;trial=1", "&amp;trial=1.0"),
        "trial empty": _swap_fragment("&amp;trial=1", "&amp;trial="),
        "trial letters": _swap_fragment("&amp;trial=1", "&amp;trial=1a"),
        "trial arabic-indic digit": _swap_fragment("&amp;trial=1", "&amp;trial=\u0661"),
        "trial fullwidth digit": _swap_fragment("&amp;trial=1", "&amp;trial=\uff11"),
        "trailing space": _swap_fragment("&amp;trial=1", "&amp;trial=1 "),
        "trailing tab": _swap_fragment("&amp;trial=1", "&amp;trial=1\t"),
        "trailing newline": _swap_fragment("&amp;trial=1", "&amp;trial=1\n"),
        "space before the hash": _swap_fragment("viewer.html#", "viewer.html #"),
        "entity amp twice": _swap_fragment("&amp;sha256=", "&amp;amp;sha256="),
        "numeric entity for the ampersand": _swap_fragment("&amp;sha256=", "&#38;sha256="),
        "second hash": _swap_fragment("viewer.html#", "viewer.html##"),
    }
)


@pytest.mark.parametrize("fault", sorted(SHAPE_FAULTS))
def test_the_fragment_shape_is_exact(tmp_path, fault):
    reports = _history(tmp_path)
    frame = _frame((reports / RUN / "index.html").read_text(encoding="utf-8"))
    _rewrite(reports, lambda text: text.replace(frame, SHAPE_FAULTS[fault](frame), 1))
    with pytest.raises(_site().SiteError):
        _next(tmp_path, reports, validated_viewer_runs=[RUN])


# --- shell_after_removing_viewer, directly --------------------------------------------------


def _unit(tmp_path):
    reports = _history(tmp_path)
    page = (reports / RUN / "index.html").read_text(encoding="utf-8")
    report = json.loads((reports / RUN / "report.json").read_bytes())
    frame, original, decorated = _panels(reports)
    return page, report, frame, original, decorated


def test_shell_after_removing_viewer_puts_the_original_panel_back_in_place(tmp_path):
    page, report, frame, original, decorated = _unit(tmp_path)
    assert shell_after_removing_viewer(page, report, frame) == page.replace(decorated, original, 1)


@pytest.mark.parametrize(
    "change",
    {
        "frame outside the panel": lambda page, f, o, d: page.replace(d, o, 1).replace(
            "</body>", f + "</body>", 1
        ),
        "panel twice": lambda page, f, o, d: page.replace(d, d + d, 1),
        "no frame": lambda page, f, o, d: page.replace(d, o, 1),
    }.items(),
    ids=lambda item: item[0],
)
def test_shell_after_removing_viewer_refuses_a_frame_that_is_not_the_one_panel(tmp_path, change):
    page, report, frame, original, decorated = _unit(tmp_path)
    with pytest.raises(ValueError):
        shell_after_removing_viewer(change[1](page, frame, original, decorated), report, frame)


@pytest.mark.parametrize("page,frame", [(None, "x"), ("x", None), ("x", ""), (b"x", "x")])
def test_shell_after_removing_viewer_needs_a_page_and_a_frame(tmp_path, page, frame):
    _, report, *_ = _unit(tmp_path)
    with pytest.raises(ValueError, match="page and the composed viewer frame"):
        shell_after_removing_viewer(page, report, frame)
