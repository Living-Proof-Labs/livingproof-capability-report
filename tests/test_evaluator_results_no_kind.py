"""A result with no evaluator kind is placed by its payload and shown (#210).

Result format 2.x carries no ``evaluator.kind``; 1.x carried one. The reporter reads
both. A run-level result is the one that carries ``integrity``, an advisory result is
the one that carries ``advisory``, and a trial result is the one that carries
``scenario``. Nothing here reads a kind.

The ``tests/fixtures/evaluator-2x`` files are the examples shipped with
livingproof-evaluator PR 150 at 13cadfc (``examples/descriptor/scenario-with-icon``,
``examples/descriptor/integrity-with-icon`` and ``examples/advisory/battery-thermal``), format
2.0.0. They are checked in so this suite needs no unreleased dependency.
"""

import copy
import json
from pathlib import Path

import pytest

from livingproof_capability_report.evaluators import (
    advisory_views,
    is_result,
    summary_front,
)
from livingproof_capability_report.site.assemble import check_evaluators
from livingproof_capability_report.site.common import SiteError
from livingproof_capability_report.trusted_viewer import viewer_panels
from test_trusted_viewer import case  # noqa: F401  (fixture)

HERE = Path(__file__).parent
TWO = HERE / "fixtures/evaluator-2x"


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _documents(version):
    """(scenario, integrity, advisory) results, 1.x with kind or 2.x with none."""
    if version == "2.x":
        scenario, integrity, advisory = (
            _load(TWO / f"{n}.json") for n in ("scenario", "integrity", "advisory")
        )
    else:
        scenario = _load(HERE / "fixtures/integrity/scenario.json")
        integrity = _load(HERE / "fixtures/integrity/success.json")
        advisory = _load(HERE / "fixtures/advisory/battery-thermal/result.json")
    return scenario, integrity, advisory


def _report(version):
    scenario, integrity, advisory = _documents(version)
    digests = [t["observation_sha256"] for t in advisory["advisory"]["trials"]]
    run_id = integrity["integrity"]["run"]["id"]
    return {
        "source_bundle_sha256": "b" * 64,
        "summaries": [
            {"run_id": run_id, "result_ids": ["t0", "t1"], "grade": "PASS", "k": 2, "n": 2}
        ],
        "source_bundle": {
            "results": [
                {
                    "id": "t0",
                    "evidence": [{"sha256": digests[0]}],
                    "evaluator_results": [copy.deepcopy(scenario)],
                },
                {"id": "t1", "evidence": [{"sha256": digests[1]}]},
            ],
            "assessment": {
                "integrity_results": {integrity["evaluator"]["id"]: integrity},
                "advisory_results": {advisory["evaluator"]["id"]: advisory},
            },
        },
    }


VERSIONS = ["1.x", "2.x"]


def test_the_2x_fixtures_carry_no_kind_and_the_1x_fixtures_do():
    for document in _documents("2.x"):
        assert document["format"].startswith("livingproof-evaluator-result/2.")
        assert "kind" not in document["evaluator"]
    for document in _documents("1.x"):
        assert document["format"].startswith("livingproof-evaluator-result/1.")
        assert document["evaluator"]["kind"] in {"scenario", "integrity", "advisory"}


@pytest.mark.parametrize("version", VERSIONS)
def test_every_released_result_format_is_a_result(version):
    assert all(is_result(document) for document in _documents(version))


@pytest.mark.parametrize(
    "format",
    ["livingproof-evaluator-result/3.0.0", "livingproof-evaluator-result/2", "other/2.0.0"],
)
def test_other_formats_are_still_not_results(format):
    document = _load(TWO / "scenario.json")
    document["format"] = format
    assert not is_result(document)


@pytest.mark.parametrize("version", VERSIONS)
def test_run_level_integrity_and_trial_results_render_their_cards(version):
    front = summary_front(_report(version))
    assert "eval-name-full'>Run Integrity</span>" in front
    assert "eval-name-full'>Scenario</span>" in front


@pytest.mark.parametrize("version", VERSIONS)
def test_an_advisory_result_renders_its_card(version):
    views = advisory_views(_report(version))
    assert [view["identity"] for view in views] == ["battery-thermal"]
    assert views[0]["advisory"] is True


@pytest.mark.parametrize("version", VERSIONS)
def test_an_advisory_result_binds_the_trials_it_cites(version):
    value = _report(version)
    value["source_bundle"]["results"][0].pop("evaluator_results")
    # With no evaluator_results of their own, both trials are covered by the run's
    # integrity result and the advisory result's trial bindings.
    check_evaluators(value, HERE)
    value["source_bundle"]["assessment"]["integrity_results"] = {}
    check_evaluators(value, HERE)  # t0 and t1 are bound by the advisory result alone
    advisory = value["source_bundle"]["assessment"]["advisory_results"]["battery-thermal"]
    advisory["advisory"]["trials"][0]["observation_sha256"] = "0" * 64
    with pytest.raises(SiteError):
        check_evaluators(value, HERE)


@pytest.mark.parametrize("version", VERSIONS)
def test_a_result_with_no_advisory_payload_binds_no_trial(version):
    value = _report(version)
    value["source_bundle"]["results"][0].pop("evaluator_results")
    value["source_bundle"]["assessment"]["integrity_results"] = {}
    advisory = value["source_bundle"]["assessment"]["advisory_results"]["battery-thermal"]
    advisory["advisory"].pop("trials")
    with pytest.raises(SiteError):
        check_evaluators(value, HERE)


def test_a_trusted_viewer_is_accepted_for_a_result_with_no_kind(case):  # noqa: F811
    root, stored, pin = case
    document = stored["source_bundle"]["assessment"]["advisory_results"]["battery-thermal"]
    assert document["evaluator"]["kind"] == "advisory"
    assert list(viewer_panels([pin], stored, root)) == ["battery-thermal"]
    document["format"] = "livingproof-evaluator-result/2.0.0"
    del document["evaluator"]["kind"]
    assert list(viewer_panels([pin], stored, root)) == ["battery-thermal"]
