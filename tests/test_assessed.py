"""Bundle 1.1.0: render the verifier's stored decisions and run assessments, grade nothing."""

import hashlib
from html import escape as html_escape
import json
import os
from pathlib import Path

import pytest

from provenance_snapshot import legacy_provenance
from click.testing import CliRunner

from livingproof_capability_report import assessed
from livingproof_capability_report.cli import report as cli
from livingproof_capability_report.core import digest, load_bundle, render, require_decisions
from livingproof_capability_report.steps import scenario_steps
from test_hallway import EXPECTED, _links, example

CONFIGS = [
    "unitree-g1-stock",
    "unitree-g1-playground",
    "unitree-go1-playground",
    "booster-t1-stock",
    "booster-t1-playground",
]


def without_bundle(report):
    return {k: v for k, v in report.items() if k not in ("source_bundle", "source_bundle_sha256")}


@pytest.fixture
def pair(tmp_path):
    """The frozen report (computed by the grade command before #30 removed it) and the 1.1.0 bundle."""
    return json.loads((EXPECTED / "report-without-bundle.json").read_text()), example(tmp_path)


def test_render_matches_the_frozen_report(pair):
    frozen, manifest = pair
    stored = assessed.report_from_bundle(load_bundle(manifest))
    assert without_bundle(stored) == frozen
    assert stored["source_bundle_sha256"] == digest(stored["source_bundle"])
    md = (EXPECTED / "report.md").read_text()
    assert legacy_provenance(render(stored, "markdown")) == md
    assert legacy_provenance(render(json.loads(render(stored, "json")), "markdown")) == md


def test_render_does_not_regrade(pair):
    """A stored value is shown as stored, even when the evidence would say otherwise."""
    _, manifest = pair
    data = json.loads(manifest.read_text())
    data["assessment"]["runs"][0]["grade"] = "PASS"
    data["assessment"]["runs"][0]["k"] = 18
    manifest.write_text(json.dumps(data))
    stored = assessed.report_from_bundle(load_bundle(manifest))
    assert (stored["summaries"][0]["grade"], stored["summaries"][0]["k"]) == ("PASS", 18)


def test_bundle_100_is_refused_with_a_pointer_to_the_verifier(pair, tmp_path):
    """Reporter #30: a bundle without decisions is not graded here, and nothing is written."""
    _, manifest = pair
    data = json.loads(manifest.read_text())
    data["schema_version"] = "1.0.0"
    data.pop("assessment")
    for r in data["results"]:
        r.pop("decision")
    manifest.write_text(json.dumps(data))
    assert CliRunner().invoke(cli, ["validate", str(manifest)]).exit_code == 0
    with pytest.raises(ValueError, match="this reporter does not grade"):
        require_decisions(load_bundle(manifest))
    output = tmp_path / "report.md"
    for fmt in ("markdown", "json", "table"):
        out = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt, "-o", str(output)])
        assert out.exit_code != 0
        assert "Bundle 1.0.0 has no decisions to render" in out.output
        assert "capability-verifier" in out.output and "bundle 1.1.0" in out.output
        assert "Traceback" not in out.output and not output.exists()


def test_grade_command_is_gone():
    result = CliRunner().invoke(cli, ["grade", "--help"])
    assert result.exit_code != 0 and "No such command 'grade'" in result.output


@pytest.mark.parametrize(
    "change, message",
    [
        (
            lambda d: d["results"][2].pop("decision"),
            r"assessment decisions list result '.+', which has no decision",
        ),
        (
            lambda d: d["results"][2]["decision"].pop("status"),
            r"result '.+' decision is missing required field 'status'",
        ),
        (
            lambda d: d["results"][2]["decision"].pop("reason"),
            r"decision is missing required field 'reason'",
        ),
        (
            lambda d: d["results"][2]["decision"].pop("failures"),
            r"decision is missing required field 'failures'",
        ),
        (
            lambda d: d["results"][2]["decision"].pop("policy"),
            r"decision is missing required field 'policy'",
        ),
        (lambda d: d["results"][2]["decision"].update(status="MAYBE"), r"not a known status"),
        (lambda d: d.pop("assessment"), r"bundle is missing required field 'assessment'"),
        (
            lambda d: d["assessment"].pop("runs"),
            r"bundle assessment is missing required field 'runs'",
        ),
        (
            lambda d: d["assessment"]["runs"][0].pop("grade"),
            r"assessment run 0 has '.+' but no 'grade'",
        ),
        (
            lambda d: d["assessment"]["runs"][0]["interval"].pop("lower"),
            r"run 0 interval is missing required field 'lower'",
        ),
        (lambda d: d["assessment"]["runs"][0]["interval"].update(level=0.9), r"Wilson 95%"),
        (
            lambda d: d["assessment"]["decisions"].pop(2),
            r"assessment decisions are missing result '.+'",
        ),
        (
            lambda d: d["assessment"]["decisions"][2].update(status="PASS", reason="x"),
            r"decision differs",
        ),
        (lambda d: d["assessment"].update(format="other/1"), r"assessment format"),
    ],
)
def test_missing_or_wrong_field_fails_loudly(pair, change, message):
    _, manifest = pair
    data = json.loads(manifest.read_text())
    change(data)
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=message):
        assessed.report_from_bundle(load_bundle(manifest))
    result = CliRunner().invoke(cli, ["render", str(manifest), "--format", "markdown"])
    assert result.exit_code != 0 and "Bundle 1.1.0" in result.output


