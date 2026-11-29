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


# Strengthened in re-verification (M1): the label must sit in the always-visible
# header text of each page kind, findings must be marked, and no published link
# may point at a page that does not exist.

DOCS_HOST = "https://docs.livingprooflabs.com/"
HREF = re.compile(r"""\b(?:href|src)=(['"])([^'"]+)\1""", re.IGNORECASE)


def _texts(html: str, tag: str, cls: str) -> list[str]:
    found = re.findall(
        rf"<{tag}\b[^>]*class=(['\"])(?:[^'\"]*\s)?{cls}(?:\s[^'\"]*)?\1[^>]*>([\s\S]*?)</{tag}>",
        html,
    )
    found = [text for _, text in found]
    return [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip() for text in found]


def _published(reports: Path) -> list[Path]:
    return [p for p in sorted(reports.rglob("*.html")) if p.parent.name != "latest"]


def test_index_and_history_label_robot_and_every_scenario_title(reports):
    listings = [reports / "index.html", *sorted(reports.glob("*/*/index.html"))]
    assert len(listings) == 3
    for page in listings:
        html = page.read_text(encoding="utf-8")
        eyebrows = _texts(html, "p", "eyebrow")
        assert eyebrows and all(LABEL.search(e) for e in eyebrows), (page, eyebrows)
        titles = _texts(html, "h3", "title") + _texts(html, "h2", "title")
        assert titles and all(LABEL.search(t) for t in titles), (page, titles)


def test_every_run_page_labels_its_card_title_next_to_the_badge(reports):
    runs = sorted(reports.glob("*/*/runs/*/*.html"))
    assert len(runs) == 16  # 8 runs x (index.html, report.html)
    for page in runs:
        titles = _texts(page.read_text(encoding="utf-8"), "h2", "run-title")
        assert titles and all(LABEL.search(t) for t in titles), (page, titles)


def test_every_visible_finding_is_marked_as_demo_or_mock(reports):
    # Accepts "mock" as well as "demo data" so the history Run Integrity summary,
    # which says "mock" but not "demo data", is tracked as a Low rather than red.
    marker = re.compile(r"\b(demo data|mock)\b", re.IGNORECASE)
    seen = 0
    for page in _published(reports):
        html = page.read_text(encoding="utf-8")
        for text in _texts(html, "p", "finding") + _texts(html, "p", "finding-text"):
            seen += 1
            assert marker.search(text), (page, text)
    assert seen >= 6


def test_published_links_have_no_dead_or_invented_targets(reports):
    site = reports.parent
    for page in _published(reports) + sorted(reports.rglob("latest/index.html")):
        html = page.read_text(encoding="utf-8")
        for _, href in HREF.findall(html):
            if href.startswith(("data:", "mailto:")) or href.startswith("#"):
                continue
            if re.match(r"[a-z][a-z0-9+.-]*:", href, re.IGNORECASE):
                # Only the live docs site; no github.com release or run links,
                # no http:// placeholders.
                assert href.startswith(DOCS_HOST), (page, href)
                continue
            path, _, fragment = href.partition("#")
            target = (page.parent / path).resolve() if path else page
            if target.is_dir():
                target = target / "index.html"
            if target == (site / "index.html").resolve():
                continue  # docs home, built by zensical, not by this hook
            assert target.is_relative_to(reports.resolve()), (page, href)
            assert target.is_file(), (page, href)
            if fragment:
                body = target.read_text(encoding="utf-8")
                assert re.search(rf"""\bid=['"]{re.escape(fragment)}['"]""", body), (page, href)
    for stub in reports.rglob("latest/index.html"):
        meta = re.search(r"url=([^\"'>]+)", stub.read_text(encoding="utf-8"), re.IGNORECASE)
        assert meta and (stub.parent / meta.group(1).strip() / "index.html").is_file(), stub
