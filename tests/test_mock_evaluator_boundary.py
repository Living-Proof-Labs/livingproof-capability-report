"""The reporter names no evaluator: src/ never mentions the mock evaluators (#207).

The mock evaluators from livingproof-evaluator v1.15.0 are a test fixture only.
Their ids, titles and module name come from running the locked mock module, so
this follows whatever the pinned release declares rather than a copied list.
"""

from pathlib import Path

from test_mock_evaluator_cards import mock_report

SRC = Path(__file__).resolve().parents[1] / "src" / "livingproof_capability_report"


def test_src_does_not_name_the_mock_evaluators(tmp_path):
    value, identities = mock_report(tmp_path)
    advisory = value["source_bundle"]["assessment"]["advisory_results"]
    names = set(identities) | {"livingproof_evaluator_mock", "livingproof-evaluator-mock"}
    for document in advisory.values():
        title = document.get("descriptor", {}).get("title")
        if title:
            names.add(title)
    assert identities == ["mock-evaluator-a", "mock-evaluator-b"]
    found = [
        (path.relative_to(SRC).as_posix(), name)
        for path in sorted(SRC.rglob("*"))
        if path.is_file() and path.suffix in {".py", ".json", ".css", ".html", ".js"}
        for name in sorted(names)
        if name.lower() in path.read_text(encoding="utf-8").lower()
    ]
    assert found == []