def test_stored_pass_with_changed_evidence_is_refused(pair, tmp_path):
    _, manifest = pair
    data = json.loads(manifest.read_text())
    passing = next(r for r in data["results"] if r["decision"]["status"] == "PASS")
    (manifest.parent / passing["evidence"][0]["path"]).write_text("changed")
    with pytest.raises(ValueError, match=f"result '{passing['id']}' is stored as PASS"):
        assessed.report_from_bundle(load_bundle(manifest))


def test_cli_renders_a_bundle_and_keeps_evidence_links(pair, tmp_path):
    frozen, manifest = pair
    links = tmp_path / "links.json"
    links.write_text(json.dumps(_links()))
    runner = CliRunner()
    out = runner.invoke(
        cli, ["render", str(manifest), "--format", "markdown", "--evidence-links", str(links)]
    )
    assert out.exit_code == 0, out.output
    assert legacy_provenance(out.output) == (EXPECTED / "report-with-links.md").read_text()
    report_file = tmp_path / "report.json"
    out = runner.invoke(cli, ["render", str(manifest), "--format", "json", "-o", str(report_file)])
    assert out.exit_code == 0, out.output
    assert without_bundle(json.loads(report_file.read_text())) == frozen
    rerender = runner.invoke(cli, ["render", str(report_file), "--format", "markdown"])
    assert legacy_provenance(rerender.output) == (EXPECTED / "report.md").read_text()
    refused = runner.invoke(cli, ["render", str(report_file), "--evidence-links", str(links)])
    assert refused.exit_code != 0 and "bundle 1.1.0 manifest only" in refused.output


GOLDEN = os.environ.get("LIVINGPROOF_GOLDEN")
BUNDLES = os.environ.get("LIVINGPROOF_GOLDEN_BUNDLES")
sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731


@pytest.mark.skipif(
    not (GOLDEN and BUNDLES),
    reason="set LIVINGPROOF_GOLDEN (reports from 1.10.0) and LIVINGPROOF_GOLDEN_BUNDLES (1.1.0 bundles)",
)
def test_golden_reports_are_byte_identical(tmp_path):
    """Reports match 1.10.0 goldens except the intentional #98 provenance links.

    report.json embeds the bundle it came from, so it can only differ there: every other
    key is byte-identical, and the bundle is the 1.0.0 bundle plus the 1.1.0 fields.
    """
    runner = CliRunner()
    golden, bundles = Path(GOLDEN), Path(BUNDLES)
    for config in CONFIGS:
        (tmp_path / config).mkdir()
        manifest = bundles / config / "bundle/manifest.json"
        for fmt, name in (("json", "report.json"), ("markdown", "report.md")):
            out = runner.invoke(
                cli, ["render", str(manifest), "--format", fmt, "-o", str(tmp_path / config / name)]
            )
            assert out.exit_code == 0, out.output
        md = (tmp_path / config / "report.md").read_bytes()
        assert sha(legacy_provenance(md.decode()).encode()) == sha(
            (golden / config / "report.md").read_bytes()
        ), config
        mine = json.loads((tmp_path / config / "report.json").read_text())
        theirs = json.loads((golden / config / "report.json").read_text())
        assert list(mine) == list(theirs)
        assert json.dumps(without_bundle(mine), indent=2) == json.dumps(
            without_bundle(theirs), indent=2
        )
        source = mine["source_bundle"]
        source.pop("assessment")
        source["schema_version"] = "1.0.0"
        for r in source["results"]:
            r.pop("decision")
        source["producer"]["commit"] = theirs["source_bundle"]["producer"]["commit"]
        assert source == theirs["source_bundle"], config
    empty = tmp_path / "comments.json"
    empty.write_text("[]")
    for robot in ("unitree-g1", "unitree-go1", "booster-t1"):
        reports = sorted(str(p) for p in tmp_path.glob(f"{robot}-*/report.md"))
        out = runner.invoke(
            cli,
            [
                "comment",
                "--repo",
                "Living-Proof-Labs/example",
                "--pr",
                "1",
                "--dry-run",
                "--comments",
                str(empty),
                *reports,
            ],
        )
        assert out.exit_code == 0, out.output
        expected = (golden / f"comment-{robot}.md").read_bytes()
        assert sha(legacy_provenance(out.output).encode()) == sha(expected), robot


