"""The reporter draws no "Worst value per check" table of its own (#230).

The table, its highest/lowest wording and the "No worst values stored" sentence
came from the verifier's ``worst`` values, which no evaluator declares. A run that
still stores them renders without them.
"""

import copy

import pytest
from test_sections import bundle, report

from livingproof_capability_report import sections
from livingproof_capability_report.core import render


@pytest.mark.parametrize("name", ["g1", "go1", "t1"])
def test_a_run_with_stored_worst_values_has_no_worst_value_table(name):
    stored = report(bundle(name))
    runs = stored["source_bundle"]["assessment"]["runs"]
    assert any(run.get("worst") for run in runs), name
    page = render(stored, "html")
    assert "Worst value per check" not in page
    assert "<table class='worst'>" not in page
    assert "<th>Worst is</th>" not in page
    for summary in stored["summaries"]:
        assert "Worst value per check" not in sections.failures(stored, summary)


@pytest.mark.parametrize("name", ["g1", "go1", "t1"])
def test_a_run_without_worst_values_has_no_no_worst_values_sentence(name):
    source = copy.deepcopy(bundle(name))
    for run in source["assessment"]["runs"]:
        run.pop("worst", None)
    stored = report(source)
    assert "No worst values stored" not in render(stored, "html")


def test_the_highest_lowest_wording_is_gone():
    assert not hasattr(sections, "WORST")
