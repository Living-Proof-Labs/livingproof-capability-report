"""The reporter reads any scenario. Stored hallway bundles stay readable.

The v3.7.0 goldens are the render of the real robot bundles at that tag, which
is current main. The corner description is not a released scenario:
robot-capability-specs v2.2.1 has no walk-corner description.json, so the
fixture is built to validate against that tag's scenario-description schema.
"""

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from provenance_snapshot import legacy_provenance
from click.testing import CliRunner
from jsonschema import Draft202012Validator, ValidationError

import livingproof_capability_report
from livingproof_capability_report.assessed import report_from_bundle
from livingproof_capability_report.cli import report as cli
from livingproof_capability_report.core import load_bundle, markdown_filename, render
from livingproof_capability_report.evaluators import NO_EVALUATION
from livingproof_capability_report.legacy_evidence import kind
from test_hallway import example
from test_sections import bundle, report, top

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path(livingproof_capability_report.__file__).parent
GOLDEN = Path(__file__).parent / "fixtures/v3.7.0"
SPEC = Path(__file__).parent / "fixtures/scenario-description"
SCHEMA_SHA256 = "be989f8ae0cb843f045dbe6f0ef9325cd261a24d7974fdef0970b751c1ea1df4"
REMOVED_LABEL = "<dt>Fits the hallway</dt>"
# Stored check name -> evaluator id on the schema-built description.
_CORNER_CHECKS = {
    "hallway-exit-reached": "reaches-exit",
    "hallway-lateral-limit": "turns-the-corner",
    "hallway-wall-contact": "clears-walls",
    "hallway-fall": "stays-upright",
}


