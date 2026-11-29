"""Advisory-only presentation does not invent an evaluator to hold run details."""
import copy
from livingproof_capability_report.evaluators import summary_front
from test_site_advisory_only import report


def test_advisory_only_keeps_lossless_run_details_outside_tabs():
    value = report()
    before = copy.deepcopy(value)
    body = "<section id='original-pins'><p>Exact run evidence</p></section>"
    html = summary_front(value, body)
    assert '<h4>Example observation</h4>' in html
    assert '<h4>Evaluator</h4>' not in html
    assert html.count(body) == 1
    assert html.count('<summary>Run details</summary>') == 1
    assert html.index('<summary>Run details</summary>') > html.rindex("role='tabpanel'")
    assert value == before


def test_no_evaluator_fallback_is_preserved():
    value = report()
    value['source_bundle']['assessment'].pop('advisory_results')
    html = summary_front(value, '<p>Run evidence</p>')
    assert '<h4>Evaluator</h4>' in html
    assert '<summary>Run details</summary>' not in html
    assert html.count('<p>Run evidence</p>') == 1
