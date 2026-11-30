"""html_theme.py stays ruff-format clean (#194 (b)); CI itself only runs ruff check."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THEME = ROOT / "src" / "livingproof_capability_report" / "html_theme.py"


def test_html_theme_passes_ruff_format_check():
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", "--diff", str(THEME)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
