"""Real apt in ubuntu:24.04 survives archive.ubuntu.com being unreachable (issue #187).

``tests/test_apt_resilience.py`` drives ``tools/apt-install.sh`` with a stub apt-get.
This module runs it with the real apt of the packager's base image, with
archive.ubuntu.com and security.ubuntu.com (amd64) or ports.ubuntu.com (arm64)
mapped to 127.0.0.1, as they were unreachable on 29 November 2026.

Run with LIVINGPROOF_NETWORK=1 and Docker; CI runs this explicitly on both
architectures, where missing Docker fails rather than skips.
"""

import os
import platform
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# Same base image as tools/Dockerfile.packages and the clean-install smoke.
IMAGE = "ubuntu:24.04"
ARCHITECTURE = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine())

pytestmark = pytest.mark.skipif(
    os.environ.get("LIVINGPROOF_NETWORK") != "1", reason="network and Docker opt-in"
)


def install(*down):
    assert shutil.which("docker"), "Docker is required with LIVINGPROOF_NETWORK=1"
    hosts = [arg for host in down for arg in ("--add-host", f"{host}:127.0.0.1")]
    script = (
        "sh /apt-install.sh --no-install-recommends python3 && "
        "python3 -c 'import sys; print(sys.version)' && "
        "echo '--- image sources ---' && cat /etc/apt/sources.list.d/ubuntu.sources"
    )
    return subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            *hosts,
            "-v",
            f"{ROOT}/tools/apt-install.sh:/apt-install.sh:ro",
            IMAGE,
            "sh",
            "-c",
            script,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=900,
    )


def test_real_apt_installs_with_nothing_blocked():
    # Not "uses the image's sources": on 29 Nov 2026 archive.ubuntu.com still
    # answered 520 for noble-backports from amd64 runners after it came back for
    # other clients, and this test fell back to azure for real. It checks that real
    # apt accepts the script's options and installs either way.
    result = install()
    assert result.returncode == 0, result.stderr[-4000:]
    assert (
        "using the image's own apt sources" in result.stderr
        or "apt-install: using mirror http" in result.stderr
    ), result.stderr[-4000:]


@pytest.mark.skipif(ARCHITECTURE != "amd64", reason="the mirror fallback is amd64 only")
def test_real_apt_on_amd64_installs_from_a_fallback_while_archive_is_down():
    result = install("archive.ubuntu.com", "security.ubuntu.com")
    assert result.returncode == 0, result.stderr[-4000:]
    assert "using mirror http://azure.archive.ubuntu.com/ubuntu/" in result.stderr
    # The image keeps its own sources afterwards (apt's own output names the mirror).
    sources = result.stdout.split("--- image sources ---\n", 1)[1]
    assert "URIs: http://archive.ubuntu.com/ubuntu/" in sources
    assert "azure" not in sources


@pytest.mark.skipif(ARCHITECTURE != "arm64", reason="ports.ubuntu.com is arm64 only")
def test_real_apt_on_arm64_keeps_ports_and_has_no_fallback():
    result = install("ports.ubuntu.com")
    assert result.returncode != 0
    assert "every apt source failed (the image's own)" in result.stderr
    assert "trying mirror" not in result.stderr
