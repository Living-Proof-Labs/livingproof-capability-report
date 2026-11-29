"""Reader-visible mock labels and manual links for the docs demo reports (#181).

Added in verification: the hook test checks "mock" anywhere in the raw HTML,
which URL slugs such as ``mock-hexapod`` satisfy on their own. These tests
check that every headline a reader sees first says "demo data", and that the three manual links remain.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import mock_reports  # noqa: E402

LABEL = re.compile(r"\bdemo data\b", re.IGNORECASE)
DEMO_LINK = re.compile(r"\]\(\.?/?reports/index\.html\)")


def _headline_text(html: str) -> str:
    """Text a reader sees first: the h1, h2 titles and the eyebrow line.

    Tab panels and collapsed details also carry mock notes, but a reader may
    never open them, so they do not count as a visible label.
    """
    parts = re.findall(r"<(h1|h2)\b[^>]*>([\s\S]*?)</\1>", html, re.IGNORECASE)
    texts = [inner for _, inner in parts]
    texts += re.findall(
        r"<p[^>]*class=['\"][^'\"]*\beyebrow\b[^'\"]*['\"][^>]*>([\s\S]*?)</p>", html
    )
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", " ".join(texts)))


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    return mock_reports.build_docs_reports(tmp_path_factory.mktemp("docs") / "html")


def test_every_published_page_shows_a_mock_label_in_headline_text(reports):
    pages = [p for p in sorted(reports.rglob("*.html")) if p.parent.name != "latest"]
    assert len(pages) >= 10
    unlabeled = [
        str(p.relative_to(reports))
        for p in pages
        if not LABEL.search(_headline_text(p.read_text(encoding="utf-8")))
    ]
    assert unlabeled == []


def test_latest_stubs_only_redirect_to_a_labeled_run(reports):
    for stub in reports.rglob("latest/index.html"):
        html = stub.read_text(encoding="utf-8")
        target = re.search(r"url=([^\"'>]+)", html, re.IGNORECASE)
        assert target, stub
        page = (stub.parent / target.group(1).strip()).resolve()
        if page.is_dir():
            page = page / "index.html"
        assert page.is_file(), page
        assert LABEL.search(_headline_text(page.read_text(encoding="utf-8")))


def _section(markdown: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\n([\s\S]*?)(?=^## |\Z)", markdown, re.MULTILINE)
    assert match, heading
    return match.group(1)


def test_docs_home_and_manual_sections_link_the_demo_reports():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    intro = readme.split("\n## ", 1)[0]
    assert DEMO_LINK.search(intro), "docs home intro"
    for heading in ("What the HTML report shows", "Publish a reports section"):
        assert DEMO_LINK.search(_section(readme, heading)), heading
