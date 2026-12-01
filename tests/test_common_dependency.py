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
    assert build_common == ('livingproof-common @ ' + wheel['url']
                            + '#sha256=' + wheel['hash'].removeprefix('sha256:'))
    assert wheel['url'] == project['tool']['uv']['sources']['livingproof-common']['url']
    assert wheel['hash'] == 'sha256:' + fetcher['FILES'][fetcher['WHEEL_NAME']]
    assert f"python3-livingproof-common_{fetcher['COMMON']['version']}_all.deb" in fetcher['FILES']
