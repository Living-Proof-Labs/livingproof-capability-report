"""Check a published release from the outside, right after the release run deploys it.

Each check here replaces a hand check that verification repeated after every merge:

- release: the tag resolves to the released merge commit, the GitHub Release is
  published (not draft, not pre-release) and is the repository's Latest, and the
  version is the semantic-release bump of the commits since the previous tag;
- assets: every downloaded asset is listed in SHA256SUMS, and every SHA256SUMS*
  line verifies against the downloaded bytes (and GitHub's own asset digest);
- wheel: the reporter wheel's METADATA names this package at exactly this version;
- manual: the live manual's build.json names this version, tag, commit and wheel
  digest, and its page shows the "Docs: v<version>" label (bounded retry).

Standard library only; GitHub reads go through the gh CLI with the job token.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

PACKAGE = "livingproof-capability-report"
WHEEL = "livingproof_capability_report-{version}-py3-none-any.whl"
SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile(r"[0-9a-f]{40}")
# Mirrors collaboration-guidelines' release.config.mjs (conventionalcommits preset):
# a breaking change is major, feat is minor, fix/perf and every maintenance type are
# patch, and a commit whose header is not a known type releases nothing.
PATCH_TYPES = {
    "fix",
    "perf",
    "docs",
    "chore",
    "build",
    "ci",
    "test",
    "refactor",
    "style",
    "revert",
}
HEADER = re.compile(r"^(?P<type>\w*)(?:\([^()\r\n]*\))?(?P<bang>!)?: \S")
BREAKING_NOTE = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
LEVELS = (None, "patch", "minor", "major")


class CheckError(Exception):
    """A published fact that differs from what the release run should have produced."""


def parse_version(text: str) -> tuple[int, int, int]:
    match = SEMVER.fullmatch(text)
    if not match:
        raise CheckError(f"Not a stable semantic version: {text!r}")
    return tuple(int(part) for part in match.groups())


def commit_level(message: str) -> str | None:
    header = message.split("\n", 1)[0]
    match = HEADER.match(header)
    if BREAKING_NOTE.search(message) or (match and match["bang"]):
        return "major"
    if not match:
        return None
    if match["type"] == "feat":
        return "minor"
    if match["type"] in PATCH_TYPES:
        return "patch"
    return None


def expected_level(messages: list[str]) -> str | None:
    return max((commit_level(m) for m in messages), key=LEVELS.index, default=None)


def bumped(previous: str, level: str) -> str:
    major, minor, patch = parse_version(previous)
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def check_bump(version: str, previous: str | None, messages: list[str]) -> str:
    """The version is what semantic-release must compute from these commits."""
    parse_version(version)
    level = expected_level(messages)
    if level is None:
        raise CheckError(f"v{version} was released but no commit since v{previous} releases")
    expected = bumped(previous, level) if previous else "1.0.0"
    if version != expected:
        raise CheckError(
            f"Version {version} is not the {level} bump of {previous} ({expected}) "
            f"that the {len(messages)} commit(s) since v{previous} call for"
        )
    return f"{level} bump of {previous} -> {version}"


def peel_tag(api, tag: str) -> str:
    ref = api(f"git/ref/tags/{tag}")
    if ref.get("ref") != f"refs/tags/{tag}":
        raise CheckError(f"Tag ref for {tag} is {ref.get('ref')!r}")
    target = ref["object"]
    for _ in range(8):
        if target.get("type") != "tag":
            break
        target = api(f"git/tags/{target['sha']}")["object"]
    if target.get("type") != "commit":
        raise CheckError(f"{tag} does not resolve to a commit")
    return target["sha"]


def newer(tag: str, than: str) -> bool:
    try:
        return parse_version(tag.removeprefix("v")) > parse_version(than)
    except CheckError:
        return False


def check_release(api, version: str, commit: str) -> dict:
    """Tag at the merge commit; published, stable and Latest. Returns the release."""
    tag = f"v{version}"
    target = peel_tag(api, tag)
    if target != commit:
        raise CheckError(f"{tag} points at {target}, not the released commit {commit}")
    release = api(f"releases/tags/{tag}")
    if release.get("tag_name") != tag:
        raise CheckError(f"Release for {tag} is tagged {release.get('tag_name')!r}")
    if release.get("draft") is not False:
        raise CheckError(f"{tag} is still a draft")
    if release.get("prerelease") is not False:
        raise CheckError(f"{tag} is marked as a pre-release")
    if not str(release.get("published_at") or "").strip():
        raise CheckError(f"{tag} has no publication time")
    latest = api("releases/latest").get("tag_name")
    if latest != tag and not newer(str(latest), version):
        raise CheckError(f"Latest release is {latest!r}, not {tag}")
    return release


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_sums(path: Path) -> list[tuple[str, str]]:
    entries = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](\S.*)", line)
        if not match:
            raise CheckError(f"{path.name} line {number} is not '<sha256>  <name>': {line!r}")
        entries.append((match[1], match[2]))
    return entries


def check_assets(directory: Path, release: dict | None = None) -> list[str]:
    """Every asset is listed once in SHA256SUMS and every checksum line verifies."""
    files = {p.name: p for p in directory.iterdir() if p.is_file()}
    sums = sorted(name for name in files if name.startswith("SHA256SUMS"))
    if "SHA256SUMS" not in sums:
        raise CheckError("The release has no SHA256SUMS asset")
    report = []
    for name in sums:
        entries = read_sums(files[name])
        if not entries:
            raise CheckError(f"{name} is empty")
        for digest, listed in entries:
            if listed not in files:
                raise CheckError(f"{name} lists {listed}, which is not a release asset")
            if sha256(files[listed]) != digest:
                raise CheckError(f"{name}: {listed} does not match its checksum")
        report.append(f"{name}: {len(entries)} of {len(entries)} OK")
    listed = [entry[1] for entry in read_sums(files["SHA256SUMS"])]
    duplicated = sorted({name for name in listed if listed.count(name) > 1})
    if duplicated:
        raise CheckError("SHA256SUMS lists more than once: " + ", ".join(duplicated))
    unlisted = sorted(set(files) - set(sums) - set(listed))
    if unlisted:
        raise CheckError("Release assets missing from SHA256SUMS: " + ", ".join(unlisted))
    for asset in (release or {}).get("assets", []):
        digest = asset.get("digest")
        name = asset.get("name")
        if name not in files:
            raise CheckError(f"Release asset {name} was not downloaded")
        if digest and digest != "sha256:" + sha256(files[name]):
            raise CheckError(f"GitHub's digest for {name} differs from the downloaded bytes")
    if release is not None and len(release.get("assets", [])) != len(files):
        raise CheckError(
            f"Downloaded {len(files)} files but the release lists {len(release['assets'])}"
        )
    return report


def check_wheel(directory: Path, version: str) -> str:
    """The reporter wheel is attached once and its METADATA Version equals the tag."""
    wheels = sorted(p.name for p in directory.glob("livingproof_capability_report-*.whl"))
    expected = WHEEL.format(version=version)
    if wheels != [expected]:
        raise CheckError(f"Expected exactly {expected}, found {wheels}")
    path = directory / expected
    with zipfile.ZipFile(path) as wheel:
        names = [n for n in wheel.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)]
        if len(names) != 1:
            raise CheckError(f"{expected} has {len(names)} METADATA files")
        metadata = wheel.read(names[0]).decode("utf-8").split("\n\n", 1)[0]
    fields = dict(
        line.split(": ", 1) for line in metadata.splitlines() if ": " in line and line[0] != " "
    )
    if fields.get("Name") != PACKAGE:
        raise CheckError(f"{expected} METADATA Name is {fields.get('Name')!r}")
    if fields.get("Version") != version:
        raise CheckError(f"{expected} METADATA Version is {fields.get('Version')!r}, not {version}")
    return sha256(path)


def check_manual(fetch, url: str, version: str, commit: str, wheel_sha256: str) -> str:
    """The live manual is the released build: version, tag, commit, wheel and label."""
    base = url if url.endswith("/") else url + "/"
    try:
        record = json.loads(fetch(base + "build.json"))
    except ValueError as error:
        raise CheckError(f"Live build.json is not JSON: {error}") from error
    expected = {
        "edition": "release",
        "version": version,
        "package_version": version,
        "release_tag": f"v{version}",
        "source_commit": commit,
        "source_dirty": False,
        "docs_label": f"Docs: v{version}",
        "wheel": WHEEL.format(version=version),
        "wheel_sha256": wheel_sha256,
    }
    live = str(record.get("version"))
    if live != version and newer(live, version):
        # A later release deployed over this one; that run checks its own manual.
        return f"{base} already shows the later v{live}"
    wrong = {k: record.get(k) for k, v in expected.items() if record.get(k) != v}
    if wrong:
        raise CheckError(f"Live build.json differs from the release: {wrong}")
    page = fetch(base).decode("utf-8", "replace")
    if f"Docs: v{version}" not in page:
        raise CheckError(f"Live manual page does not show 'Docs: v{version}'")
    return f"{base} is v{version} at {commit[:12]}"


def poll_manual(fetch, url, version, commit, wheel_sha256, attempts, delay, sleep=time.sleep):
    for attempt in range(1, attempts + 1):
        try:
            return check_manual(fetch, url, version, commit, wheel_sha256)
        except (CheckError, OSError) as error:
            last = error
            print(f"Live manual attempt {attempt}/{attempts}: {error}", file=sys.stderr)
            if attempt < attempts:
                sleep(delay)
    raise CheckError(f"Live manual never showed v{version} after {attempts} attempts: {last}")


def manual_or_superseded(poll, api, commit: str) -> str:
    """deploy-manual skips a revision once main has moved on; only then is a miss allowed."""
    try:
        return poll()
    except CheckError as error:
        head = api("branches/main")["commit"]["sha"]
        if head == commit:
            raise
        print(f"::warning title=Post-release check::{error} (main is now {head})", file=sys.stderr)
        return f"not checked: main moved on to {head}, whose release run checks its own manual"


def gh_api(repository: str):
    def api(path: str) -> dict:
        result = subprocess.run(
            ["gh", "api", f"repos/{repository}/{path}"], capture_output=True, text=True
        )
        if result.returncode:
            raise CheckError(f"gh api {path} failed: {result.stderr.strip()}")
        return json.loads(result.stdout)

    return api


def fetcher(cache_key: str):
    def fetch(url: str) -> bytes:
        request = urllib.request.Request(
            f"{url}?post-release={cache_key}-{time.time_ns()}",
            headers={"Cache-Control": "no-cache", "User-Agent": "livingproof-post-release"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()

    return fetch


def git_messages(previous: str, commit: str, cwd=None) -> list[str]:
    output = subprocess.run(
        ["git", "log", "--format=%B%x00", f"v{previous}..{commit}"],
        check=True,
        capture_output=True,
        text=True,
        cwd=cwd,
    ).stdout
    return [m.strip("\n") for m in output.split("\0") if m.strip()]


def previous_version(version: str, commit: str, cwd=None) -> str | None:
    tags = subprocess.run(
        ["git", "tag", "--merged", f"{commit}^1", "--list", "v*"],
        check=True,
        capture_output=True,
        text=True,
        cwd=cwd,
    ).stdout.split()
    versions = [t[1:] for t in tags if SEMVER.fullmatch(t[1:])]
    earlier = [v for v in versions if parse_version(v) < parse_version(version)]
    return max(earlier, key=parse_version, default=None)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--repository", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--assets", required=True, type=Path, help="downloaded release assets")
    parser.add_argument("--manual-url", required=True)
    parser.add_argument("--attempts", type=int, default=10)
    parser.add_argument("--delay", type=float, default=30)
    args = parser.parse_args(argv)
    if not SHA.fullmatch(args.commit):
        raise CheckError(f"Not a full commit SHA: {args.commit!r}")
    api = gh_api(args.repository)
    lines = [f"## Post-release check for v{args.version}", ""]
    release = check_release(api, args.version, args.commit)
    previous = previous_version(args.version, args.commit)
    if previous is None:
        raise CheckError(f"No earlier release tag is reachable from {args.commit}")
    bump = check_bump(args.version, previous, git_messages(previous, args.commit))
    lines.append(f"- Release: v{args.version} at {args.commit}, published, stable, Latest")
    lines.append(f"- Version: {bump}")
    lines += [f"- {line}" for line in check_assets(args.assets, release)]
    wheel = check_wheel(args.assets, args.version)
    lines.append(f"- Wheel METADATA Version {args.version}, sha256 {wheel}")
    poll = functools.partial(
        poll_manual,
        fetcher(args.commit[:12]),
        args.manual_url,
        args.version,
        args.commit,
        wheel,
        args.attempts,
        args.delay,
    )
    lines.append("- Manual: " + manual_or_superseded(poll, api, args.commit))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except CheckError as error:
        print(f"::error title=Post-release check::{error}", file=sys.stderr)
        sys.exit(1)
