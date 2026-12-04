"""Minimum-scope tests for the Noble ARM64 Ports index retry."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

from test_apt_resilience import (
    SCRIPT,
    STUB,
    UBUNTU_ARM64_SOURCES,
    UBUNTU_RELEASE,
    installs,
    run,
)

PORTS = "http://ports.ubuntu.com/ubuntu-ports/dists/noble-security/main/binary-arm64/Packages.gz"
MISMATCH = f"E: Failed to fetch {PORTS}  File has unexpected size (100 != 200)"
APT_STUB = STUB.replace(
    "    for host in $STUB_DOWN; do",
    """    case "$*" in
      *Acquire::http::No-Cache=true*)
        [ "${PERSIST:-0}" = 0 ] && exit 0;;
    esac
    printf '%s\\n' "$FIRST_ERROR" >&2
    exit 100
    for host in $STUB_DOWN; do""",
)
PLAYWRIGHT = "run --locked --no-sync playwright install --with-deps chromium"
UV_STUB = """#!/bin/sh
printf '%s\\n' "$*" >> "$LOG"
[ "$*" = "$PLAYWRIGHT_ARGS" ] || exit 64
if [ -e "$CONF" ]; then
  cat "$CONF" >> "$LOG"
  [ "${PERSIST:-0}" = 0 ] || exit 77
  printf 'installed Chromium\\n' >> "$LOG"
  exit 0
fi
if [ -n "$FIRST_ERROR" ]; then
  printf '%s\\n' "$FIRST_ERROR" >&2
  exit 42
fi
printf 'installed Chromium\\n' >> "$LOG"
"""
SUDO_STUB = """#!/bin/sh
[ "$1" = -n ] || exit 64
shift
case "$1" in
  mktemp)
    case "$2" in
      /etc/apt/apt.conf.d/99-lpl-ports-retry-XXXXXX) ;;
      *) exit 64;;
    esac
    [ ! -e "$CONF" ] || exit 64
    : > "$CONF"
    printf '%s\\n' "$CONF";;
  install)
    printf 'install temporary config\\n' >> "$LOG"
    cp "$5" "$CONF";;
  rm)
    printf 'cleanup temporary config\\n' >> "$LOG"
    rm "$CONF";;
  *) exit 64;;
esac
"""


@pytest.mark.parametrize(
    ("message", "persist", "retry", "success"),
    [
        (MISMATCH, False, True, True),
        (MISMATCH, True, True, False),
        (
            MISMATCH.replace("File has unexpected size (100 != 200)", "Hash Sum mismatch"),
            False,
            True,
            True,
        ),
        (MISMATCH.replace("ports.ubuntu.com", "ports.ubuntu.com.other"), False, False, False),
        (MISMATCH.replace("noble-security", "noble-updates"), False, False, False),
        (MISMATCH.replace("binary-arm64", "binary-amd64"), False, False, False),
        (
            MISMATCH.replace("File has unexpected size (100 != 200)", "Connection timed out"),
            False,
            False,
            False,
        ),
        ("E: The repository is not signed.", False, False, False),
    ],
)
def test_container_keeps_strict_apt_update_and_only_installs_after_success(
    tmp_path, message, persist, retry, success
):
    result, calls, sources, _ = run(
        tmp_path,
        sources=UBUNTU_ARM64_SOURCES,
        os_release=UBUNTU_RELEASE,
        arch="arm64",
        down=[],
        stub_text=APT_STUB,
        extra={"FIRST_ERROR": message, "PERSIST": str(int(persist))},
    )
    assert (result.returncode == 0) is success, result.stderr
    updates = [call for call, _ in calls if " update " in call]
    assert len(updates) == (2 if retry else 1)
    assert all("--error-on=any" in call for call in updates)
    assert "No-Cache" not in updates[0]
    if retry:
        assert "Acquire::http::No-Cache=true" in updates[1]
        assert "Acquire::https::No-Cache=true" in updates[1]
    assert len(installs(calls)) == int(success)
    assert sources == UBUNTU_ARM64_SOURCES
    assert "trying mirror" not in result.stderr


def host(tmp_path, *, message, persist, arch):
    for name, body in (("uv", UV_STUB), ("sudo", SUDO_STUB)):
        path = tmp_path / name
        path.write_text("#!/bin/sh\nset -eu\n" + body.removeprefix("#!/bin/sh\n"))
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    release = tmp_path / "os-release"
    release.write_text(UBUNTU_RELEASE)
    config = tmp_path / "config"
    log = tmp_path / "log"
    result = subprocess.run(
        ["sh", str(SCRIPT), "--chromium"],
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "LPL_OS_RELEASE": str(release),
            "LPL_APT_ARCH": arch,
            "FIRST_ERROR": message,
            "PERSIST": str(int(persist)),
            "PLAYWRIGHT_ARGS": PLAYWRIGHT,
            "CONF": str(config),
            "LOG": str(log),
        },
    )
    assert not config.exists()
    return result, log.read_text().splitlines()


@pytest.mark.parametrize(
    ("message", "persist", "arch", "retry", "expected"),
    [
        ("", False, "arm64", False, 0),
        (MISMATCH, False, "arm64", True, 0),
        (MISMATCH, True, "arm64", True, 77),
        (MISMATCH, False, "amd64", False, 42),
        ("E: The repository is not signed.", False, "arm64", False, 42),
        ("error: Chromium binary download failed", False, "arm64", False, 42),
    ],
)
def test_host_runs_locked_playwright_and_removes_retry_config(
    tmp_path, message, persist, arch, retry, expected
):
    result, lines = host(tmp_path, message=message, persist=persist, arch=arch)
    assert result.returncode == expected, result.stderr
    assert lines.count(PLAYWRIGHT) == (2 if retry else 1)
    assert ("installed Chromium" in lines) is (expected == 0)
    if retry:
        assert lines[1:3] == ["install temporary config", PLAYWRIGHT]
        assert 'Acquire::http::No-Cache "true";' in lines
        assert 'Acquire::https::No-Cache "true";' in lines
        assert 'APT::Update::Error-Mode "any";' in lines
        assert lines[-1] == "cleanup temporary config"
    else:
        assert "install temporary config" not in lines
        assert "cleanup temporary config" not in lines


def test_verify_uses_path_that_still_requires_browser_and_native_smoke():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/verify.yml").read_text()
    assert "run: sh tools/apt-install.sh --chromium" in workflow
    assert "LIVINGPROOF_REQUIRE_BROWSER: '1'" in workflow
    assert "pytest tests/test_apt_resilience_docker.py -v -rs" in workflow
