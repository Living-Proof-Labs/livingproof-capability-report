# Mock reports fixtures

These fixtures are **demo data** (mock lorem ipsum) for iterating on report
card layout. They are not a real robot run and they do not grade a robot.

The run folders and the published `reports/` tree are generated at docs-build
time by `tools/mock_reports.py`, which uses the ordinary
`livingproof_capability_report` render and `site` assemble path. Generated
HTML is not committed.

Rebuild locally with `task docs` (after `task docs:prepare`) and open
`artifacts/docs/html/reports/index.html`.
