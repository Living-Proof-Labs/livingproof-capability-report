"""Stage the locked PyPI wheel and matching verified upstream Debian asset."""
import hashlib
import json
import re
import tomllib
from pathlib import Path
from urllib.request import urlopen

from post_release import parse_version

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = 'Living-Proof-Labs/livingproof-common'
LOCK = tomllib.loads((ROOT / 'uv.lock').read_text())
COMMON, = [package for package in LOCK['package'] if package['name'] == 'livingproof-common']
parse_version(COMMON['version'])
WHEEL, = COMMON['wheels']
WHEEL_NAME = f"livingproof_common-{COMMON['version']}-py3-none-any.whl"
DEB_NAME = f"python3-livingproof-common_{COMMON['version']}_all.deb"
BASE = f"https://github.com/{REPOSITORY}/releases/download/v{COMMON['version']}/"


def read(url):
    # No credentials or authorization headers are sent to asset hosts/redirects.
    with urlopen(url, timeout=60) as response:
        return response.read()


def validate_locked_wheel():
    if (COMMON['source'] != {'registry': 'https://pypi.org/simple'}
            or not WHEEL['url'].startswith('https://files.pythonhosted.org/')
            or WHEEL['url'].rsplit('/', 1)[1] != WHEEL_NAME
            or not re.fullmatch(r'sha256:[0-9a-f]{64}', WHEEL['hash'])):
        raise ValueError('Expected the locked public Common wheel')
def fetch_wheel(destination):
    """Obtain only the lock-selected PyPI wheel, without any GitHub request."""
    validate_locked_wheel()
    target = Path(destination) / WHEEL_NAME
    if target.is_symlink():
        raise ValueError('Common wheel must not be a symlink')
    expected = WHEEL['hash'].removeprefix('sha256:')
    content = target.read_bytes() if target.exists() else read(WHEEL['url'])
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError('Common wheel does not match the lock hash')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


def fetch(destination):
    """Verify the optional Common Debian input against GitHub release metadata."""
    validate_locked_wheel()
    release = json.loads(read(
        f"https://api.github.com/repos/{REPOSITORY}/releases/tags/v{COMMON['version']}"))
    if (release.get('immutable') is not True or release.get('draft') is not False
            or release.get('prerelease') is not False or not release.get('published_at')
            or release.get('tag_name') != f"v{COMMON['version']}"):
        raise ValueError('Expected the exact immutable stable Common release')

    def digest(name):
        assets = [a for a in release['assets'] if a.get('name') == name]
        if (len(assets) != 1 or assets[0].get('state') != 'uploaded'
                or assets[0].get('browser_download_url') != BASE + name
                or not re.fullmatch(r'sha256:[0-9a-f]{64}', assets[0].get('digest', ''))):
            raise ValueError('Missing or ambiguous authentic Common asset')
        return assets[0]['digest'].removeprefix('sha256:')

    sums = read(BASE + 'SHA256SUMS')
    if hashlib.sha256(sums).hexdigest() != digest('SHA256SUMS'):
        raise ValueError('Common checksum manifest digest mismatch')
    verified = {}
    destination = Path(destination)
    for name, url in [(WHEEL_NAME, WHEEL['url']), (DEB_NAME, BASE + DEB_NAME)]:
        expected = digest(name)
        matching = [line for line in sums.decode().splitlines()
                    if line.endswith('  ' + name)]
        if matching != [f'{expected}  {name}'] or (
                name == WHEEL_NAME and WHEEL['hash'] != 'sha256:' + expected):
            raise ValueError('Common lock, manifest and asset digests disagree')
        target = destination / name
        if target.is_symlink():
            raise ValueError('Common asset must not be a symlink')
        content = target.read_bytes() if target.exists() else read(url)
        if hashlib.sha256(content).hexdigest() != expected:
            raise ValueError('Common library release checksum mismatch: ' + name)
        verified[name] = content
    destination.mkdir(parents=True, exist_ok=True)
    for name, content in verified.items():
        (destination / name).write_bytes(content)


if __name__ == '__main__':
    fetch(ROOT / 'dist')