def test_bundle_schema_keeps_an_id_and_a_version():
    schema = json.loads((PACKAGE / "bundle.schema.json").read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"].startswith("https://")
    assert schema["$id"].endswith("/bundle.schema.json")
    assert schema["version"] == "1.1.0"
    Draft202012Validator.check_schema(schema)
    manifest = json.loads((ROOT / "examples/bundle/manifest.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(manifest)


def test_bundle_schema_accepts_1_0_0_and_rejects_an_invalid_bundle():
    """The 1.1.0 schema still accepts a 1.0.0 bundle and refuses an invalid one."""
    schema = json.loads((PACKAGE / "bundle.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    legacy = json.loads((ROOT / "examples/bundle/manifest.json").read_text(encoding="utf-8"))
    legacy["schema_version"] = "1.0.0"
    legacy.pop("assessment", None)
    for result in legacy["results"]:
        result.pop("decision", None)
    validator.validate(legacy)
    compact = {
        "schema_version": "1.0.0",
        "producer": {"id": "test", "version": "1.0.0", "commit": "b" * 40},
        "results": [
            {
                "id": "pause-120",
                "spec": {
                    "repository": "https://github.com/Living-Proof-Labs/robot-capability-specs",
                    "tag": "v1.1.1",
                    "commit": "e8ff8b45d76c6c0c0c3f7a0c2f62e1c0d1f2a3b4",
                    "capability": "pause",
                    "revision": "1.0.0",
                },
                "system": {"id": "fixtures", "version": "1.0.0"},
                "environment": {"id": "deterministic-fixture", "version": "1.0.0"},
                "evidence": [{"id": "observation", "path": "evidence.json", "sha256": "a" * 64}],
                "assessments": [
                    {
                        "id": "pause-rules",
                        "evaluator": "pause-rules",
                        "kind": "deterministic",
                        "version": "1.0.0",
                        "status": "PASS",
                        "rationale": "ok",
                        "mandatory": True,
                        "evidence_ids": ["observation"],
                        "provenance": {"label": "recorded fixture"},
                    }
                ],
                "provenance": {"simulator": None},
                "original_result": {"status": "PASS"},
            }
        ],
    }
    validator.validate(compact)
    bad_version = copy.deepcopy(compact)
    bad_version["schema_version"] = "9.9.9"
    with pytest.raises(ValidationError, match="9.9.9"):
        validator.validate(bad_version)
    with pytest.raises(ValidationError):
        validator.validate({})


def _in_the_v3_7_0_layout(page, golden):
    """The v3.7.0 layout: a placeholder card holding the scenario steps and run record.

    The report no longer makes up a placeholder card, renders the steps, or puts the
    run record in a card (#207), and the code that drew the steps is gone (#213).
    v3.7.0's placeholder card markup and its steps are both taken from the golden
    file, so what is compared with v3.7.0 is everything else on the page.

    The run card no longer writes an outcome of its own: no ring, rate, count, stored
    status or failure line (#226). The card must hold only the stored capability and
    the run time; v3.7.0's outcome lines are then taken from the golden file too.
    """
    note = f'<p class="no-evaluation" role="status">{NO_EVALUATION}</p></article>'
    assert page.count(note) == 1
    start = page.index(note)
    hero = "<div class='summary-hero'>"
    title = re.search(r"<h2 class='run-title'>[^<]*</h2>", golden).group(0)
    assert page[page.index(hero) : start] == (
        f"{hero}<div>{title}<p class='run-time is-missing'>Time not recorded</p></div></div>"
    )
    outcome = golden[golden.index(hero) : golden.index("<div class='evaluators'>")]
    opener = "<div class='stored-run'>"
    placeholder = golden[golden.index("<div class='evaluators'>") : golden.index(opener)]
    steps = golden[
        golden.index(opener) + len(opener) : golden.index(
            "<div class='card'>", golden.rindex("<div class='card scenario-steps'>")
        )
    ]
    return (
        page[: page.index(hero)]
        + outcome
        + placeholder
        + opener
        + steps
        + page[start + len(note) :]
    )


@pytest.mark.parametrize("name", ["g1", "go1", "t1"])
def test_hallway_reports_match_v3_7_0(name):
    """Same steps, labels and grades as v3.7.0, without the removed label.

    The goldens no longer hold v3.7.0's Test context section, which carried the
    removed label, the criteria and the limits: the reporter draws none (#232).
    """
    stored = report(bundle(name))
    markdown = render(stored, "markdown")
    # v3.7.0's Expected, Actual and "why" lines are not written: no evaluator declares
    # them (#233).
    golden_md = re.sub(
        r"\*\*(?:Expected|Actual · [^*]*):\*\* [^\n]*\n\n|\*\*Why runs failed · [^\n]*\n(?:- [^\n]*\n)+\n",
        "",
        (GOLDEN / f"{name}.md").read_text(encoding="utf-8"),
    )
    assert legacy_provenance(markdown) == golden_md
    golden_html = (GOLDEN / f"{name}.html").read_text(encoding="utf-8")
    html = _in_the_v3_7_0_layout(top(render(stored, "html")), golden_html) + "\n"

    def strip_style(s):
        return re.sub(r"<style>.*?</style>", "<style>...</style>", s, flags=re.S)

    def strip_failed_labels(s):
        """Stacked-layout additions (va#82): data-label, and the value/follow-on wrapper."""

        def table(match):
            html = re.sub(r" data-label='[^']*'", "", match.group(0))
            return re.sub(
                r"<span class='cell-value'>(.*?)</span></td>",
                r"\1</td>",
                html,
            )

        return re.sub(r"<table class='failed'>.*?</table>", table, s, flags=re.S)

    def strip_stored_checks(s):
        """The stored per-step results under the trials table (#401) are not in v3.7.0."""
        return re.sub(r"<div class='trial-checks'.*?</ul></div>", "", s, flags=re.S)

    normalized_html = (
        strip_failed_labels(strip_style(legacy_provenance(strip_stored_checks(html))))
        .replace("<p class='run-time is-missing'>Time not recorded</p>", "")
        .replace("<p class='meta is-missing'>Time not recorded</p>", "")
        # The details row (#162) holds only the missing graded time on these fixtures.
        .replace(
            "<dl class='eval-details'><div><dt>Graded</dt>"
            "<dd class='is-missing'>Not recorded</dd></div></dl>",
            "",
        )
    )
    expected_html = re.sub(
        r"<div class='card'><section class='verdict'[^>]*>.*?</section></div>",
        "",
        golden_html.replace(REMOVED_LABEL, ""),
        flags=re.S,
    )
    # v3.7.0's banner grade mark is not drawn: no evaluator declared it (#227).
    expected_html = re.sub(
        r"<div class='grades'>(?:<div class='grade'>\n.*?</svg>\n<div class='meta'>.*?</div>\n</div>)+</div>",
        "",
        expected_html,
        flags=re.S,
    )
    assert normalized_html == strip_style(expected_html)
    assert REMOVED_LABEL not in html


def test_markdown_filename_comes_from_stored_scenario_data():
    named = markdown_filename(report(bundle("g1")))
    assert named == "walk-hallway.markdown"
    plain = report_from_example_capability()
    assert markdown_filename(plain) == "walk-hallway.markdown"
    assert named != "hallway.markdown"


def report_from_example_capability():
    """The example bundle has no description, so the name is the stored capability."""
    manifest = ROOT / "examples/bundle/manifest.json"
    return report_from_bundle(load_bundle(manifest))


def test_a_directory_output_uses_the_scenario_filename(tmp_path):
    manifest = example(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    result = CliRunner().invoke(
        cli, ["render", str(manifest), "--format", "markdown", "--output", str(out)]
    )
    assert result.exit_code == 0, result.output
    written = out / "walk-hallway.markdown"
    assert written.is_file()
    assert not (out / "hallway.markdown").exists()
    stored = report_from_bundle(load_bundle(manifest))
    assert written.read_text(encoding="utf-8") == render(stored, "markdown")


def _corner_description():
    schema_path = SPEC / "scenario-description.schema.json"
    raw = schema_path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SCHEMA_SHA256
    source = json.loads((SPEC / "SOURCE.json").read_text(encoding="utf-8"))
    assert source["tag"] == "v2.2.1"
    assert source["sha256"] == SCHEMA_SHA256
    schema = json.loads(raw)
    description = json.loads((SPEC / "walk-corner.description.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(description)
    return description


def _corner_bundle():
    """Real G1 evidence with the schema-built description's own step ids."""
    data = bundle("g1")
    data["description"] = _corner_description()
    for result in data["results"]:
        donor = next(
            item for item in result["assessments"] if item.get("evaluator") == "hallway-fall"
        )
        extra = copy.deepcopy(donor)
        extra["id"] = f"{donor['id']}-route"
        extra["evaluator"] = "stays-on-route"
        assessor = (extra.get("provenance") or {}).get("assessor")
        if isinstance(assessor, dict):
            assessor["id"] = "stays-on-route"
        result["assessments"].append(extra)
        for item in result["assessments"]:
            evaluator = item.get("evaluator")
            if evaluator in _CORNER_CHECKS:
                item["evaluator"] = _CORNER_CHECKS[evaluator]
                assessor = (item.get("provenance") or {}).get("assessor")
                if isinstance(assessor, dict) and assessor.get("id") in _CORNER_CHECKS:
                    assessor["id"] = _CORNER_CHECKS[assessor["id"]]
    return data


def test_corner_description_names_the_report_and_draws_no_step_names():
    description = _corner_description()
    stored = report(_corner_bundle())
    page = render(stored, "html")
    for criterion in description["mission"]["success_criteria"]:
        assert kind(criterion["evaluator"]) is None
        # The report no longer renders step names (#207, #213).
        assert f"<h3 class='step-name'>{criterion['text']}<span class='colon'>" not in page
    assert markdown_filename(stored) == "walk-corner.markdown"
    assert "Walk around the corner" in page
    assert REMOVED_LABEL not in page


# Hallway success-criteria text from the stored G1 description, and labels the
# reporter must not keep when a corner description is attached.
_HALLWAY_STEP_NAMES = (
    "Reaches the exit, 5.5 m along the route, within 27 s, crossing it inside the exit segment.",
    "Never touches a side wall.",
    "Stays upright: the base never drops below the fall height.",
    "Stays within its lateral limit of the hallway centreline.",
)
_HALLWAY_LABELS = ("Fits the hallway", "Walk the hallway", "Open hallway")


def test_corner_report_has_no_hallway_step_names_or_labels():
    """Corner step names are used; leftover stored hallway evidence ids may still show.

    The contract fixture puts a corner description on a real G1 hallway bundle and
    remaps per-trial evaluator ids only. Stored check names, capability, environment
    and run id are unchanged, so those identifiers can still appear, and
    legacy_evidence may still word a stored hallway failure. This test locks the
    wording the reporter owns: step headings and hallway labels.
    """
    page = render(report(_corner_bundle()), "html")
    markdown = render(report(_corner_bundle()), "markdown")
    for output in (page, markdown):
        for text in _HALLWAY_STEP_NAMES:
            assert text not in output
        for label in _HALLWAY_LABELS:
            assert label not in output
    # Step headings are HTML; the markdown summary does not list them.
    assert "Turns the corner" in page


def test_scenario_names_stay_in_the_legacy_reader():
    pattern = re.compile(r"hallway|corner", re.IGNORECASE)
    offenders = []
    for path in sorted(PACKAGE.rglob("*")):
        if not path.is_file() or path.suffix not in {".py", ".json"}:
            continue
        if path.name == "legacy_evidence.py":
            continue
        if pattern.search(path.name) or pattern.search(path.read_text(encoding="utf-8")):
            offenders.append(str(path.relative_to(PACKAGE)))
    assert offenders == []
