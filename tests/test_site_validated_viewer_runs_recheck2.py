"""Recheck of #145 at e819e5e: what the report binding and the checksum cleanup leave open.

- The recording the report cites is a published file beside report.json. `site` refuses it
  as a symlink or a folder, and a report.json that is not a usable report is a refusal,
  not a crash. For these, `site` and `validate_viewer_page` give the same verdict.
- `shell_after_removing_viewer(bound=...)` takes the panel of the evaluator whose bound frame
  is the one given, and no other.
- The stale-temporary cleanup in `write_published_checksums` removes what `mkstemp` makes
  and leaves a file a user named differently, a folder, and anything below the top folder.
  A symlink with that name is removed as a link; its target is never touched. (Strict xfail:
  a file named `.SHA256SUMS.<letters>.tmp` by hand is removed too.)
- The mode of a new `SHA256SUMS` is what a plain file gets under the umask, whichever
  umask is set, and the umask is left as it was.
- `site` reads the text files under a listed run's `trusted-viewer/` for the wording scan
  that covers every published file, so a viewer holding "artifact" refuses the build. It
  does not judge them otherwise.
"""

from __future__ import annotations

import json
import os
import stat

import pytest

from livingproof_capability_report.viewer_page import shell_after_removing_viewer

from test_site_validated_viewer_runs import RUN, _history, _next, _site
from test_site_validated_viewer_runs_recheck import _panels, _validate_viewer_page_accepts


def _site_accepts(tmp_path, reports) -> bool:
    try:
        _next(tmp_path, reports, validated_viewer_runs=[RUN])
    except _site().SiteError:
        return False
    return True


def _edit_report(reports, change):
    path = reports / RUN / "report.json"
    report = json.loads(path.read_bytes())
    change(report)
    path.write_text(json.dumps(report), encoding="utf-8")
    _site().write_published_checksums(reports / RUN)


def _advisory(report):
    return next(iter(report["source_bundle"]["assessment"]["advisory_results"].values()))


# --- the cited recording and report.json -----------------------------------------------------


def _symlink_recording(reports):
    run = reports / RUN
    real = reports.parent / "outside.json"
    real.write_bytes((run / "health.json").read_bytes())
    (run / "health.json").unlink()
    (run / "health.json").symlink_to(real)
    _site().write_published_checksums(run)


def _folder_recording(reports):
    run = reports / RUN
    (run / "health.json").unlink()
    (run / "health.json").mkdir()
    _site().write_published_checksums(run)


def _cite(uri):
    return lambda reports: _edit_report(
        reports, lambda report: _advisory(report)["advisory"]["details_file"].update(uri=uri)
    )


def _trial_two(reports):
    _edit_report(reports, lambda report: _advisory(report)["advisory"]["trials"][0].update(index=2))


def _report_text(text):
    return lambda reports: (
        (reports / RUN / "report.json").write_text(text, encoding="utf-8"),
        _site().write_published_checksums(reports / RUN),
    )


RECORDING_FAULTS = {
    "recording is a symlink with the same bytes": _symlink_recording,
    "recording is a folder": _folder_recording,
    "report cites a parent path": _cite("../health.json"),
    "report cites a nested path": _cite("trusted-viewer/data/recording.json"),
    "report cites an absolute path": _cite("/etc/passwd"),
    "report cites a file that is not there": _cite("x.json"),
    "report cites a trial that is not the frame's": _trial_two,
    "report.json is a list": _report_text("[]"),
    "report.json is an empty object": _report_text("{}"),
    "report.json has no usable bundle": _report_text('{"source_bundle": 1}'),
}


@pytest.mark.parametrize("fault", sorted(RECORDING_FAULTS))
def test_a_listed_run_whose_recording_or_report_does_not_bind_the_frame_is_refused(tmp_path, fault):
    reports = _history(tmp_path)
    RECORDING_FAULTS[fault](reports)
    assert not _site_accepts(tmp_path, reports)


@pytest.mark.parametrize(
    "fault",
    [
        "recording is a symlink with the same bytes",
        "recording is a folder",
        "report cites a parent path",
        "report cites a nested path",
        "report cites a trial that is not the frame's",
    ],
)
def test_site_and_validate_viewer_page_refuse_the_same_recording_faults(tmp_path, fault):
    reports = _history(tmp_path)
    RECORDING_FAULTS[fault](reports)
    assert not _validate_viewer_page_accepts(reports)
    assert not _site_accepts(tmp_path, reports)


@pytest.mark.xfail(
    strict=True, reason="a missing report.json is a FileNotFoundError, not a refusal"
)
def test_a_listed_run_without_a_report_json_is_a_refusal_not_a_crash(tmp_path):
    reports = _history(tmp_path)
    (reports / RUN / "report.json").unlink()
    _site().write_published_checksums(reports / RUN)
    with pytest.raises(_site().SiteError):
        _next(tmp_path, reports, validated_viewer_runs=[RUN])


# --- shell_after_removing_viewer(bound=...) ---------------------------------------------------


