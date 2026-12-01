# SPDX-License-Identifier: Apache-2.0
"""Shared tools must still install and test this Reporter's editable checkout."""
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_shared_development_stage_keeps_reporter_environment():
    dockerfile = (ROOT / "Dockerfile").read_text()
    development = dockerfile.split(" AS development", 1)[0].splitlines()[-1]
    assert development.startswith("FROM ghcr.io/living-proof-labs/livingproof:")
    assert "-development@sha256:" in development
    assert "UV_PROJECT_ENVIRONMENT=/tmp/report-venv" in dockerfile
    assert "UV_CACHE_DIR=/tmp/report-uv-cache" in dockerfile
    assert 'PATH="/tmp/report-venv/bin:${PATH}"' in dockerfile
    assert "TASK_VERSION" not in dockerfile


@pytest.mark.skipif(os.environ.get("LIVINGPROOF_REPORTER_DEVELOPMENT") != "1",
                    reason="actual development container check")
def test_development_uses_exact_editable_checkout():
    import livingproof_capability_report
    assert Path(livingproof_capability_report.__file__).resolve().is_relative_to(ROOT / "src")


def test_development_reuses_upstream_optional_host_trust():
    config = json.loads((ROOT / ".devcontainer/devcontainer.json").read_text())
    assert config["postCreateCommand"] == ". /usr/local/bin/dev-ca-env.sh && task setup"
    assert config["mounts"] == [
        "source=${localEnv:DEV_CA_BUNDLE:/dev/null},target=/run/livingproof/extra-ca.crt,type=bind,readonly"
    ]
    compose = (ROOT / "compose.yml").read_text()
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"):
        assert config["containerEnv"][name] == "${localEnv:" + name + "}"
        assert f"      - {name}\n" in compose
    assert '"${DEV_CA_BUNDLE:-/dev/null}:/run/livingproof/extra-ca.crt:ro"' in compose
    assert "entrypoint:" not in compose
    development = (ROOT / "Dockerfile").read_text().split("FROM python-base AS runtime")[0]
    assert "ENTRYPOINT" not in development  # inherit upstream CA-aware entrypoint
