"""A 1.1.0 bundle with no grading policy or aggregation renders as ungraded (#271).

Nothing graded such a bundle (capability-verifier#340 builds it from a recording, with
no simulator), so it has no decisions, no graded run, no ``assessment.policy`` and no
``assessment.aggregation``. The reporter renders it with no grade and no Policy or
Aggregation line. A bundle with decisions or a graded run still needs both fields.
"""

import copy
import gzip
import hashlib
import json
from pathlib import Path

import pytest

from livingproof_capability_report import assessed
from livingproof_capability_report.core import load_bundle, render

ROBOTS = Path(__file__).parent / "fixtures/robots"
SPEC = {
    "repository": "Living-Proof-Labs/verification-reports-action",
    "tag": "v0.0.0",
    "commit": "0" * 40,
    "capability": "placeholder-recording",
    "revision": "0.0.0",
}
SYSTEM = {"id": "mock-robot/stock", "version": "0.0.0"}
ENVIRONMENT = {"id": "placeholder", "version": "0.0.0"}
GRADE_KEYS = {"grade", "k", "n", "required_passes", "wilson95", "interval", "failures"}


def _ungraded(tmp_path: Path) -> Path:
    data = b'{"format": "placeholder-observation/0", "trial": 1}\n'
    (tmp_path / "evidence").mkdir()
    (tmp_path / "evidence/observation.json").write_bytes(data)
    bundle = {
        "schema_version": "1.1.0",
        "producer": {"id": "capability-verifier", "version": "0.0.0", "commit": "1" * 40},
        "results": [
            {
                "id": "trial-1",
                "spec": SPEC,
                "system": SYSTEM,
                "environment": ENVIRONMENT,
                "evidence": [
                    {
                        "id": "observation",
                        "path": "evidence/observation.json",
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                ],
                "assessments": [],
                "provenance": {},
                "original_result": {"index": 1},
            }
        ],
        "assessment": {
            "format": "livingproof-run-assessment/0.1",
            "decisions": [],
            "runs": [
                {
                    "capability": "placeholder-recording",
                    "spec": SPEC,
                    "system": SYSTEM,
                    "environment": ENVIRONMENT,
                    "run_id": "mock-robot-stock",
                    "result_ids": ["trial-1"],
                    "prototype": None,
                }
            ],
        },
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(bundle))
    return manifest


def _report(manifest: Path) -> dict:
    return assessed.report_from_bundle(load_bundle(manifest))


def test_an_ungraded_bundle_with_no_policy_renders_in_every_format(tmp_path):
    report = _report(_ungraded(tmp_path))
    assert "policy" not in report
    assert report["decisions"] == []
    [summary] = report["summaries"]
    assert not GRADE_KEYS & set(summary)
    page = render(report, "html")
    assert "<dt>Policy</dt>" not in page and "<dt>Aggregation</dt>" not in page
    markdown = render(report, "markdown")
    assert "Policy " not in markdown
    table = render(report, "table")
    assert "Policy:" not in table
    stored = json.loads(render(report, "json"))
    assert "policy" not in stored
    assert not GRADE_KEYS & set(stored["summaries"][0])


def test_an_ungraded_bundle_with_only_one_of_the_two_is_refused(tmp_path):
    manifest = _ungraded(tmp_path)
    for key, value in (
        ("policy", {"id": "all-required-v1", "version": "1.0.0"}),
        ("aggregation", {"id": "k-of-n-wilson95", "version": "1.0.0"}),
    ):
        bundle = json.loads(manifest.read_text())
        bundle["assessment"][key] = value
        one = tmp_path / f"only-{key}.json"
        one.write_text(json.dumps(bundle))
        with pytest.raises(ValueError, match="missing required field"):
            _report(one)


@pytest.mark.parametrize("key", ["policy", "aggregation"])
def test_a_graded_bundle_still_needs_both(key):
    data = json.loads(gzip.decompress((ROBOTS / "g1-bundle.json.gz").read_bytes()))
    graded = copy.deepcopy(data)
    del graded["assessment"][key]
    state = {r["id"]: {e["id"]: "verified" for e in r["evidence"]} for r in graded["results"]}
    with pytest.raises(ValueError, match=f"missing required field '{key}'"):
        assessed.report_from_bundle({"bundle": graded, "evidence_state": state})


@pytest.mark.parametrize("policy", [None, {"id": "all-required-v1", "version": "1.0.0"}])
def test_the_grade_revision_is_written_with_or_without_a_policy(tmp_path, policy):
    manifest = _ungraded(tmp_path)
    if policy is not None:
        bundle = json.loads(manifest.read_text())
        bundle["assessment"]["policy"] = policy
        bundle["assessment"]["aggregation"] = {"id": "k-of-n-wilson95", "version": "1.0.0"}
        manifest.write_text(json.dumps(bundle))
    report = _report(manifest)
    assert ("policy" in report) is (policy is not None)
    assert "Grade revision: 1" in render(report, "table").splitlines()
    assert "<dt>Grade revision</dt><dd>1</dd>" in render(report, "html")
