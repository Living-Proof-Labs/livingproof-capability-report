"""Supply-chain and ordering guards for tools/apt-install.sh (issue #187).

tests/test_apt_resilience.py covers the fallback itself. These tests pin the
parts a later edit could quietly weaken: the mirror order, that the fallback
never disables apt's signature checks, that the image's sources come back on
every exit, and that failures keep apt's exit code.
"""

import re

from test_apt_resilience import (
    DEBIAN_RELEASE,
    DEBIAN_SOURCES,
    SCRIPT,
    STUB,
    UBUNTU_AMD64_SOURCES,
    UBUNTU_RELEASE,
    installs,
    run,
    updates,
)

AZURE = "http://azure.archive.ubuntu.com/ubuntu/"
KERNEL = "http://mirrors.edge.kernel.org/ubuntu/"
INSECURE = re.compile(
    r"allow-unauthenticated|AllowInsecureRepositories|AllowDowngradeToInsecure"
    r"|AllowWeakRepositories|trusted\s*[=:]\s*yes|Check-Valid-Until|--force-yes"
    r"|Verify-Peer|Verify-Host",
    re.I,
)


def test_fallback_order_is_image_then_azure_then_kernel_org(tmp_path):
    result, calls, after, _ = run(
        tmp_path,
        os_release=UBUNTU_RELEASE,
        sources=UBUNTU_AMD64_SOURCES,
        arch="amd64",
        down=["ubuntu.com", "kernel.org"],
    )
    assert result.returncode != 0
    tried = updates(calls)
    assert len(tried) == 3, tried
    assert "http://archive.ubuntu.com/ubuntu/" in tried[0]
    assert "http://security.ubuntu.com/ubuntu/" in tried[0]
    assert tried[1].strip() == f"URIs: {AZURE}"
    assert tried[2].strip() == f"URIs: {KERNEL}"
    assert after == UBUNTU_AMD64_SOURCES


def test_kernel_org_is_used_when_azure_is_also_down(tmp_path):
    result, calls, after, names = run(
        tmp_path,
        os_release=UBUNTU_RELEASE,
        sources=UBUNTU_AMD64_SOURCES,
        arch="amd64",
        down=["archive.ubuntu.com", "security.ubuntu.com"],
        # "archive.ubuntu.com" also matches azure.archive.ubuntu.com, so azure is down too.
    )
    assert result.returncode == 0, result.stderr
    [(_, uris)] = installs(calls)
    assert uris.strip() == f"URIs: {KERNEL}"
    assert f"using mirror {KERNEL}" in result.stderr
    assert after == UBUNTU_AMD64_SOURCES
    assert names == ["ubuntu.sources"]


def test_no_call_or_source_ever_disables_signature_checks(tmp_path):
    result, calls, _, _ = run(
        tmp_path,
        os_release=UBUNTU_RELEASE,
        sources=UBUNTU_AMD64_SOURCES,
        arch="amd64",
        down=["ubuntu.com", "kernel.org"],
    )
    assert result.returncode != 0
    assert len(calls) >= 3
    for call, _ in calls:
        assert not INSECURE.search(call), call
    text = SCRIPT.read_text()
    assert not INSECURE.search(text)
    # Every fallback stanza is signed by the image's own Ubuntu archive keyring.
    assert text.count("Signed-By:") == 1
    assert "Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg" in text


def test_sources_restored_and_exit_code_kept_when_install_fails_on_every_mirror(tmp_path):
    # Indexes download but the package install fails everywhere (for example a
    # bad package name): the loop must stop, keep a failing exit code and restore.
    failing_install = STUB.replace(
        "exit 0\n", 'case " $* " in *" install "*) exit 100;; esac\nexit 0\n'
    )
    result, calls, after, names = run(
        tmp_path,
        os_release=UBUNTU_RELEASE,
        sources=UBUNTU_AMD64_SOURCES,
        arch="amd64",
        down=[],
        stub_text=failing_install,
    )
    assert result.returncode == 100
    assert len(installs(calls)) == 3
    assert len(updates(calls)) == 3
    assert after == UBUNTU_AMD64_SOURCES
    assert names == ["ubuntu.sources"]
    assert "every apt source failed" in result.stderr


def test_debian_failure_exits_100_without_touching_sources(tmp_path):
    result, calls, after, names = run(
        tmp_path,
        os_release=DEBIAN_RELEASE,
        sources=DEBIAN_SOURCES,
        arch="amd64",
        down=["deb.debian.org"],
    )
    assert result.returncode == 100
    assert len(updates(calls)) == 1
    assert after == DEBIAN_SOURCES
    assert names == ["debian.sources"]


def test_usage_error_without_packages(tmp_path):
    result, calls, _, _ = run(
        tmp_path,
        os_release=UBUNTU_RELEASE,
        sources=UBUNTU_AMD64_SOURCES,
        arch="amd64",
        down=[],
        args=(),
    )
    assert result.returncode == 2
    assert calls == []
    assert "usage:" in result.stderr
