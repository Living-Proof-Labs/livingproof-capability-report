"""Authenticate the protected-main Reporter release run before dispatch or upload."""
import json
import os
import re
import subprocess
import sys
import time

from post_release import CheckError, SEMVER, SHA

REPOSITORY = 'Living-Proof-Labs/livingproof-capability-report'
REPOSITORY_ID = 1432626863
VERIFY = '.github/workflows/verify.yml'
QUEUE = '.github/workflows/queue-pypi.yml'
UTC_SECOND = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z')
RUN_ID = re.compile(r'[1-9][0-9]{0,19}')
QUEUE_TITLE = re.compile(
    r'Queue PyPI from Verify ([1-9][0-9]{0,19}) attempt ([1-9][0-9]{0,19}) @ ([a-f0-9]{40})',
)
PUBLISH_STEP = 'Attach assets, publish draft release, and verify public downloads'

# One transient 5xx or connection error from the GitHub API must not drop a release (#324).
GITHUB_API_ATTEMPTS = 4
GITHUB_API_BACKOFF = (1, 2, 4)
HTTP_STATUS = re.compile(r'HTTP[ /]([1-9][0-9]{2})')
TRANSIENT_STATUS = frozenset({500, 502, 503, 504})
CONNECTION_ERROR = re.compile(
    r'connection (reset|refused|aborted|timed out)|broken pipe|i/o timeout|'
    r'dial tcp|network is unreachable|temporary failure in name resolution|'
    r'tls handshake timeout|reset by peer|unexpected EOF|no such host|'
    r'server closed the connection|timeout awaiting response',
    re.I,
)


def _process_output(error):
    parts = []
    for data in (getattr(error, 'stderr', None), getattr(error, 'stdout', None)):
        if not data:
            continue
        parts.append(data.decode() if isinstance(data, (bytes, bytearray)) else data)
    return '\n'.join(parts).strip() or str(error)


def transient_github_error(error):
    if isinstance(error, CheckError):
        return False
    if isinstance(error, (ConnectionError, TimeoutError, subprocess.TimeoutExpired)):
        return True
    if not isinstance(error, subprocess.CalledProcessError):
        return False
    text = _process_output(error)
    statuses = [int(code) for code in HTTP_STATUS.findall(text)]
    if statuses:
        return all(code in TRANSIENT_STATUS for code in statuses)
    return bool(CONNECTION_ERROR.search(text))


def gh_api(path, sleep=time.sleep):
    root = f'repos/{REPOSITORY}'
    request = f'{root}/{path}' if path else root
    last_error = None
    for attempt in range(GITHUB_API_ATTEMPTS):
        try:
            return json.loads(subprocess.check_output(['gh', 'api', request], stderr=subprocess.PIPE))
        except (subprocess.CalledProcessError, ConnectionError, TimeoutError,
                subprocess.TimeoutExpired) as error:
            last_error = error
            if not transient_github_error(error) or attempt + 1 == GITHUB_API_ATTEMPTS:
                break
            delay = GITHUB_API_BACKOFF[min(attempt, len(GITHUB_API_BACKOFF) - 1)]
            print(
                f'pypi_handoff: transient GitHub API error for {path!r}, retrying in {delay}s '
                f'(attempt {attempt + 2}/{GITHUB_API_ATTEMPTS}): {_process_output(error)}',
                file=sys.stderr,
            )
            sleep(delay)
    if transient_github_error(last_error):
        raise RuntimeError(
            f'GitHub API request failed after {GITHUB_API_ATTEMPTS} attempts: '
            f'{_process_output(last_error)}'
        ) from last_error
    raise last_error


def own_repository(repository):
    return repository.get('full_name') == REPOSITORY and repository.get('id') == REPOSITORY_ID


def assert_public_repo(api):
    repository = api('')
    if (not own_repository(repository) or repository.get('visibility') != 'public'
            or repository.get('private') is not False or repository.get('fork') is not False
            or repository.get('default_branch') != 'main'):
        raise CheckError('Expected the original public Reporter repository on main')


def check_run(run, run_id, path, event):
    if not RUN_ID.fullmatch(run_id):
        raise CheckError('Expected an exact positive GitHub Actions run ID')
    if (str(run.get('id')) != run_id or run.get('path') != path or run.get('event') != event
            or run.get('head_branch') != 'main' or not own_repository(run.get('repository') or {})
            or not own_repository(run.get('head_repository') or {})):
        raise CheckError(f'Expected the same-repository main {event} run of {path}')