@pytest.mark.parametrize("grade", [["PASS"], {"grade": "PASS"}, 1])
def test_a_malformed_stored_grade_fails_clearly(pair, grade):
    """A grade that is not a string stops every format with a message naming the field."""
    _, manifest = pair
    data = json.loads(manifest.read_text())
    data["assessment"]["runs"][0]["grade"] = grade
    manifest.write_text(json.dumps(data))
    for fmt in ("html", "markdown", "json"):
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1
        assert "assessment run 0 field 'grade' must be str" in result.output


@pytest.mark.parametrize("grade", [["PASS"], "MAYBE"])
def test_a_malformed_grade_in_a_stored_report_fails_clearly(pair, tmp_path, grade):
    _, manifest = pair
    rendered = CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"])
    report = json.loads(rendered.output)
    report["summaries"][0]["grade"] = grade
    stored = tmp_path / "report.json"
    stored.write_text(json.dumps(report))
    result = CliRunner().invoke(cli, ["render", str(stored), "--format", "markdown"])
    assert result.exit_code == 1
    assert "Report summary grade is" in result.output and "unhashable" not in result.output


def _html_summary(html):
    """The summary section, still outside the collapsed lossless report."""
    start = html.index("<section id='summary'>")
    end = html.index("</section></div>", start) + len("</section>")
    lossless = "<details class='lossless'>"
    assert start < html.index(lossless)
    assert "<details class='lossless' open" not in html
    assert "<details open" not in html
    return html[start:end]


def test_html_shows_the_stored_run_summary_above_the_trials(pair):
    """Reporter #23: a robot FAIL report is understandable with <details> collapsed."""
    _, manifest = pair
    stored = assessed.report_from_bundle(load_bundle(manifest))
    html = render(stored, "html")
    top = _html_summary(html)
    s = stored["summaries"][0]
    for text in (
        "unitree-g1/stock@1.1.0",
        f"<dd>{s['run_id']}</dd>",
        "<dt>Overall status</dt><dd>FAIL</dd>",
        "<dt>Observed</dt><dd>12 successes, 60%; overall FAIL</dd>",
        "<dt>Threshold</dt><dd>90% required</dd>",
        "<dt>Policy</dt><dd>all-required-v1@1.0.0</dd>",
        "<dt>Aggregation</dt><dd>k-of-n-wilson95@1.0.0</dd>",
        "<dt>Assessed by</dt><dd>capability-verifier@",
    ):
        assert text in top, text
    assert "Wilson" not in top
    # The lossless JSON is unchanged, and still only inside the collapsed report.
    assert render(json.loads(render(stored, "json")), "json") == render(stored, "json")
    full = html[html.index("<details class='lossless'>") :]
    assert html_escape(render(stored, "json").rstrip("\n")) in full


def test_html_summary_shows_stored_values_without_regrading(pair):
    _, manifest = pair
    data = json.loads(manifest.read_text())
    data["assessment"]["runs"][0]["grade"] = "PASS"  # stored value wins, even if inconsistent
    manifest.write_text(json.dumps(data))
    top = _html_summary(render(assessed.report_from_bundle(load_bundle(manifest)), "html"))
    assert "<dt>Overall status</dt><dd>PASS</dd>" in top
    assert "<dt>Observed</dt><dd>12 successes, 60%; overall PASS</dd>" in top


def test_html_summary_wording_is_n_of_m_without_pass_on_a_fail(pair):
    """Stored successes and percentage, with the stored verdict; interval as whole percents."""
    _, manifest = pair
    data = json.loads(manifest.read_text())
    run = data["assessment"]["runs"][0]
    run["k"], run["n"] = 3, 7
    run["interval"]["lower"], run["interval"]["upper"] = 0.1, 0.706
    manifest.write_text(json.dumps(data))
    top = _html_summary(render(assessed.report_from_bundle(load_bundle(manifest)), "html"))
    assert "<dt>Observed</dt><dd>3 successes, 43%; overall FAIL</dd>" in top
    assert "Wilson" not in top
    assert "PASS" not in top.replace("all-required", "")
    stored = assessed.report_from_bundle(load_bundle(manifest))
    # The scenario panels that show the range are no longer in the report (#207).
    assert "95% confidence range" not in render(stored, "html")
    assert "95% confidence range for the success rate: 10–71%" in scenario_steps(stored)


