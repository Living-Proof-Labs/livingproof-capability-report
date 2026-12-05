# SPDX-License-Identifier: Apache-2.0
"""Keep compatible metadata and exact locked release staging in agreement."""
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import sys
import tomllib

from packaging.requirements import Requirement
from packaging.version import Version
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))


def test_common_selection_and_runtime_contract():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text())
    runtime, = [r for r in project['project']['dependencies'] if r.startswith('livingproof-common')]
    build, = [r for r in project['build-system']['requires'] if r.startswith('livingproof-common')]
    fetcher = runpy.run_path(str(ROOT / 'tools/fetch_common.py'))
    assert runtime == build
    # The floor is a minimum at or below the lock, not a copy of it (#372).
    floor, = [Version(s.version) for s in Requirement(runtime).specifier if s.operator == '>=']
    assert floor <= Version(fetcher['COMMON']['version'])
    assert 'livingproof-common' not in project.get('tool', {}).get('uv', {}).get('sources', {})
    config = json.loads((ROOT / 'renovate.json').read_text())
    # Renovate moves Common through uv.lock; no local rule bumps the floor (#372).
    assert not [rule for rule in config.get('packageRules', [])
                if 'livingproof-common' in rule.get('matchPackageNames', [])]
    assert fetcher['COMMON']['source'] == {'registry': 'https://pypi.org/simple'}
    assert fetcher['WHEEL']['url'].startswith('https://files.pythonhosted.org/')
    assert fetcher['BASE'].endswith(f"/v{fetcher['COMMON']['version']}/")


def test_lock_only_common_bump_passes_the_release_gate():
    spec = importlib.util.spec_from_file_location('common_release_gate', ROOT / 'tools/prepare_pypi.py')
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text())
    lock = tomllib.loads((ROOT / 'uv.lock').read_text())
    common, = [p for p in lock['package'] if p['name'] == 'livingproof-common']
    locked = Version(common['version'])
    # Renovate raises only the lock; the pyproject floor stays where it is.
    common['version'] = f'{locked.major}.{locked.minor}.{locked.micro + 1}'
    gate.check_common_requirements(project, lock)
    # A floor above the lock is still refused.
    common['version'] = '0.0.1'
    with pytest.raises(gate.CheckError):
        gate.check_common_requirements(project, lock)


@pytest.fixture(params=[None, "9.9.9"])
def upstream(monkeypatch, request):
    fetcher = runpy.run_path(str(ROOT / 'tools/fetch_common.py'))
    namespace = fetcher['fetch'].__globals__
    if request.param:
        # Synthetic next lock selection: no independent Debian version/hash input.
        version = request.param
        updates = {
            'COMMON': {**fetcher['COMMON'], 'version': version},
            'WHEEL_NAME': f'livingproof_common-{version}-py3-none-any.whl',
            'DEB_NAME': f'python3-livingproof-common_{version}_all.deb',
            'BASE': f"https://github.com/{fetcher['REPOSITORY']}/releases/download/v{version}/",
        }
        updates['WHEEL'] = {**fetcher['WHEEL'],
            'url': 'https://files.pythonhosted.org/packages/fixture/' + updates['WHEEL_NAME']}
        for key, value in updates.items():
            monkeypatch.setitem(namespace, key, value)
            fetcher[key] = value
    names = [fetcher['WHEEL_NAME'], fetcher['DEB_NAME']]
    content = {names[0]: b'wheel fixture', names[1]: b'deb fixture'}
    hashes = {n: hashlib.sha256(data).hexdigest() for n, data in content.items()}
    sums = ''.join(f'{h}  {n}\n' for n, h in hashes.items()).encode()
    content['SHA256SUMS'] = sums
    record = {'tag_name': f"v{fetcher['COMMON']['version']}", 'immutable': True,
              'draft': False, 'prerelease': False, 'published_at': '2026-12-02',
              'assets': [{'name': n, 'state': 'uploaded',
                          'browser_download_url': fetcher['BASE'] + n,
                          'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}
                         for n, data in content.items()]}
    monkeypatch.setitem(namespace, 'WHEEL', {**fetcher['WHEEL'], 'hash': 'sha256:' + hashes[names[0]]})
    calls = []

    def read(url):
        calls.append(url)
        if url.startswith('https://api.github.com/'):
            return json.dumps(record).encode()
        return content[url.rsplit('/', 1)[1]]

    monkeypatch.setitem(namespace, 'read', read)
    return fetcher, record, content, calls


def test_staging_uses_lock_and_authenticated_debian_digest(upstream, tmp_path):
    fetcher, _, content, calls = upstream
    fetcher['fetch'](tmp_path)
    assert calls[-2:] == [fetcher['WHEEL']['url'], fetcher['BASE'] + fetcher['DEB_NAME']]
    assert {p.name for p in tmp_path.iterdir()} == {fetcher['WHEEL_NAME'], fetcher['DEB_NAME']}
    fetcher['fetch'](tmp_path)
    assert len(calls) == 6  # cache rechecks authenticated manifest, not asset bytes
    for name in [fetcher['WHEEL_NAME'], fetcher['DEB_NAME']]:
        assert (tmp_path / name).read_bytes() == content[name]


@pytest.mark.parametrize('fault', ['mutable', 'draft', 'tag', 'missing', 'duplicate',
                                  'url', 'manifest', 'wheel', 'deb', 'lock', 'cached'])
def test_refuses_without_writing_release_inputs(upstream, tmp_path, fault):
    fetcher, record, content, _ = upstream
    destination = tmp_path / 'dist'
    if fault == 'mutable':
        record['immutable'] = False
    elif fault == 'draft':
        record['draft'] = True
    elif fault == 'tag':
        record['tag_name'] = 'v0.0.0'
    elif fault == 'missing':
        record['assets'].pop(1)
    elif fault == 'duplicate':
        record['assets'].append(record['assets'][1])
    elif fault == 'url':
        record['assets'][1]['browser_download_url'] = 'https://example.invalid/other.deb'
    elif fault == 'manifest':
        content['SHA256SUMS'] += b'bad\n'
    elif fault in ('wheel', 'deb'):
        content[fetcher['WHEEL_NAME'] if fault == 'wheel' else fetcher['DEB_NAME']] = b'bad'
    elif fault == 'lock':
        fetcher['fetch'].__globals__['WHEEL']['hash'] = 'sha256:' + '0' * 64
    else:
        destination.mkdir()
        (destination / fetcher['WHEEL_NAME']).write_bytes(b'tampered')
    with pytest.raises(ValueError):
        fetcher['fetch'](destination)
    assert not (destination / fetcher['DEB_NAME']).exists()


def test_required_common_wheel_uses_only_pypi_and_lock_hash(upstream, tmp_path):
    fetcher, _, content, calls = upstream
    fetcher['fetch_wheel'](tmp_path)
    assert calls == [fetcher['WHEEL']['url']]
    name = fetcher['WHEEL_NAME']
    assert (tmp_path / name).read_bytes() == content[name]
    (tmp_path / name).write_bytes(b'tampered')
    with pytest.raises(ValueError, match='lock hash'):
        fetcher['fetch_wheel'](tmp_path)
    assert calls == [fetcher['WHEEL']['url']]
    assert set(p.name for p in tmp_path.iterdir()) == {name}