def members(response, field):
    items = response[field]
    if response.get('total_count') != len(items) or len(items) > 100:
        raise CheckError(f'Incomplete GitHub {field} list')
    return items


def publish_steps(job):
    return [step for step in (job.get('steps') or ()) if step.get('name') == PUBLISH_STEP]


def successful_publish_step(steps):
    if (len(steps) == 1 and steps[0].get('status') == 'completed'
            and steps[0].get('conclusion') == 'success'):
        return steps[0]
    return None


def source_release_step(api, run_id, attempt, commit):
    if not RUN_ID.fullmatch(run_id) or not RUN_ID.fullmatch(attempt) or not SHA.fullmatch(commit):
        raise CheckError('Expected the exact source run ID, attempt and SHA')
    path = f'actions/runs/{run_id}/attempts/{attempt}'
    run = api(path)
    check_run(run, run_id, VERIFY, 'push')
    if (str(run.get('run_attempt')) != attempt or run.get('head_sha') != commit
            or run.get('status') != 'completed' or run.get('conclusion') != 'success'):
        raise CheckError('The exact source Verify attempt must already have completed successfully')
    jobs = members(api(f'{path}/jobs?per_page=100'), 'jobs')
    publishers = [job for job in jobs if job.get('name') == 'publish-release']
    if len(publishers) != 1 or publishers[0].get('status') != 'completed':
        raise CheckError('Expected one terminal GitHub release job in the source run')
    publication = publishers[0]
    if publication.get('conclusion') == 'skipped':
        return None  # Successful Verify run, but no release was due.
    if publication.get('conclusion') != 'success':
        raise CheckError('The source run did not successfully publish and verify a GitHub release')
    steps = publish_steps(publication)
    step = successful_publish_step(steps)
    # List-jobs may omit steps just after the workflow_run trigger. The job
    # payload includes them. A listed, unsuccessful publish step is final.
    if step is None and not steps:
        job_id = publication.get('id')
        if job_id is not None:
            step = successful_publish_step(publish_steps(api(f'actions/jobs/{job_id}')))
    if step is None:
        raise CheckError('The source run did not successfully publish and verify a GitHub release')
    return step


def check_release_time(release, publication_step):
    times = (publication_step.get('started_at'), release.get('published_at'),
             publication_step.get('completed_at'))
    if (not all(isinstance(ts, str) and UTC_SECOND.fullmatch(ts) for ts in times)
            or not times[0] <= times[1] <= times[2]):
        raise CheckError('GitHub release publication time does not belong to the verified source step')


def discover(api, run_id, attempt, commit):
    assert_public_repo(api)
    if source_release_step(api, run_id, attempt, commit) is None:
        return ''
    artifacts = members(api(f'actions/runs/{run_id}/artifacts?per_page=100'), 'artifacts')
    names = [a.get('name', '') for a in artifacts if a.get('expired') is False]
    versions = [name.removeprefix('registry-') for name in names if name.startswith('registry-')]
    if len(versions) != 1 or not SEMVER.fullmatch(versions[0]) or versions[0] == '0.0.0':
        raise CheckError('Expected exactly one stable release version in the verified run metadata')
    version = versions[0]
    if any(names.count(f'release-packages-{version}-{arch}') != 1 for arch in ('amd64', 'arm64')):
        raise CheckError('Expect both native release package records from the same run')
    return f'v{version}'


def authorize_receiver(api, handoff_run_id, commit):
    assert_public_repo(api)
    if not RUN_ID.fullmatch(handoff_run_id) or not SHA.fullmatch(commit):
        raise CheckError('Expected the exact handoff run ID and SHA')
    queue = api(f'actions/runs/{handoff_run_id}')
    check_run(queue, handoff_run_id, QUEUE, 'workflow_run')
    match = QUEUE_TITLE.fullmatch(queue.get('display_title', ''))
    if not match or match[3] != commit:
        raise CheckError('The trusted handoff run does not name this exact Verify source')
    publication_step = source_release_step(api, match[1], match[2], commit)
    if publication_step is None:
        raise CheckError('The exact source Verify run did not publish a GitHub release')
    return publication_step


def main():
    run_id, attempt, commit = sys.argv[1:]
    tag = discover(gh_api, run_id, attempt, commit)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
        stream.write(f'tag={tag}\n')


if __name__ == '__main__':
    main()
