"""Transient GitHub API failures in identify-release are retried (#324)."""
import json
import subprocess

import pytest

from test_pypi_handoff import handoff


def http_error(status, message='Server Error'):
    return subprocess.CalledProcessError(
        1,
        ['gh', 'api', 'repos/Living-Proof-Labs/livingproof-capability-report'],
        output=b'',
        stderr=f'gh: {message} (HTTP {status})\n'.encode(),
    )


def connection_error(message):
    return subprocess.CalledProcessError(
        1,
        ['gh', 'api', 'repos/Living-Proof-Labs/livingproof-capability-report'],
        output=b'',
        stderr=f'Get "https://api.github.com/repos/example": {message}\n'.encode(),
    )


def test_github_api_retries_a_502_then_succeeds(monkeypatch):
    calls = []
    delays = []

    def check_output(args, **_kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise http_error(502)
        return json.dumps({'ok': True}).encode()

    monkeypatch.setattr(handoff.subprocess, 'check_output', check_output)
    assert handoff.gh_api('', sleep=delays.append) == {'ok': True}
    assert len(calls) == 2
    assert delays == [1]


def test_github_api_retries_a_connection_error_then_succeeds(monkeypatch):
    calls = []
    delays = []

    def check_output(args, **_kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise connection_error('dial tcp: i/o timeout')
        return json.dumps({'ok': True}).encode()

    monkeypatch.setattr(handoff.subprocess, 'check_output', check_output)
    assert handoff.gh_api('actions/runs/1', sleep=delays.append) == {'ok': True}
    assert len(calls) == 2
    assert delays == [1]


def test_github_api_does_not_retry_4xx(monkeypatch):
    calls = []

    def check_output(args, **_kwargs):
        calls.append(args)
        raise http_error(404, 'Not Found')

    monkeypatch.setattr(handoff.subprocess, 'check_output', check_output)
    with pytest.raises(subprocess.CalledProcessError) as raised:
        handoff.gh_api('', sleep=lambda _delay: calls.append('slept'))
    assert raised.value.stderr.decode().startswith('gh: Not Found (HTTP 404)')
    assert len(calls) == 1


def test_github_api_does_not_retry_check_error():
    assert handoff.transient_github_error(handoff.CheckError('logic')) is False


def test_github_api_fails_clearly_after_bounded_transient_retries(monkeypatch):
    calls = []
    delays = []

    def check_output(args, **_kwargs):
        calls.append(args)
        raise http_error(502)

    monkeypatch.setattr(handoff.subprocess, 'check_output', check_output)
    with pytest.raises(RuntimeError, match='failed after 4 attempts') as raised:
        handoff.gh_api('', sleep=delays.append)
    assert 'HTTP 502' in str(raised.value)
    assert len(calls) == 4
    assert delays == [1, 2, 4]
