"""Recheck of #146 at 28195ee: the edges of the temporary-file pattern and of the report.json refusal.

- Only the name `mkstemp` writes (`.SHA256SUMS.` plus eight characters of `[a-z0-9_]` plus `.tmp`)
  is a stale temporary. A name one character shorter or longer, with an upper-case letter, a
  dash or a dot in the middle, is a user's file: it is left alone and listed.
- A listed run whose `report.json` is a folder or cannot be read is a refusal, not a crash.
"""

from __future__ import annotations

import os

import pytest

from test_site_validated_viewer_runs import RUN, _history, _next, _site

STALE = [".SHA256SUMS.abcd1234.tmp", ".SHA256SUMS.a_b_c_d_.tmp", ".SHA256SUMS.________.tmp"]
KEPT = [
    ".SHA256SUMS.abcd123.tmp",
    ".SHA256SUMS.abcd12345.tmp",
    ".SHA256SUMS.ABCD1234.tmp",
    ".SHA256SUMS.abcd-234.tmp",
    ".SHA256SUMS.abcd.234.tmp",
    ".SHA256SUMS..tmp",
    ".SHA256SUMS.abcd1234.tmp.bak",
    ".SHA256SUMS.abcd1234tmp",
    "x.SHA256SUMS.abcd1234.tmp",
]


def _folder(tmp_path):
    folder = tmp_path / "run"
    folder.mkdir()
    (folder / "a.txt").write_text("a", encoding="utf-8")
    return folder


@pytest.mark.parametrize("name", STALE)
def test_a_name_mkstemp_can_write_is_a_stale_temporary_and_is_removed(tmp_path, name):
    folder = _folder(tmp_path)
    (folder / name).write_text("stale", encoding="utf-8")
    _site().write_published_checksums(folder)
    assert not (folder / name).exists()
    assert name not in (folder / "SHA256SUMS").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", KEPT)
def test_any_other_name_is_a_users_file_and_is_kept_and_listed(tmp_path, name):
    folder = _folder(tmp_path)
    (folder / name).write_text("mine", encoding="utf-8")
    _site().write_published_checksums(folder)
    assert (folder / name).read_text(encoding="utf-8") == "mine"
    assert f"  {name}\n" in (folder / "SHA256SUMS").read_text(encoding="utf-8")


def test_a_report_json_that_is_a_folder_is_a_refusal(tmp_path):
    reports = _history(tmp_path)
    report = reports / RUN / "report.json"
    report.unlink()
    report.mkdir()
    _site().write_published_checksums(reports / RUN)
    with pytest.raises(_site().SiteError):
        _next(tmp_path, reports, validated_viewer_runs=[RUN])


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads unreadable files")
def test_a_report_json_that_cannot_be_read_is_a_refusal(tmp_path):
    reports = _history(tmp_path)
    report = reports / RUN / "report.json"
    _site().write_published_checksums(reports / RUN)
    report.chmod(0)
    try:
        with pytest.raises(_site().SiteError):
            _next(tmp_path, reports, validated_viewer_runs=[RUN])
    finally:
        report.chmod(0o644)