def test_html_summary_escapes_every_value(pair):
    _, manifest = pair
    stored = assessed.report_from_bundle(load_bundle(manifest))
    evil = "<script>alert('x')</script>&\""
    stored["summaries"][0]["run_id"] = evil
    stored["summaries"][0]["system"] = {"id": evil, "version": "1"}
    stored["policy"] = evil
    top = _html_summary(render(stored, "html"))
    assert "<script>" not in top and "alert('x')" not in top
    safe = html_escape(evil)
    assert f"<dt>Run</dt><dd>{safe}</dd>" in top
    assert f"<dt>Policy</dt><dd>{safe}</dd>" in top
    assert f"<dt>Robot</dt><dd>{safe}@1</dd>" in top


def test_html_summary_leaves_out_absent_fields(pair):
    _, manifest = pair
    stored = assessed.report_from_bundle(load_bundle(manifest))
    del stored["summaries"]
    top = _html_summary(render(stored, "html"))
    assert "Observed" not in top and "Threshold" not in top and "Overall status" not in top
    assert "<dt>Policy</dt><dd>all-required-v1@1.0.0</dd>" in top


@pytest.mark.parametrize("grade", [["PASS"], {"grade": "PASS"}, 1])
def test_html_summary_refuses_a_non_string_grade(pair, tmp_path, grade):
    """A stored report's summary grade that is not a string is a clear error, not a crash."""
    _, manifest = pair
    rendered = CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"])
    report = json.loads(rendered.output)
    report["summaries"][0]["grade"] = grade
    stored = tmp_path / "report.json"
    stored.write_text(json.dumps(report))
    result = CliRunner().invoke(cli, ["render", str(stored), "--format", "html"])
    assert result.exit_code == 1
    assert f"Report summary grade is {grade!r}; expected one of PASS, FAIL" in result.output
    assert "sequence item" not in result.output


UNKNOWN_GRADES = ["MAYBE", None, "", "pass", ["PASS"], 1]
FORMATS = ("json", "markdown", "html", "table", "csv")


@pytest.mark.parametrize("grade", UNKNOWN_GRADES)
def test_every_format_refuses_an_unknown_or_null_stored_grade(pair, tmp_path, grade):
    """HTML matches Markdown: a summary grade the verifier never writes is refused everywhere."""
    _, manifest = pair
    report = json.loads(
        CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"]).output
    )
    report["summaries"][0]["grade"] = grade
    stored = tmp_path / "report.json"
    stored.write_text(json.dumps(report))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(stored), "--format", fmt])
        assert result.exit_code == 1, (fmt, result.output)
        assert f"Report summary grade is {grade!r}; expected one of" in result.output, fmt
        assert "Traceback" not in result.output


def test_every_format_refuses_a_missing_stored_grade(pair, tmp_path):
    _, manifest = pair
    report = json.loads(
        CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"]).output
    )
    del report["summaries"][0]["grade"]
    stored = tmp_path / "report.json"
    stored.write_text(json.dumps(report))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(stored), "--format", fmt])
        assert result.exit_code == 1 and "Report summary grade is None" in result.output, fmt


@pytest.mark.parametrize("grade", ["MAYBE", None])
def test_every_format_refuses_an_unknown_or_null_bundle_grade(pair, grade):
    _, manifest = pair
    data = json.loads(manifest.read_text())
    data["assessment"]["runs"][0]["grade"] = grade
    manifest.write_text(json.dumps(data))
    expected = (
        "field 'grade' is not a known grade: 'MAYBE'" if grade else "field 'grade' must be str"
    )
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(manifest), "--format", fmt])
        assert result.exit_code == 1, fmt
        assert f"assessment run 0 {expected}" in result.output, fmt


@pytest.mark.parametrize("grade", ["PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"])
def test_every_format_renders_each_known_stored_grade_without_regrading(pair, tmp_path, grade):
    """#35: the stored grade is shown as given, even when it disagrees with k of n."""
    _, manifest = pair
    report = json.loads(
        CliRunner().invoke(cli, ["render", str(manifest), "--format", "json"]).output
    )
    report["summaries"][0]["grade"] = grade
    stored = tmp_path / "report.json"
    stored.write_text(json.dumps(report))
    for fmt in FORMATS:
        result = CliRunner().invoke(cli, ["render", str(stored), "--format", fmt])
        assert result.exit_code == 0, (fmt, result.output)
    html = CliRunner().invoke(cli, ["render", str(stored), "--format", "html"]).output
    assert f"<dt>Overall status</dt><dd>{grade}</dd>" in html
