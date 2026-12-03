"""PyPI preparation authenticates the release run and retains the exact tested bytes."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tomllib
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
spec = importlib.util.spec_from_file_location('pypi_preparation', ROOT / 'tools/prepare_pypi.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
from guidelines_pin import load_workflow  # noqa: E402
VERSION = '4.0.21'
COMMIT = 'a' * 40
PUBLICATION_STEP = {
    'started_at': '2026-12-01T23:59:59Z', 'completed_at': '2026-12-02T00:00:02Z',
}
LOCK = tomllib.loads((ROOT / 'uv.lock').read_text())
COMMON, = [p for p in LOCK['package'] if p['name'] == 'livingproof-common']
COMMON_REQUIREMENT = f"livingproof-common>={COMMON['version']}"


@pytest.fixture
def release(tmp_path):
    directory = tmp_path / 'inputs'
    directory.mkdir()
    wheel = directory / f'livingproof_capability_report-{VERSION}-py3-none-any.whl'
    write_wheel(wheel)
    source = directory / f'livingproof_capability_report-{VERSION}.tar.gz'
    write_source(source)
    files = [wheel, source]
    sums = directory / 'SHA256SUMS'
    sums.write_text(''.join(f'{module.sha256(p)}  {p.name}\n' for p in files))
    record = {'tag_name': f'v{VERSION}', 'immutable': True, 'draft': False,
              'prerelease': False, 'published_at': '2026-12-02T00:00:00Z',
              'assets': [{'name': p.name, 'state': 'uploaded',
                          'digest': 'sha256:' + module.sha256(p)} for p in [*files, sums]]}
    responses = {f'git/ref/tags/v{VERSION}': {'ref': f'refs/tags/v{VERSION}',
                 'object': {'type': 'commit', 'sha': COMMIT}},
                 f'releases/tags/v{VERSION}': record, 'releases/latest': record,
                 f'compare/{COMMIT}...main': {'status': 'ahead'}}
    return directory, tmp_path / 'pypi-dist', responses, wheel, source


def write_wheel(wheel, common=COMMON_REQUIREMENT):
    with zipfile.ZipFile(wheel, 'w') as archive:
        archive.writestr('livingproof_capability_report/_build_provenance.json', json.dumps({
            'distribution': 'livingproof-capability-report', 'package_version': VERSION,
            'identity': {'commit': COMMIT, 'base_version': VERSION, 'distance': 0,
                         'state': 'clean', 'history': 'tagged'}}))
        archive.writestr(f'livingproof_capability_report-{VERSION}.dist-info/METADATA',
                         'Metadata-Version: 2.4\nName: livingproof-capability-report\n'
                         f'Version: {VERSION}\nRequires-Dist: {common}\n')


def write_source(path, common=COMMON_REQUIREMENT):
    content = (f'[build-system]\nrequires = ["{common}"]\n'
               f'[project]\ndependencies = ["{COMMON_REQUIREMENT}"]\n').encode()
    with tarfile.open(path, 'w:gz') as archive:
        member = tarfile.TarInfo(f'livingproof_capability_report-{VERSION}/pyproject.toml')
        member.size = len(content)
        archive.addfile(member, io.BytesIO(content))


def test_exact_preparation_does_not_rebuild(release):
    directory, output, responses, wheel, source = release
    checksums = module.prepare(directory, output, VERSION, COMMIT, responses.__getitem__, PUBLICATION_STEP)
    assert set(p.name for p in output.iterdir()) == {wheel.name, source.name}
    for path in [wheel, source]:
        assert (output / path.name).read_bytes() == path.read_bytes()
        assert f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}' in checksums


@pytest.mark.parametrize('fault', ['mutable', 'draft', 'tag', 'off-main', 'tamper',
                                  'missing', 'symlink', 'source-digest', 'old-common', 'old-wheel-common', 'alternate-publication'])
def test_refusal_leaves_no_upload_directory(release, fault):
    directory, output, responses, wheel, source = release
    record = responses[f'releases/tags/v{VERSION}']
    if fault == 'mutable':
        record['immutable'] = False
    elif fault == 'draft':
        record['draft'] = True
    elif fault == 'tag':
        responses[f'git/ref/tags/v{VERSION}']['object']['sha'] = 'b' * 40
    elif fault == 'off-main':
        responses[f'compare/{COMMIT}...main']['status'] = 'diverged'
    elif fault == 'tamper':
        source.write_bytes(b'bad')
    elif fault == 'missing':
        source.unlink()
    elif fault == 'symlink':
        source.unlink()
        source.symlink_to(wheel.name)
    elif fault == 'alternate-publication':
        record['published_at'] = '2026-12-02T00:00:03Z'
    elif fault == 'source-digest':
        record['assets'][1]['digest'] = 'sha256:' + '0' * 64
    else:
        url = 'livingproof-common @ https://example.invalid/common.whl'
        if fault == 'old-wheel-common':
            write_wheel(wheel, url)
        else:
            write_source(source, url)
        sums = directory / 'SHA256SUMS'
        sums.write_text(''.join(f'{module.sha256(p)}  {p.name}\n' for p in [wheel, source]))
        record['assets'][0]['digest'] = 'sha256:' + module.sha256(wheel)
        record['assets'][1]['digest'] = 'sha256:' + module.sha256(source)
        record['assets'][2]['digest'] = 'sha256:' + module.sha256(sums)
    with pytest.raises((ValueError, module.CheckError, FileNotFoundError)):
        module.prepare(directory, output, VERSION, COMMIT, responses.__getitem__, PUBLICATION_STEP)
    assert not output.exists()


@pytest.mark.parametrize('bumped', [False, True])
def test_bot_only_readonly_preparation_and_repository_local_oidc(bumped):
    workflow = load_workflow(ROOT / '.github/workflows/publish-pypi.yml', bumped)
    trigger = workflow.get('on', workflow.get(True))
    assert set(trigger) == {'workflow_dispatch'}
    assert set(trigger['workflow_dispatch']['inputs']) == {
        'release_tag', 'source_sha', 'release_run_id',
    }
    assert workflow['run-name'] == 'PyPI ${{ inputs.release_tag }} @ ${{ inputs.source_sha }}'
    assert workflow['permissions'] == {}
    prepare = workflow['jobs']['prepare']
    assert "github.ref == 'refs/heads/main'" in prepare['if']
    assert 'github.ref_protected' in prepare['if']
    assert "github.actor == 'github-actions[bot]'" in prepare['if']
    assert module.REPOSITORY in prepare['if']
    assert prepare['permissions'] == {'actions': 'read', 'contents': 'read'}
    publish = workflow['jobs']['publish']
    assert publish['needs'] == 'prepare'
    assert publish['environment'] == 'pypi'
    assert publish['permissions'] == {'id-token': 'write'}
    assert publish['steps'][0]['with'] == {
        'name': '${{ needs.prepare.outputs.artifact }}', 'path': 'pypi-dist/',
    }
    assert publish['steps'][1] == {
        'uses': 'Living-Proof-Labs/collaboration-guidelines/.github/actions/verify-pypi@03e25e8967c9c9ba482cc2742040348988081bca',
        'with': {'checksums': '${{ needs.prepare.outputs.checksums }}'},
    }
    assert publish['steps'][2] == {
        'uses': 'pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086',
        'with': {'packages-dir': 'pypi-dist/'},
    }
    assert len(publish['steps']) == 3


def test_cli_prepares_checked_bytes_and_handoff_output(release, monkeypatch, tmp_path):
    import shutil

    directory, _, responses, wheel, source = release
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv('GITHUB_OUTPUT', str(workspace / 'outputs'))
    monkeypatch.setattr(sys, 'argv', ['prepare_pypi.py', f'v{VERSION}', COMMIT, '123'])

    def download(args, check):
        assert args[:4] == ['gh', 'release', 'download', f'v{VERSION}']
        assert args[4:6] == ['--repo', module.REPOSITORY]
        assert check is True
        for path in [wheel, source, directory / 'SHA256SUMS']:
            shutil.copyfile(path, workspace / 'artifacts/pypi-input' / path.name)

    def api(args):
        assert args[:2] == ['gh', 'api']
        return json.dumps(responses[args[2].removeprefix(f'repos/{module.REPOSITORY}/')]).encode()

    def authorize(_api, run_id, commit):
        assert (run_id, commit) == ('123', COMMIT)
        assert not (workspace / 'artifacts').exists()
        return PUBLICATION_STEP

    monkeypatch.setattr(module, 'authorize_receiver', authorize)
    monkeypatch.setattr(module.subprocess, 'run', download)
    monkeypatch.setattr(module.subprocess, 'check_output', api)
    module.main()
    assert (workspace / 'pypi-dist' / wheel.name).read_bytes() == wheel.read_bytes()
    assert (workspace / 'outputs').read_text().startswith('checksums<<CHECKSUMS\n')


@pytest.mark.parametrize('requirement', [COMMON_REQUIREMENT, COMMON_REQUIREMENT + f",<{module.Version(COMMON['version']).major + 1}",
                                        'livingproof_common~=' + COMMON['version']])
def test_accepts_ordinary_compatible_registry_requirements(requirement):
    project = {'build-system': {'requires': [requirement]},
               'project': {'dependencies': [requirement]}}
    module.check_common_requirements(project, LOCK)


@pytest.mark.parametrize('requirement', ['livingproof-common', 'livingproof-common>=0.0.1',
    'livingproof-common>=999.0.0', 'livingproof-common==' + COMMON['version'],
    'livingproof-common @ https://example.invalid/common.whl',
    COMMON_REQUIREMENT + '; python_version >= "3.11"',
    'livingproof-common[extra]>=' + COMMON['version']])
@pytest.mark.parametrize('section', ['build-system', 'project'])
def test_refuses_unsupported_common_requirement(requirement, section):
    project = {'build-system': {'requires': [COMMON_REQUIREMENT]},
               'project': {'dependencies': [COMMON_REQUIREMENT]}}
    project[section]['requires' if section == 'build-system' else 'dependencies'] = [requirement]
    with pytest.raises(module.CheckError):
        module.check_common_requirements(project, LOCK)


def test_refuses_normalized_source_override():
    project = {'build-system': {'requires': [COMMON_REQUIREMENT]},
               'project': {'dependencies': [COMMON_REQUIREMENT]},
               'tool': {'uv': {'sources': {'livingproof_common': {'git': 'https://example.invalid'}}}}}
    with pytest.raises(module.CheckError, match='overrides'):
        module.check_common_requirements(project, LOCK)


def test_cli_refuses_before_downloading_on_bad_source_run(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, 'argv', ['prepare_pypi.py', f'v{VERSION}', COMMIT, '123'])

    def authorize(_api, run_id, commit):
        raise module.CheckError(f'{run_id} is not a terminal source for {commit}')

    monkeypatch.setattr(module, 'authorize_receiver', authorize)
    with pytest.raises(module.CheckError, match='not a terminal source'):
        module.main()
    assert not list(tmp_path.iterdir())
