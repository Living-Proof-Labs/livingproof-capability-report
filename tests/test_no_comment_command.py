"""The reporter posts no pull-request comment (capability-verifier#443).

Reports deliver results; the ``comment`` subcommand was a prototype and is removed.
"""

from click.testing import CliRunner

from livingproof_capability_report.cli import report


def test_there_is_no_comment_subcommand():
    assert "comment" not in report.commands
    result = CliRunner().invoke(report, ["comment", "--repo", "o/r", "--pr", "1", "x.md"])
    assert result.exit_code != 0
    assert "No such command" in result.output
