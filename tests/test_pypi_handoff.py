"""Trusted handoff decisions are checked without contacting GitHub or PyPI."""
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import pypi_handoff as handoff  # noqa: E402
from guidelines_pin import load_workflow, without_release  # noqa: E402

SHA = 'a' * 40
SOURCE = '123'
ATTEMPT = '1'
ATTEMPT_PATH = f'actions/runs/{SOURCE}/attempts/{ATTEMPT}'
JOBS_PATH = f'{ATTEMPT_PATH}/jobs?per_page=100'
QUEUE = '456'
VERSION = '4.0.22'
REPOSITORY = {
    'id': handoff.REPOSITORY_ID, 'full_name': handoff.REPOSITORY, 'visibility': 'public',
    'private': False, 'fork': False, 'default_branch': 'main',
}


def run(run_id, workflow, event, **fields):
    return {
        'id': int(run_id), 'path': workflow, 'event': event, 'head_branch': 'main',
        'repository': REPOSITORY, 'head_repository': REPOSITORY,
        **fields,
    }


@pytest.fixture
def responses():
    release = {
        'name': 'publish-release', 'status': 'completed', 'conclusion': 'success',
        'steps': [{'name': handoff.PUBLISH_STEP, 'status': 'completed', 'conclusion': 'success'}],
    }
    return {
        '': REPOSITORY,
        f'actions/runs/{QUEUE}': run(
            QUEUE, handoff.QUEUE, 'workflow_run', status='in_progress',
            display_title=f'Queue PyPI from Verify {SOURCE} attempt {ATTEMPT} @ {SHA}',
        ),
        ATTEMPT_PATH: run(
            SOURCE, handoff.VERIFY, 'push', status='completed',
            conclusion='success', head_sha=SHA, run_attempt=int(ATTEMPT),
        ),
        JOBS_PATH: {
            'total_count': 1, 'jobs': [release],
        },
        f'actions/runs/{SOURCE}/artifacts?per_page=100': {
            'total_count': 3,
            'artifacts': [
                {'name': f'registry-{VERSION}', 'expired': False},
                {'name': f'release-packages-{VERSION}-amd64', 'expired': False},
                {'name': f'release-packages-{VERSION}-arm64', 'expired': False},
            ],
        },
    }


def test_terminal_verified_run_selects_only_its_original_stable_release(responses):
    assert handoff.discover(responses.__getitem__, SOURCE, ATTEMPT, SHA) == f'v{VERSION}'


def test_receiver_authenticates_exact_source_without_waiting_for_queue_or_artifacts(responses):
    del responses[f'actions/runs/{SOURCE}/artifacts?per_page=100']
    publication = handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)
    assert publication['name'] == handoff.PUBLISH_STEP



def test_delayed_receiver_rerun_uses_the_original_success_not_latest_failure(responses):
    later = {**responses[ATTEMPT_PATH], 'run_attempt': 2, 'conclusion': 'failure'}
    responses[f'actions/runs/{SOURCE}'] = later
    responses[f'actions/runs/{SOURCE}/attempts/2'] = later
    del responses[f'actions/runs/{SOURCE}/artifacts?per_page=100']
    calls = []

    def api(path):
        calls.append(path)
        return responses[path]

    handoff.authorize_receiver(api, QUEUE, SHA)
    assert calls == ['', f'actions/runs/{QUEUE}', ATTEMPT_PATH, JOBS_PATH]


def test_later_success_does_not_rescue_an_original_failed_attempt(responses):
    later = {**responses[ATTEMPT_PATH], 'run_attempt': 2}
    responses[f'actions/runs/{SOURCE}'] = later
    responses[f'actions/runs/{SOURCE}/attempts/2'] = later
    responses[ATTEMPT_PATH]['conclusion'] = 'failure'
    with pytest.raises(handoff.CheckError, match='exact source Verify attempt'):
        handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)


@pytest.mark.parametrize('change', [
    {'event': 'pull_request'}, {'path': handoff.QUEUE}, {'head_branch': 'dev'},
    {'head_sha': 'b' * 40}, {'status': 'in_progress'}, {'conclusion': 'failure'}, {'run_attempt': 2},
    {'head_repository': {'full_name': handoff.REPOSITORY, 'id': 42}},
])
def test_receiver_refuses_source_alternates_and_later_success_cannot_erase_early_start(responses, change):
    responses[ATTEMPT_PATH].update(change)
    with pytest.raises(handoff.CheckError):
        handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)


@pytest.mark.parametrize('change', [
    {'path': handoff.VERIFY}, {'event': 'workflow_dispatch'}, {'id': 123},
    {'display_title': 'Queue PyPI from Verify 123 attempt 1 @ ' + 'b' * 40},
    {'display_title': 'Queue PyPI from Verify +123 attempt 1 @ ' + SHA},
    {'display_title': 'Queue PyPI from Verify 123 attempt 0 @ ' + SHA},
    {'display_title': 'Queue PyPI from Verify 123 @ ' + SHA},
    {'head_repository': {'full_name': handoff.REPOSITORY, 'id': 42}},
])
def test_receiver_refuses_untrusted_handoff_run(responses, change):
    responses[f'actions/runs/{QUEUE}'].update(change)
    with pytest.raises(handoff.CheckError):
        handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)


