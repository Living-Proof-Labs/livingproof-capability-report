"""Stored advisory results must bind the trial before satisfying the site gate."""
import copy
import json
from pathlib import Path

import pytest

from livingproof_capability_report.site.assemble import check_evaluators
from livingproof_capability_report.site.common import SiteError

FIXTURE = Path(__file__).parent / 'fixtures/advisory/example-observation/result.json'


def report():
    document = json.loads(FIXTURE.read_bytes())
    document['advisory']['trials'] = [{'index': 1, 'observation_sha256': 'a' * 64}]
    return {
        'summaries': [{'result_ids': ['synthetic-trial']}],
        'source_bundle_sha256': 'b' * 64,
        'source_bundle': {
            'results': [{'id': 'synthetic-trial', 'evidence': [{'sha256': 'a' * 64}]}],
            'assessment': {'advisory_results': {'example-observation': document}},
        }
    }


def advisory(value):
    return value['source_bundle']['assessment']['advisory_results']['example-observation']


def test_synthetic_trial_bound_advisory_is_accepted_without_modification():
    value = report()
    before = copy.deepcopy(value)
    assert not value['source_bundle']['results'][0].get('evaluator_results')
    check_evaluators(value, FIXTURE)
    assert value == before


@pytest.mark.parametrize('failure', [
    'missing', 'descriptor', 'unbound', 'no-trials', 'empty', 'bool-index',
    'duplicate', 'unsafe-copy', 'uncovered', 'ambiguous', 'malformed-graded',
])
def test_invalid_or_unbound_advisory_does_not_cover_trial(failure):
    value = report()
    result = value['source_bundle']['results'][0]
    doc = advisory(value)
    if failure == 'missing':
        value['source_bundle']['assessment'].pop('advisory_results')
    elif failure == 'descriptor':
        doc.pop('descriptor')
    elif failure == 'unbound':
        doc['advisory']['trials'][0]['observation_sha256'] = '0' * 64
    elif failure == 'no-trials':
        doc['advisory'].pop('trials')
    elif failure == 'empty':
        doc['advisory']['trials'] = []
    elif failure == 'bool-index':
        doc['advisory']['trials'][0]['index'] = True
    elif failure == 'duplicate':
        doc['advisory']['trials'].append(copy.deepcopy(doc['advisory']['trials'][0]))
    elif failure == 'unsafe-copy':
        doc['advisory']['summary'] = '<script>bad</script>'
    elif failure in ('uncovered', 'ambiguous'):
        other = dict(copy.deepcopy(result), id='other')
        if failure == 'uncovered':
            other['evidence'] = []
        value['source_bundle']['results'].append(other)
    elif failure == 'malformed-graded':
        result['evaluator_results'] = {'bad': True}
    with pytest.raises(SiteError):
        check_evaluators(value, FIXTURE)


def test_distinct_indices_cannot_claim_the_same_observation_result():
    value = report()
    advisory(value)['advisory']['trials'].append(
        {'index': 2, 'observation_sha256': 'a' * 64}
    )
    with pytest.raises(SiteError, match="same result twice"):
        check_evaluators(value, FIXTURE)


def test_independent_advisory_evaluators_can_cover_the_same_trial():
    value = report()
    second = copy.deepcopy(advisory(value))
    second['evaluator']['id'] = 'another-observation'
    value['source_bundle']['assessment']['advisory_results']['another-observation'] = second
    check_evaluators(value, FIXTURE)
