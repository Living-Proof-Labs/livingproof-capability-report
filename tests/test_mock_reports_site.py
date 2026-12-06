"""The docs mock reports section is assembled through the ordinary site path (#181)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402


SHA40 = re.compile(r"\b[a-f0-9]{40}\b")
LOSSLESS = re.compile(r"<details[^>]*class=['\"][^'\"]*lossless[^'\"]*['\"][\s\S]*?</details>")
SCRIPT = re.compile(r"<script[\s\S]*?</script>")
TITLE_ATTR = re.compile(r'\stitle="[^"]*"')


def _visible(html: str) -> str:
    """Body text a reader sees, minus the lossless JSON block and tooltips."""
    text = LOSSLESS.sub(" ", html)
    text = SCRIPT.sub(" ", text)
    text = TITLE_ATTR.sub(" ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def test_docs_build_stays_wired_to_the_mock_reports_hook():
    source = (TOOLS / "docs.py").read_text(encoding="utf-8")
    assert "from mock_reports import build_docs_reports" in source
    assert 'build_docs_reports(OUT / "html")' in source
    assert 'target.startswith(("reports/", "./reports/"))' in source


def test_docs_hook_publishes_required_card_types_and_history(tmp_path):
    site = tmp_path / "html"
    reports = mock_reports.build_docs_reports(site)
    assert reports == site / "reports"
    assert (reports / "index.html").is_file()

    index = (reports / "index.html").read_text(encoding="utf-8")
    index_text = _visible(index)
    assert "Demo Data Hexapod" in index_text
    assert "Walk the lorem hallway demo data" in index_text
    assert "Hold the lorem pose demo data" in index_text
    assert "History (7)" in index_text
    assert "History (2)" in index_text
    assert "UTC" in index_text
    assert " ago" not in index_text.lower()

    hallway = reports / "demo-data-hexapod" / "stock-lorem-corridor"
    run_ids = sorted(path.name for path in (hallway / "runs").iterdir() if path.is_dir())
    assert len(run_ids) >= 5
    history = (hallway / "index.html").read_text(encoding="utf-8")
    assert "badge" not in history

    pages = {
        path.name: (hallway / "runs" / path.name / "index.html").read_text(encoding="utf-8")
        for path in (hallway / "runs").iterdir()
        if path.is_dir()
    }

    inconclusive = _visible(pages["18100001"])
    assert "Mock trust check" in inconclusive
    # The card shows only declared content: no reporter-built status or not-graded line (#228).
    assert "Not graded" not in inconclusive
    assert "Status: INCONCLUSIVE" not in inconclusive
    assert "aria-label='Mock trust check, not graded'" in pages["18100001"]

    late = _visible(pages["18100002"])
    assert "after the run" in late
    assert "Needs attention" in late
    assert "Mock lane judge" in late

    many = pages["18100003"]
    many_text = _visible(many)
    assert "Pack temperature" in many_text
    assert "Footfall noise" in many_text
    assert "Centreline trace" in many_text
    assert "entrance flare" in many_text
    assert "Agent review" in many_text
    assert "Tier Review" in many_text
    assert "Camera overlay" in many_text
    assert "NOT RUN" in many_text
    assert "Default" in many_text or "Default" in many

    failed = _visible(pages["18100004"])
    assert "This run can't be trusted." not in failed
    assert "This run can&#x27;t be trusted." not in failed

    facts = _visible(pages["18100006"])
    assert "Passed:" in facts
    assert "Not checked" in facts
    assert "Setting:" in facts
    assert "Pack temperature" in facts
    assert "Expected:" not in facts
    assert "Actual:" not in facts
    for run_page in pages.values():
        assert "<section class='verdict'" not in run_page
        assert "<strong>Expected:</strong>" not in run_page
        assert "<strong>Actual:</strong>" not in run_page

    github_href = re.compile(r"""href=['"]https://github.com/[^'"]+['"]""", re.I)
    for path in reports.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        assert "mock-capability-specs" not in text, path
        assert github_href.search(text) is None, (path, github_href.search(text))
        if path.parent.name == "latest":
            # Production redirect stub has no room for a mock banner.
            continue
        visible = _visible(text)
        assert "Demo data" in visible or "demo data" in visible.lower(), path
        assert SHA40.search(visible) is None, path
        assert "c0ffeea1" not in visible
        assert "/releases/tag/" not in text, path