def test_verification_without_a_release_does_not_dispatch_and_cannot_authorize(responses):
    [release] = responses[JOBS_PATH]['jobs']
    release['conclusion'] = 'skipped'
    del responses[f'actions/runs/{SOURCE}/artifacts?per_page=100']
    assert handoff.discover(responses.__getitem__, SOURCE, ATTEMPT, SHA) == ''
    with pytest.raises(handoff.CheckError, match='did not publish'):
        handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)


@pytest.mark.parametrize('change', [
    {'status': 'in_progress'}, {'conclusion': 'failure'}, {'steps': []},
    {'steps': [{'name': handoff.PUBLISH_STEP, 'status': 'completed', 'conclusion': 'failure'}]},
])
def test_requires_successful_release_step_not_only_successful_run(responses, change):
    [release] = responses[JOBS_PATH]['jobs']
    release.update(change)
    with pytest.raises(handoff.CheckError):
        handoff.discover(responses.__getitem__, SOURCE, ATTEMPT, SHA)


@pytest.mark.parametrize('change', [
    {'visibility': 'private', 'private': True}, {'visibility': 'internal'}, {'fork': True},
    {'visibility': None}, {'id': 42},
])
def test_refuses_nonpublic_or_alternate_repositories(responses, change):
    responses[''] = {**REPOSITORY, **change}
    with pytest.raises(handoff.CheckError, match='original public'):
        handoff.authorize_receiver(responses.__getitem__, QUEUE, SHA)


@pytest.mark.parametrize('change', [
    {'expired': True}, {'name': f'registry-{VERSION}-rc.1'},
    {'name': 'registry-0.0.0'}, {'name': 'release-packages-other-amd64'},
])
def test_discovery_refuses_missing_or_invalid_release_metadata(responses, change):
    first, *_ = responses[f'actions/runs/{SOURCE}/artifacts?per_page=100']['artifacts']
    first.update(change)
    with pytest.raises(handoff.CheckError):
        handoff.discover(responses.__getitem__, SOURCE, ATTEMPT, SHA)


def test_queue_cli_outputs_tag_using_only_same_repo_rest_metadata(tmp_path, monkeypatch, responses):
    output = tmp_path / 'github-output'
    monkeypatch.setattr(sys, 'argv', ['pypi_handoff.py', SOURCE, ATTEMPT, SHA])
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))

    def api(args):
        assert args[:2] == ['gh', 'api']
        assert args[2].startswith(f'repos/{handoff.REPOSITORY}')
        path = args[2].removeprefix(f'repos/{handoff.REPOSITORY}').removeprefix('/')
        return json.dumps(responses[path]).encode()

    monkeypatch.setattr(handoff.subprocess, 'check_output', api)
    handoff.main()
    assert output.read_text() == f'tag=v{VERSION}\n'


@pytest.mark.parametrize('bumped', [False, True])
def test_queue_workflow_has_narrow_event_and_checkout_free_dispatch_job(bumped):
    workflow = load_workflow(ROOT / handoff.QUEUE, bumped)
    assert workflow['run-name'] == (
        'Queue PyPI from Verify ${{ github.event.workflow_run.id }} '
        'attempt ${{ github.event.workflow_run.run_attempt }} @ ${{ github.event.workflow_run.head_sha }}'
    )
    receiver = yaml.safe_load((ROOT / handoff.VERIFY).read_text())
    assert workflow.get('on', workflow.get(True)) == {'workflow_run': {
        'workflows': [receiver['name']], 'branches': ['main'], 'types': ['completed'],
    }}
    assert workflow['permissions'] == {}
    identify = workflow['jobs']['identify-release']
    for rule in (handoff.REPOSITORY, handoff.VERIFY, 'github.ref_protected', "== 'success'",
                 "== 'push'", "== 'completed'", 'head_repository.full_name == github.repository'):
        assert rule in identify['if']
    assert identify['permissions'] == {'actions': 'read', 'contents': 'read'}
    assert identify['steps'][0]['with'] == {
        'ref': '${{ github.sha }}', 'persist-credentials': False,
    }
    assert identify['steps'][1]['env']['SOURCE_ATTEMPT'] == '${{ github.event.workflow_run.run_attempt }}'
    dispatch = workflow['jobs']['queue-pypi']
    assert dispatch['needs'] == 'identify-release'
    assert dispatch['permissions'] == {'actions': 'write', 'contents': 'read'}
    assert [without_release(step) for step in dispatch['steps']] == [{
        'uses': 'Living-Proof-Labs/collaboration-guidelines/.github/actions/dispatch-pypi',
        'with': {'tag': '${{ needs.identify-release.outputs.tag }}',
                 'source-sha': '${{ github.event.workflow_run.head_sha }}'},
    }]
    assert any(step.get('name') == handoff.PUBLISH_STEP
               for step in receiver['jobs']['publish-release']['steps'])
