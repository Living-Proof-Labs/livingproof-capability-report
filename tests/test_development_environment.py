# SPDX-License-Identifier: Apache-2.0
"""Shared tools must still install and test this Reporter's editable checkout."""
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
