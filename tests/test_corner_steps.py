"""A real walk-corner bundle still renders HTML.

capability-verifier v1.24.0 grades ``corner-turned`` with ``observed`` as the places the
robot passed through (``[{"place": "corner", "time": 3.88}]``). The HTML step card
formatted every non-wall observed value as metres, so a real walk-corner bundle failed
to render HTML with ``float() argument must be a string or a real number, not 'list'``
(robot-capability-specs#40 step 12). The step cards are gone (#207, #213); the bundle
must still render.
"""

from pathlib import Path

from click.testing import CliRunner

from livingproof_capability_report.cli import report as cli

CORNER = Path(__file__).parent / "fixtures/corner/g1-stock/manifest.json"


def test_a_real_walk_corner_bundle_renders_html(tmp_path):
    out = tmp_path / "report.html"
    result = CliRunner().invoke(cli, ["render", str(CORNER), "--format", "html", "-o", str(out)])
    assert result.exit_code == 0, result.output
    assert "float()" not in out.read_text()
    # The report draws no step cards (#207, #213).
    assert "corner at 3.88 s" not in out.read_text()
