"""Stage only authenticated, released Reporter bytes for a separate OIDC job."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tomllib

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from docs_delivery import released_wheel
from post_release import CheckError, SHA, check_release, parse_version, read_sums, sha256

REPOSITORY = 'Living-Proof-Labs/livingproof-capability-report'


def check_common_requirements(project, lock):
    common, = [p for p in lock['package'] if p['name'] == 'livingproof-common']
    supported = Version(common['version'])
    sources = project.get('tool', {}).get('uv', {}).get('sources', {})
    if any(canonicalize_name(name) == 'livingproof-common' for name in sources):
        raise CheckError('Common source overrides are not eligible for PyPI publication')
    for entries in (project['build-system']['requires'], project['project']['dependencies']):
        requirements = [Requirement(entry) for entry in entries]
        matches = [r for r in requirements if canonicalize_name(r.name) == 'livingproof-common']
        if len(matches) != 1:
            raise CheckError('Expected one Common registry requirement in build and runtime')
        requirement = matches[0]
        floors = [Version(s.version) for s in requirement.specifier if s.operator in ('>=', '~=')]
        if (requirement.url or requirement.marker or requirement.extras or not floors
                or max(floors) < supported or supported not in requirement.specifier
                or any(s.operator in ('==', '===') for s in requirement.specifier)):
            raise CheckError('Common needs a compatible registry minimum supported by uv.lock')


def prepare(directory, output, version, commit, api):
    parse_version(version)
    if not SHA.fullmatch(commit):
        raise CheckError('Expected exact release commit')
    release = check_release(api, version, commit)
    comparison = api(f'compare/{commit}...main')
    if comparison.get('status') not in ('ahead', 'identical'):
        raise CheckError('Release commit is not on main')
    directory = Path(directory)
    output = Path(output)
    if output.exists():
        raise CheckError('Use a fresh pypi-dist directory')
    (directory / 'release.json').write_text(json.dumps(release))
    wheel = released_wheel(directory, f'v{version}', version, commit)
    source = directory / f'livingproof_capability_report-{version}.tar.gz'
    files = [wheel, source]
    sums = read_sums(directory / 'SHA256SUMS')
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise CheckError('Expected regular release distribution')
        digest = sha256(path)
        assets = [a for a in release['assets'] if a['name'] == path.name]
        if (len(assets) != 1 or assets[0].get('state') != 'uploaded'
                or assets[0].get('digest') != 'sha256:' + digest
                or sums.count((digest, path.name)) != 1
                or sum(name == path.name for _, name in sums) != 1):
            raise CheckError('Distribution differs from authenticated release checksums')
    # First PyPI release must include the separately reviewed Common migration.
    # Inspect metadata without extracting or executing the source archive.
    with tarfile.open(source) as archive:
        name = f'livingproof_capability_report-{version}/pyproject.toml'
        members = [m for m in archive.getmembers() if m.name == name]
        if len(members) != 1 or not members[0].isfile() or members[0].size > 1_000_000:
            raise CheckError('Expected one regular source pyproject.toml')
        project = tomllib.loads(archive.extractfile(members[0]).read().decode())
    lock = tomllib.loads((Path(__file__).resolve().parents[1] / 'uv.lock').read_text())
    check_common_requirements(project, lock)
    output.mkdir()
    for path in files:
        shutil.copyfile(path, output / path.name)
    return '\n'.join(f'{sha256(path)}  {path.name}' for path in files)


def main():
    version, commit = sys.argv[1:]
    parse_version(version)
    if not SHA.fullmatch(commit):
        raise CheckError('Expected exact release commit')

    def api(path):
        return json.loads(subprocess.check_output(['gh', 'api', f'repos/{REPOSITORY}/{path}']))

    directory = Path('artifacts/pypi-input')
    directory.mkdir(parents=True)
    subprocess.run(['gh', 'release', 'download', f'v{version}', '--repo', REPOSITORY,
                    '--pattern', f'livingproof_capability_report-{version}-py3-none-any.whl',
                    '--pattern', f'livingproof_capability_report-{version}.tar.gz',
                    '--pattern', 'SHA256SUMS', '--dir', str(directory)], check=True)
    checksums = prepare(directory, Path('pypi-dist'), version, commit, api)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
        stream.write('checksums<<CHECKSUMS\n' + checksums + '\nCHECKSUMS\n')


if __name__ == '__main__':
    main()
