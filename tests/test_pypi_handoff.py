"""Trusted handoff decisions are checked without contacting GitHub or PyPI."""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import pypi_handoff as handoff  # noqa: E402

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

    def api(args, **_kwargs):
        assert args[:2] == ['gh', 'api']
        assert args[2].startswith(f'repos/{handoff.REPOSITORY}')
        path = args[2].removeprefix(f'repos/{handoff.REPOSITORY}').removeprefix('/')
        return json.dumps(responses[path]).encode()

    monkeypatch.setattr(handoff.subprocess, 'check_output', api)
    handoff.main()
    assert output.read_text() == f'tag=v{VERSION}\n'




# v5.0.17 (Verify 47244667605): publish-release succeeded and the publish step
# succeeded, but identify-release (queue run 47246551036) raised CheckError at
# source_release_step. The queue started a few seconds after the Verify run
# completed. Replaying the same lookup later accepts the run; the list-jobs
# payload is the field that can omit steps at that moment. The job-by-id
# payload still has the step.
V5017_JOB_ID = 144748815404
V5017_JOB_PATH = f'actions/jobs/{V5017_JOB_ID}'
V5017_PUBLISH_STEPS = [
    {'name': 'Set up job', 'status': 'completed', 'conclusion': 'success'},
    {
        'name': handoff.PUBLISH_STEP, 'status': 'completed', 'conclusion': 'success',
        'number': 11, 'started_at': '2026-12-04T01:43:43Z',
        'completed_at': '2026-12-04T01:44:10Z',
    },
    {'name': 'Post ' + handoff.PUBLISH_STEP, 'status': 'completed', 'conclusion': 'success'},
]


def _v5017_jobs(responses, steps):
    responses[JOBS_PATH] = {
        'total_count': 3,
        'jobs': [
            {'name': 'verify (amd64, ubuntu-24.04)', 'status': 'completed', 'conclusion': 'success'},
            {
                'id': V5017_JOB_ID, 'name': 'publish-release',
                'status': 'completed', 'conclusion': 'success', 'steps': steps,
            },
            {
                'name': 'Optional Debian verification (amd64)',
                'status': 'completed', 'conclusion': 'failure',
            },
        ],
    }
    responses[V5017_JOB_PATH] = {
        'id': V5017_JOB_ID, 'name': 'publish-release',
        'status': 'completed', 'conclusion': 'success', 'steps': V5017_PUBLISH_STEPS,
    }
    artifacts = responses[f'actions/runs/{SOURCE}/artifacts?per_page=100']
    for item in artifacts['artifacts']:
        item['name'] = item['name'].replace(VERSION, '5.0.17')


def test_v5017_list_jobs_without_steps_still_accepts_the_published_release(responses):
    _v5017_jobs(responses, steps=[])
    assert handoff.discover(responses.__getitem__, SOURCE, ATTEMPT, SHA) == 'v5.0.17'


def test_v5017_omitted_steps_field_still_accepts_the_published_release(responses):
    _v5017_jobs(responses, steps=[])
    del responses[JOBS_PATH]['jobs'][1]['steps']
    step = handoff.source_release_step(responses.__getitem__, SOURCE, ATTEMPT, SHA)
    assert step['name'] == handoff.PUBLISH_STEP
    assert step['conclusion'] == 'success'


def test_successful_job_still_rejected_when_the_publish_step_failed(responses):
    _v5017_jobs(responses, steps=[{
        'name': handoff.PUBLISH_STEP, 'status': 'completed', 'conclusion': 'failure',
    }])
    responses[V5017_JOB_PATH]['steps'] = list(responses[JOBS_PATH]['jobs'][1]['steps'])
    with pytest.raises(handoff.CheckError, match='did not successfully publish'):
        handoff.source_release_step(responses.__getitem__, SOURCE, ATTEMPT, SHA)
