"""The stale-temporary pattern is literal outside its eight-character class.

Only `.SHA256SUMS.` + eight characters + `.tmp` is a stale temporary that `write_published_checksums`
may delete. A name that differs in one of the three literal dots, or in the leading dot, is a
user's file: it is left alone and listed in SHA256SUMS.
"""

from __future__ import annotations

import pytest

import livingproof_capability_report.site as site

KEPT = [
    "xSHA256SUMS.abcd1234.tmp",
    ".SHA256SUMS-abcd1234.tmp",
    ".SHA256SUMS_abcd1234.tmp",
    ".SHA256SUMS.abcd1234xtmp",
    ".SHA256SUMS.abcd1234-tmp",
    ".sha256sums.abcd1234.tmp",
    ".SHA256SUMS.abcd1234.TMP",
]


@pytest.mark.parametrize("name", KEPT)
def test_a_name_that_differs_in_a_literal_character_is_a_users_file(tmp_path, name):
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / name).write_text("mine", encoding="utf-8")
    site.write_published_checksums(tmp_path)
    assert (tmp_path / name).read_text(encoding="utf-8") == "mine"
    assert f"  {name}\n" in (tmp_path / "SHA256SUMS").read_text(encoding="utf-8")


def test_the_exact_mkstemp_name_is_still_removed(tmp_path):
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / ".SHA256SUMS.abcd1234.tmp").write_text("stale", encoding="utf-8")
    site.write_published_checksums(tmp_path)
    assert not (tmp_path / ".SHA256SUMS.abcd1234.tmp").exists()