def test_shell_after_removing_viewer_takes_only_the_panel_bound_to_the_frame(tmp_path):
    reports = _history(tmp_path)
    page = (reports / RUN / "index.html").read_text(encoding="utf-8")
    report = json.loads((reports / RUN / "report.json").read_bytes())
    frame, original, decorated = _panels(reports)
    identity = next(iter(report["source_bundle"]["assessment"]["advisory_results"]))
    assert shell_after_removing_viewer(
        page, report, frame, bound={identity: frame}
    ) == page.replace(decorated, original, 1)
    for bound in ({identity: frame + "x"}, {"another-evaluator": frame}, {}):
        with pytest.raises(ValueError):
            shell_after_removing_viewer(page, report, frame, bound=bound)


# --- stale temporaries ------------------------------------------------------------------------


def _folder(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / "a.txt").write_text("a", encoding="utf-8")
    return folder


def _listed(folder):
    return [line.split("  ", 1)[1] for line in (folder / "SHA256SUMS").read_text().splitlines()]


def test_a_stale_temporary_symlink_is_removed_as_a_link_and_its_target_is_untouched(tmp_path):
    folder = _folder(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")
    (folder / ".SHA256SUMS.abcd1234.tmp").symlink_to(outside)
    (folder / ".SHA256SUMS.dang1234.tmp").symlink_to(tmp_path / "not-there")
    _site().write_published_checksums(folder)
    assert outside.read_text(encoding="utf-8") == "keep"
    assert sorted(p.name for p in folder.iterdir()) == ["SHA256SUMS", "a.txt"]


def test_the_cleanup_leaves_a_folder_a_nested_file_and_a_differently_named_file(tmp_path):
    folder = _folder(tmp_path)
    (folder / ".SHA256SUMS.dirx1234.tmp").mkdir()
    (folder / ".SHA256SUMS.dirx1234.tmp" / "f").write_text("inside", encoding="utf-8")
    (folder / "sub").mkdir()
    (folder / "sub" / ".SHA256SUMS.abcd1234.tmp").write_text("nested", encoding="utf-8")
    (folder / ".SHA256SUMS.my-notes.tmp").write_text("dash", encoding="utf-8")
    (folder / "SHA256SUMS.abcd1234.tmp").write_text("no dot", encoding="utf-8")
    (folder / ".SHA256SUMS.abcd1234.txt").write_text("other suffix", encoding="utf-8")
    _site().write_published_checksums(folder)
    kept = {p.relative_to(folder).as_posix() for p in folder.rglob("*")}
    assert {
        ".SHA256SUMS.dirx1234.tmp/f",
        "sub/.SHA256SUMS.abcd1234.tmp",
        ".SHA256SUMS.my-notes.tmp",
        "SHA256SUMS.abcd1234.tmp",
        ".SHA256SUMS.abcd1234.txt",
    } <= kept


@pytest.mark.xfail(
    strict=True,
    reason="any .SHA256SUMS.<letters>.tmp is removed, not only the 8 characters mkstemp makes",
)
def test_a_file_a_user_named_like_a_temporary_is_not_removed(tmp_path):
    folder = _folder(tmp_path)
    (folder / ".SHA256SUMS.notes.tmp").write_text("mine", encoding="utf-8")
    _site().write_published_checksums(folder)
    assert (folder / ".SHA256SUMS.notes.tmp").read_text(encoding="utf-8") == "mine"


# --- the mode ----------------------------------------------------------------------------------


@pytest.mark.parametrize("umask", [0o000, 0o002, 0o022, 0o027, 0o077])
def test_a_new_SHA256SUMS_gets_the_mode_a_plain_file_gets_and_the_umask_is_kept(tmp_path, umask):
    folder = _folder(tmp_path)
    old = os.umask(umask)
    try:
        plain = folder / "plain"
        plain.write_text("x", encoding="utf-8")
        _site().write_published_checksums(folder)
        assert os.umask(umask) == umask
    finally:
        os.umask(old)
    assert stat.S_IMODE((folder / "SHA256SUMS").stat().st_mode) == stat.S_IMODE(
        plain.stat().st_mode
    )


@pytest.mark.parametrize("mode", [0o600, 0o640, 0o444, 0o664])
def test_the_mode_of_the_previous_SHA256SUMS_is_kept(tmp_path, mode):
    folder = _folder(tmp_path)
    (folder / "SHA256SUMS").write_text("old\n", encoding="utf-8")
    (folder / "SHA256SUMS").chmod(mode)
    _site().write_published_checksums(folder)
    assert stat.S_IMODE((folder / "SHA256SUMS").stat().st_mode) == mode


# --- the wording scan reads trusted-viewer/ ---------------------------------------------------


@pytest.mark.parametrize(
    "name,body",
    [
        ("viewer.html", "<p>Download the artifact</p>"),
        ("data/recording.json", '{"a": "see https://github.com/x/y/actions/runs/1"}'),
        ("extra.txt", "artifact"),
    ],
)
def test_the_wording_scan_covers_the_text_files_under_trusted_viewer(tmp_path, name, body):
    reports = _history(tmp_path)
    (reports / RUN / "trusted-viewer" / name).write_text(body, encoding="utf-8")
    _site().write_published_checksums(reports / RUN)
    with pytest.raises(_site().SiteError, match="Actions links or artifact wording"):
        _next(tmp_path, reports, validated_viewer_runs=[RUN])
