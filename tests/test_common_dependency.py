# SPDX-License-Identifier: Apache-2.0
"""Keep runtime compatibility separate from the tested packaging selection."""
import runpy
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_common_selection_and_runtime_contract():
    project = tomllib.loads((ROOT / 'pyproject.toml').read_text())
    assert 'livingproof-common' in project['project']['dependencies']
    fetcher = runpy.run_path(str(ROOT / 'tools/fetch_common.py'))
    wheel = fetcher['WHEEL']
    build_common, = [item for item in project['build-system']['requires']
                     if item.startswith('livingproof-common')]
    assert build_common == 'livingproof-common'
    assert 'livingproof-common' not in project['tool']['uv']['sources']
    assert fetcher['COMMON']['source'] == {'registry': 'https://pypi.org/simple'}
    assert wheel['url'].startswith('https://files.pythonhosted.org/')
    assert fetcher['DEB_BASE'].endswith(f"/v{fetcher['COMMON']['version']}/")
    assert wheel['hash'] == 'sha256:' + fetcher['FILES'][fetcher['WHEEL_NAME']]
    assert f"python3-livingproof-common_{fetcher['COMMON']['version']}_all.deb" in fetcher['FILES']


def test_staging_uses_locked_wheel_and_matching_upstream_debian(tmp_path, monkeypatch):
    import hashlib
    import io
    import pytest

    fetcher = runpy.run_path(str(ROOT / 'tools/fetch_common.py'))
    namespace = fetcher['fetch'].__globals__
    wheel_name = fetcher['WHEEL_NAME']
    deb_name, = [name for name in fetcher['FILES'] if name.endswith('.deb')]
    contents = {wheel_name: b'wheel fixture', deb_name: b'deb fixture'}
    monkeypatch.setitem(namespace, 'FILES', {
        name: hashlib.sha256(data).hexdigest() for name, data in contents.items()})
    calls = []

    def download(url, timeout):
        assert timeout == 60
        calls.append(url)
        return io.BytesIO(contents[url.rsplit('/', 1)[1]])

    monkeypatch.setitem(namespace, 'urlopen', download)
    fetcher['fetch'](tmp_path)
    assert calls == [fetcher['WHEEL']['url'], fetcher['DEB_BASE'] + deb_name]
    fetcher['fetch'](tmp_path)
    assert len(calls) == 2  # verified cached bytes do not fetch again
    (tmp_path / wheel_name).write_bytes(b'tampered')
    with pytest.raises(ValueError, match='checksum mismatch'):
        fetcher['fetch'](tmp_path)
