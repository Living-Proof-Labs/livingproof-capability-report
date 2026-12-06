"""Build the mock reports section for this repository's docs (#181).

The mock set is lorem ipsum fixture data for card layout, not a real robot run.
This module only calls the ordinary render and site assemble path.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from livingproof_capability_report import core
from livingproof_capability_report.assessed import report_from_bundle
from livingproof_capability_report.site import SiteError, assemble as site_tool
from livingproof_capability_report.site import check_reports_tree

CALLER = "Living-Proof-Labs/livingproof-capability-report"
ROBOT = "demo-data-hexapod"
SPECS_REPO = "demo-data-specs"
EVAL_REPO = "demo-data/evaluators"
# Present in stored bundle JSON only, to satisfy the schema; not used as a link.
STORED_COMMIT = "c0ffeea1" + "ab" * 16  # 40 lowercase hex
TAG = "v0.0.0"
# A fixed clock so evidence expiry and timestamps stay deterministic.
NOW = "2026-11-29T00:00:00Z"
HALLWAY = "stock-lorem-corridor"
HALLWAY_CAP = "walk-the-lorem-hallway-demo-data"
POSE = "stock-lorem-pose"
POSE_CAP = "hold-the-lorem-pose-demo-data"
MOCK_NOTE = "This is demo data, mock lorem ipsum for report layout. It is not a real robot run."

ROOT = Path(__file__).resolve().parents[1]


def _icon(kind: str) -> str:
    """Small distinct shapes so the evaluator tabs are easy to tell apart."""
    marks = {
        "scenario": "<path d='M7 16h10M7 12h6' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round'/>",
        "integrity": "<path d='M8 13l2.5 2.5L16 9' fill='none' stroke='currentColor' "
        "stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/>",
        "advisory": "<circle cx='12' cy='12' r='3.5' fill='none' stroke='currentColor' "
        "stroke-width='2'/>",
        "review": "<path d='M8 15h8M8 11h5' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round'/>",
        "long": "<path d='M6 12h12' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round'/>",
        "noise": "<path d='M8 9v6M12 7v10M16 10v4' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round'/>",
    }
    inner = marks.get(kind, marks["advisory"])
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none'>"
        "<rect x='3.5' y='4.5' width='17' height='15' rx='3.5' stroke='currentColor' "
        f"stroke-width='2'/>{inner}</svg>"
    )


def _result(
    *,
    ident: str,
    title: str,
    purpose: str,
    version: str = "0.0.0",
    kind: str = "advisory",
    tier: str = "observation",
    icon: str = "advisory",
    started: str,
    completed: str,
    details: str = "",
    success: str = "",
    findings: list | None = None,
    facts: list | None = None,
    extra: dict | None = None,
) -> dict:
    document = {
        "format": "livingproof-evaluator-result/1.3.0",
        "evaluator": {
            "id": ident,
            "version": version,
            "kind": kind,
            "execution": "deterministic",
            "display_name": title,
            "publisher": "Living Proof Labs",
            "icon": _icon(icon),
        },
        "timestamps": {"started_at": started, "completed_at": completed},
        "descriptor": {
            "title": title,
            "purpose": purpose,
            "version": version,
            "tier": tier,
            "source": "Living Proof Labs",
            "icon": _icon(icon),
            "icon_accessible_name": title,
        },
    }
    if details:
        document["descriptor"]["details_copy"] = details
    if success:
        document["descriptor"]["success_copy"] = success
    if findings:
        document["descriptor"]["findings"] = findings
    if facts:
        document["descriptor"]["facts"] = facts
    if extra:
        document.update(extra)
    return document


def _scenario(started: str, completed: str, *, passed: bool, capability: str = HALLWAY_CAP) -> dict:
    if passed:
        details = "The mock hexapod reached the lorem exit and stayed in its lane."
        findings = None
    else:
        details = "The mock hexapod drifted out of the lorem lane before the exit. " + MOCK_NOTE
        findings = [
            {
                "text": "Demo data: Drifted 0.42 m from the lorem centreline at 3.1 s.",
                "severity": "Needs attention",
                "trial": 1,
            }
        ]
    purpose = (
        "Mock: judges whether the lorem walk completed."
        if capability == HALLWAY_CAP
        else "Mock: judges whether the lorem pose was held."
    )
    if capability == HALLWAY_CAP:
        ident, title = "mock-lane-judge", "Mock lane judge"
    else:
        ident, title = "mock-pose-judge", "Mock pose judge"
    return _result(
        ident=ident,
        title=title,
        purpose=purpose,
        kind="scenario",
        tier="verdict",
        icon="scenario",
        started=started,
        completed=completed,
        details=details,
        findings=findings,
        extra={"scenario": {"id": capability, "revision": "0.0.0"}},
    )


def _integrity(
    started: str,
    completed: str,
    *,
    run_id: str,
    status: str,
    details: str,
    facts: list | None = None,
    failing: list[str] | None = None,
    not_applicable: bool = False,
) -> dict:
    checks = []
    for ident in (
        "mock-trial-files",
        "mock-lock",
        "mock-plan-count",
        "mock-stop-reasons",
        "mock-recording",
    ):
        failed = bool(failing) and ident in failing
        applicable = not not_applicable
        check = {
            "id": ident,
            "version": "1.0.0",
            "applicable": applicable,
            "success": applicable and not failed,
            "percentage": 0.0 if failed or not applicable else 100.0,
            "findings": [],
        }
        if ident == "mock-lock" and not not_applicable:
            check["not_checked"] = [
                {"subject": "specs", "reason": "not-recorded"},
                {"subject": "verifier", "reason": "not-recorded"},
            ]
        if failed and ident == "mock-stop-reasons":
            check["findings"] = [
                {
                    "summary": "Demo data: Trial 1 stopped with a stop reason that is never allowed.",
                    "trial_id": "trial-01",
                }
            ]
        if failed and ident == "mock-recording":
            check["findings"] = [
                {
                    "summary": "Demo data: The required channel /lorem_pose has no messages.",
                    "trial_id": "trial-01",
                }
            ]
        checks.append(check)
    success = status == "COMPLETED"
    percentage = 100.0 if success and not not_applicable else 0.0
    run = {
        "id": run_id,
        "test_system_status": status,
        "success": success,
        "percentage": percentage,
    }
    if status == "INCONCLUSIVE":
        run["conclusion"] = "INCONCLUSIVE"
    return _result(
        ident="mock-trust-check",
        title="Mock trust check",
        purpose="Mock: judges whether this mock run can be trusted.",
        kind="integrity",
        tier="test_system_status",
        icon="integrity",
        started=started,
        completed=completed,
        details=details,
        facts=facts,
        extra={"integrity": {"run": run, "checks": checks}},
    )


PASS_DETAILS = "The mock trust check found no problems with this mock run."

FAIL_DETAILS = (
    "The mock trust check found problems with this mock run: "
    "a stop reason that is never allowed, and a required channel with no messages."
)

INCONCLUSIVE_DETAILS = (
    "No integrity check applied to this mock run: the recorded preconditions were not met."
)

FACTS_PASS = [
    {
        "state": "passed",
        "label": "Every lorem trial has its data",
        "detail": "1 of 1 planned trials has its observation file.",
    },
    {
        "state": "passed",
        "label": "Set-up matches the mock lock",
        "detail": "Runner, world and configuration match the lock.",
    },
    {
        "state": "passed",
        "label": "Mock plan count",
        "detail": "The planned trial count matches the mock lock.",
    },
    {
        "state": "passed",
        "label": "Stop reasons the plan allows",
        "detail": "Every mock trial stopped for an allowed reason.",
    },
    {
        "state": "passed",
        "label": "Required recording channels",
        "detail": "The required mock channels have messages.",
    },
    {
        "state": "not_checked",
        "label": "Spec files",
        "detail": "The mock run did not record which spec files it used.",
    },
    {
        "state": "not_checked",
        "label": "Verifier",
        "detail": "The mock run did not record which verifier it used.",
    },
    {
        "state": "setting",
        "label": "Mock gap limit",
        "detail": "0.20 s",
    },
    {
        "state": "setting",
        "label": "Mock required channels",
        "detail": "/lorem_pose, /ipsum_states",
        "default": True,
    },
]

FACTS_FAIL = [
    {
        "state": "passed",
        "label": "Every lorem trial has its data",
        "detail": "1 of 1 planned trials has its observation file.",
    },
    {
        "state": "passed",
        "label": "Set-up matches the mock lock",
        "detail": "Runner, world and configuration match the lock.",
    },
    {
        "state": "passed",
        "label": "Mock plan count",
        "detail": "The planned trial count matches the mock lock.",
    },
    {
        "state": "failed",
        "label": "Stop reasons the plan allows",
        "detail": "Trial 1 stopped with a stop reason that is never allowed.",
    },
    {
        "state": "failed",
        "label": "Required recording channels",
        "detail": "The required channel /lorem_pose has no messages.",
    },
    {
        "state": "not_checked",
        "label": "Spec files",
        "detail": "The mock run did not record which spec files it used.",
    },
    {
        "state": "not_checked",
        "label": "Verifier",
        "detail": "The mock run did not record which verifier it used.",
    },
]

FACTS_INCONCLUSIVE = [
    {
        "state": "not_checked",
        "label": "Mock trust checks",
        "detail": "No check applied: the recorded preconditions were not met.",
    },
]


def _advisory_facts(started: str, completed: str) -> dict:
    return _result(
        ident="mock-pack-temperature",
        title="Pack temperature",
        purpose="Mock: reports the recorded pack temperature. It does not grade the robot.",
        icon="advisory",
        started=started,
        completed=completed,
        details="Peak pack temperature stayed inside the recorded lorem band.",
        facts=[
            {
                "state": "passed",
                "label": "Peak pack temperature",
                "detail": "38.2 C, inside the recorded 45 C band.",
            },
            {
                "state": "not_checked",
                "label": "Cell balance",
                "detail": "The mock run did not record per-cell values.",
            },
            {
                "state": "setting",
                "label": "Temperature band",
                "detail": "0 C to 45 C",
                "default": True,
            },
        ],
        extra={
            "advisory": {
                "summary": "Peak pack temperature stayed inside the recorded lorem band.",
                "details": MOCK_NOTE,
            }
        },
    )


def _advisory_findings(started: str, completed: str) -> dict:
    return _result(
        ident="mock-footfall-noise",
        title="Footfall noise",
        purpose="Mock: reports recorded footfall noise. It does not grade the robot.",
        icon="noise",
        started=started,
        completed=completed,
        details="The peak mock footfall level was louder than the recorded band on trial 1.",
        findings=[
            {
                "text": "Demo data: Peak footfall 81 dB at 2.4 s, above the recorded 75 dB band.",
                "severity": "Needs attention",
                "trial": 1,
            }
        ],
        extra={
            "advisory": {
                "summary": "Peak footfall was louder than the recorded band.",
                "details": MOCK_NOTE,
            }
        },
    )


def _advisory_only(ident: str, title: str, started: str, completed: str) -> dict:
    """A card that declares nothing beyond its descriptor, like the evaluator repo's mocks."""
    return _result(
        ident=ident,
        title=title,
        purpose="Mock: an advisory evaluator with nothing else declared. It does not grade the robot.",
        started=started,
        completed=completed,
        details=f"Demo data from a mock advisory evaluator. {MOCK_NOTE}",
    )


def _long_label(started: str, completed: str) -> dict:
    label = (
        "The mock hexapod's recorded lorem-centreline deviation across the full "
        "length of the hallway, including the entrance flare"
    )
    detail = (
        "The stored series stays inside the 0.20 m band for 8.4 s, then holds a "
        "steady 0.11 m offset until the lorem exit, with no further excursion."
    )
    return _result(
        ident="mock-long-centreline",
        title="Centreline trace",
        purpose="Mock: a long labelled measurement, for checking wrapping on narrow screens.",
        icon="long",
        started=started,
        completed=completed,
        facts=[{"state": "passed", "label": label, "detail": detail}],
        extra={
            "advisory": {
                "summary": "The long mock centreline series stayed inside the recorded band.",
                "details": MOCK_NOTE,
            }
        },
    )


def _review(started: str, completed: str) -> dict:
    return _result(
        ident="mock-agent-review",
        title="Agent review",
        purpose="Mock: a review-tier card as the renderer shows one today.",
        kind="advisory",
        tier="review",
        icon="review",
        started=started,
        completed=completed,
        details=(
            "The mock agent read the lorem walk and left this note: the heading "
            "looked even, and the exit was reached without a bump."
        ),
        extra={
            "advisory": {
                "summary": "The mock agent marked the lorem walk as even.",
                "details": MOCK_NOTE,
            }
        },
    )


def _provenance(ident: str) -> dict:
    return {
        "repo": EVAL_REPO,
        "ref": TAG,
        "commit": STORED_COMMIT,
        "line": "DO NOT RENDER THIS",
        "descriptor_sha256": "ab" * 32,
        "package_name": ident,
        "installed_version": "0.0.0",
        "exit_code": 0,
        "outcome": "success",
    }


def _description(capability: str, title: str, expected: str) -> dict:
    return {
        "format": "livingproof-scenario-description/0.1",
        "scenario": {"id": capability, "revision": "0.0.0"},
        "mission": {
            "title": title,
            "description": expected + " " + MOCK_NOTE,
            "success_criteria": [
                {
                    "evaluator": "mock-exit-reached",
                    "text": "Reaches the lorem exit, 4 m along the route, within 20 s.",
                },
                {
                    "evaluator": "mock-lane",
                    "text": "Stays inside the 0.20 m lorem lane.",
                },
            ],
        },
        "world": {
            "title": "Lorem hallway (demo data)",
            "description": "A straight mock corridor used only for layout.",
        },
    }


def _bundle(
    *,
    result_id: str,
    run_id: str,
    capability: str,
    capability_title: str,
    grade: str,
    started: str,
    trial_completed: str,
    evaluators: list[dict],
    integrity: dict | None,
    advisories: dict | None = None,
    not_run: dict | None = None,
    description_title: str,
    expected: str,
) -> dict:
    passed = grade == "PASS"
    reason = (
        "Reached the lorem exit in 8.1 s, inside 20 s."
        if passed
        else "Demo data: Failed: drifted 0.42 m from the lorem centreline at 3.1 s."
    )
    failures = (
        []
        if passed
        else [
            {
                "check": "mock-lane",
                "observed": 0.42,
                "limit": 0.20,
                "unit": "m",
                "t": 3.1,
                "seed": 1,
            }
        ]
    )
    policy = {"id": "all-required-v1", "version": "1.0.0"}
    decision = {
        "result_id": result_id,
        "status": "PASS" if passed else "FAIL",
        "reason": reason,
        "failures": failures,
        "assessor_types": ["deterministic"],
        "policy": policy,
    }
    interval = (
        {"method": "wilson", "level": 0.95, "lower": 0.2065, "upper": 1}
        if passed
        else {"method": "wilson", "level": 0.95, "lower": 0, "upper": 0.7935}
    )
    assessment: dict = {
        "format": "livingproof-run-assessment/0.1",
        "policy": policy,
        "aggregation": {"id": "k-of-n-wilson95", "version": "1.0.0"},
        "decisions": [decision],
        "runs": [
            {
                # The run's capability title is demo data and says so; the card heading
                # is this title, never the scenario description's mission title (#250).
                "capability": capability_title,
                "spec": {
                    "repository": SPECS_REPO,
                    "tag": TAG,
                    "commit": STORED_COMMIT,
                    "capability": capability,
                    "revision": "0.0.0",
                },
                "system": {"id": f"{ROBOT}/stock", "version": "0.0.0"},
                "environment": {"id": "mock-lorem-world", "version": "0.0.0"},
                "run_id": run_id,
                "k": 1 if passed else 0,
                "n": 1,
                "required_passes": 1,
                "interval": interval,
                "grade": grade,
                "rationale": f"{1 if passed else 0}/1 PASS, needs 1",
                "result_ids": [result_id],
                "failures": failures,
                "prototype": None,
            }
        ],
    }
    if integrity is not None:
        assessment["integrity_results"] = {"mock-trust-check": integrity}
    if advisories:
        assessment["advisory_results"] = advisories
        assessment["advisory_provenance"] = {key: _provenance(key) for key in advisories}
    if not_run:
        assessment["advisory_not_run"] = not_run
    evidence_id = result_id
    evidence_sha = "ab" * 32
    assessments = [
        {
            "id": f"{result_id}/mock-exit-reached",
            "evaluator": "mock-exit-reached",
            "kind": "deterministic",
            "version": "0.0.0",
            "status": "PASS" if passed else "FAIL",
            "rationale": (
                "Reached the lorem exit in 8.1 s, inside 20 s."
                if passed
                else "Demo data: Did not stay inside the 0.20 m lorem lane."
            ),
            "mandatory": True,
            "evidence_ids": [evidence_id],
            "provenance": {},
        }
    ]
    return {
        "schema_version": "1.1.0",
        "producer": {
            "id": "mock-capability-verifier",
            "version": "0.0.0",
            "commit": STORED_COMMIT,
        },
        "results": [
            {
                "id": result_id,
                "spec": {
                    "repository": SPECS_REPO,
                    "tag": TAG,
                    "commit": STORED_COMMIT,
                    "capability": capability,
                    "revision": "0.0.0",
                },
                "system": {"id": f"{ROBOT}/stock", "version": "0.0.0"},
                "environment": {"id": "mock-lorem-world", "version": "0.0.0"},
                "evidence": [
                    {
                        "id": evidence_id,
                        "path": "evidence/trial-01.json",
                        "sha256": evidence_sha,
                    }
                ],
                "assessments": assessments,
                "provenance": {"run_id": run_id},
                "original_result": {"status": "ok", "index": 0, "seed": 1},
                "decision": decision,
                "evaluator_results": evaluators,
                "timestamps": {
                    "started_at": started,
                    "completed_at": trial_completed,
                },
            }
        ],
        "assessment": assessment,
        "description": _description(capability, description_title, expected),
    }


def _report(bundle: dict) -> dict:
    result_id = bundle["results"][0]["id"]
    evidence_id = bundle["results"][0]["evidence"][0]["id"]
    report = report_from_bundle(
        {
            "bundle": bundle,
            "evidence_state": {result_id: {evidence_id: "verified"}},
        }
    )
    report["header_label"] = "Demo data"
    return report


def _run_json(*, run_id: str, created: str, variant: str, url_id: str) -> dict:
    # No repository URLs or commit SHAs: assemble would otherwise emit 404
    # release links, and SHAs must not appear as visible text.
    release = {"tag": TAG}
    return {
        "variant": variant,
        "verification": f"{ROBOT}-{variant}",
        "run": {
            "id": run_id,
            "url": f"https://github.com/{CALLER}/actions/runs/{url_id}",
            "created": created,
        },
        "commit": {"tag": TAG},
        "robot": {
            "repository": "demo-data-hexapod",
            "slug": ROBOT,
            "configuration": "stock",
            "tag": TAG,
            # http is stored so assemble will not invent a GitHub URL; safe_href
            # drops non-https addresses, so the published pages have no link.
            "url": "http://demo-data.invalid",
        },
        "poster": {"type": "ci", "name": "Demo data"},
        "releases": {
            "specs": dict(release),
            "verifier": dict(release),
            "reporter": dict(release),
        },
    }


def _write_folder(root: Path, name: str, report: dict, run: dict) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    html = core.render(report, "html")
    markdown = core.render(report, "markdown")
    text = core.render(report, "table")
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (folder / "report.html").write_text(html, encoding="utf-8")
    (folder / "report.md").write_text(markdown, encoding="utf-8")
    (folder / "report.txt").write_text(text, encoding="utf-8")
    (folder / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    (folder / "SHA256SUMS").write_text(
        "".join(
            f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n"
            for name in site_tool.REPORT_FILES
        ),
        encoding="utf-8",
    )
    return folder


def _hallway_run(
    *,
    folder: str,
    url_id: str,
    created: str,
    grade: str,
    started: str,
    trial_completed: str,
    eval_completed: str,
    integrity_status: str = "COMPLETED",
    scenario_passed: bool = True,
    integrity_details: str = PASS_DETAILS,
    integrity_facts: list | None = FACTS_PASS,
    integrity_failing: list[str] | None = None,
    integrity_na: bool = False,
    extra_evaluators: list | None = None,
    scenario: bool = True,
    trust_check: bool = True,
    advisories: dict | None = None,
    not_run: dict | None = None,
) -> tuple[str, dict, dict]:
    run_id = f"walk-lorem-mock-hexapod-stock-{created.replace('-', '').replace(':', '')[:-1]}"
    integrity = (
        _integrity(
            started,
            eval_completed,
            run_id=run_id,
            status=integrity_status,
            details=integrity_details,
            facts=integrity_facts,
            failing=integrity_failing,
            not_applicable=integrity_na,
        )
        if trust_check
        else None
    )
    evaluators = [
        *(
            [_scenario(started, eval_completed, passed=scenario_passed, capability=HALLWAY_CAP)]
            if scenario
            else []
        ),
        *(extra_evaluators or []),
    ]
    k, n = (1, 1) if grade == "PASS" else (0, 1)
    bundle = _bundle(
        result_id="stock-seed-01",
        run_id=run_id,
        capability=HALLWAY_CAP,
        capability_title="Walk the lorem hallway demo data",
        grade=grade,
        started=started,
        trial_completed=trial_completed,
        evaluators=evaluators,
        integrity=integrity,
        advisories=advisories,
        not_run=not_run,
        description_title="Walk the lorem hallway (demo data)",
        expected=(
            "The mock hexapod starts at the lorem entrance and walks 4 m to the exit "
            "in 20 s, staying inside a 0.20 m lane."
        ),
    )
    report = _report(bundle)
    meta = _run_json(run_id=folder, created=created, variant=HALLWAY, url_id=url_id)
    return folder, report, meta


def _pose_run(
    *,
    folder: str,
    url_id: str,
    created: str,
    grade: str,
    started: str,
    completed: str,
    scenario_passed: bool,
) -> tuple[str, dict, dict]:
    run_id = f"hold-lorem-mock-hexapod-stock-{created.replace('-', '').replace(':', '')[:-1]}"
    integrity = _integrity(
        started,
        completed,
        run_id=run_id,
        status="COMPLETED",
        details=PASS_DETAILS,
        facts=FACTS_PASS,
    )
    bundle = _bundle(
        result_id="stock-seed-01",
        run_id=run_id,
        capability=POSE_CAP,
        capability_title="Hold the lorem pose demo data",
        grade=grade,
        started=started,
        trial_completed=completed,
        evaluators=[_scenario(started, completed, passed=scenario_passed, capability=POSE_CAP)],
        integrity=integrity,
        description_title="Hold the lorem pose (demo data)",
        expected="The mock hexapod holds a standing pose for 8 s without taking a step.",
    )
    report = _report(bundle)
    meta = _run_json(run_id=folder, created=created, variant=POSE, url_id=url_id)
    return folder, report, meta


def catalog() -> list[tuple[str, dict, dict]]:
    """The seven hallway runs and two pose runs, newest last here, ordered by id."""
    many_started, many_done = "2026-11-21T13:00:00Z", "2026-11-21T13:00:04Z"
    many_advisories = {
        "mock-pack-temperature": _advisory_facts(many_started, many_done),
        "mock-footfall-noise": _advisory_findings(many_started, many_done),
        "mock-long-centreline": _long_label(many_started, many_done),
    }
    advisory_started, advisory_done = "2026-11-22T10:00:00Z", "2026-11-22T10:00:04Z"
    return [
        _hallway_run(
            folder="18100001",
            url_id="18100001",
            created="2026-11-19T11:00:00Z",
            grade="PASS",
            started="2026-11-19T11:00:00Z",
            trial_completed="2026-11-19T11:00:08Z",
            eval_completed="2026-11-19T11:00:09Z",
            integrity_status="INCONCLUSIVE",
            integrity_details=INCONCLUSIVE_DETAILS,
            integrity_facts=FACTS_INCONCLUSIVE,
            integrity_na=True,
        ),
        _hallway_run(
            folder="18100002",
            url_id="18100002",
            created="2026-11-20T12:00:00Z",
            grade="FAIL",
            started="2026-11-20T12:00:00Z",
            trial_completed="2026-11-20T12:00:08Z",
            eval_completed="2026-11-20T14:10:00Z",  # late: ~2 h after the run
            scenario_passed=False,
        ),
        _hallway_run(
            folder="18100003",
            url_id="18100003",
            created="2026-11-21T13:00:00Z",
            grade="PASS",
            started=many_started,
            trial_completed=many_done,
            eval_completed=many_done,
            extra_evaluators=[_review(many_started, many_done)],
            advisories=many_advisories,
            not_run={
                "mock-camera-overlay": {
                    "outcome": "refused",
                    "reason": "Demo data: The mock camera overlay was not run: no picture was recorded.",
                    "descriptor": {"title": "Camera overlay"},
                }
            },
        ),
        _hallway_run(
            folder="18100004",
            url_id="18100004",
            created="2026-11-22T16:00:00Z",
            grade="FAIL",
            started="2026-11-22T16:00:00Z",
            trial_completed="2026-11-22T16:00:08Z",
            eval_completed="2026-11-22T16:00:09Z",
            integrity_status="ERROR",
            integrity_details=FAIL_DETAILS,
            integrity_facts=FACTS_FAIL,
            integrity_failing=["mock-stop-reasons", "mock-recording"],
        ),
        _hallway_run(
            folder="18100005",
            url_id="18100005",
            created="2026-11-23T14:00:00Z",
            grade="FAIL",
            started="2026-11-23T14:00:00Z",
            trial_completed="2026-11-23T14:00:08Z",
            eval_completed="2026-11-23T14:00:09Z",
            scenario_passed=False,
        ),
        _hallway_run(
            folder="18100006",
            url_id="18100006",
            created="2026-11-24T15:00:00Z",
            grade="PASS",
            started="2026-11-24T15:00:00Z",
            trial_completed="2026-11-24T15:00:08Z",
            eval_completed="2026-11-24T15:00:09Z",
            integrity_facts=FACTS_PASS,
            advisories={
                "mock-pack-temperature": _advisory_facts(
                    "2026-11-24T15:00:00Z", "2026-11-24T15:00:09Z"
                )
            },
        ),
        # Every evaluator on this run is advisory: no Scenario evaluator and no
        # trust check, like the evaluator repo's two mocks (#218).
        _hallway_run(
            folder="18100007",
            url_id="18100007",
            created="2026-11-22T10:00:00Z",
            grade="PASS",
            started=advisory_started,
            trial_completed=advisory_done,
            eval_completed=advisory_done,
            scenario=False,
            trust_check=False,
            extra_evaluators=[
                _advisory_only(
                    "mock-advisory-a", "Mock evaluator A", advisory_started, advisory_done
                ),
                _advisory_only(
                    "mock-advisory-b", "Mock evaluator B", advisory_started, advisory_done
                ),
            ],
        ),
        _pose_run(
            folder="18100011",
            url_id="18100011",
            created="2026-11-18T10:00:00Z",
            grade="FAIL",
            started="2026-11-18T10:00:00Z",
            completed="2026-11-18T10:00:09Z",
            scenario_passed=False,
        ),
        _pose_run(
            folder="18100012",
            url_id="18100012",
            created="2026-11-25T09:00:00Z",
            grade="PASS",
            started="2026-11-25T09:00:00Z",
            completed="2026-11-25T09:00:09Z",
            scenario_passed=True,
        ),
    ]


def write_run_folders(incoming: Path) -> list[Path]:
    incoming.mkdir(parents=True, exist_ok=True)
    return [_write_folder(incoming, name, report, meta) for name, report, meta in catalog()]


def build_mock_site(reports_dir: Path, *, incoming_dir: Path | None = None) -> Path:
    """Render the mock runs and assemble them through the ordinary site entry point."""
    reports_dir = Path(reports_dir)
    own_incoming = incoming_dir is None
    incoming = (
        Path(incoming_dir) if incoming_dir else Path(tempfile.mkdtemp(prefix="mock-reports-runs-"))
    )
    try:
        write_run_folders(incoming)
        if reports_dir.exists():
            shutil.rmtree(reports_dir)
        reports_dir.mkdir(parents=True)
        site_tool.build(
            reports_dir,
            incoming,
            now=NOW,
            days=30,
            repository=CALLER,
        )
        issues = check_reports_tree(reports_dir, repository=CALLER)
        if issues:
            raise SiteError("Generated reports/ check failed: " + "; ".join(issues))
    finally:
        if own_incoming:
            shutil.rmtree(incoming, ignore_errors=True)
    return reports_dir


def build_docs_reports(site_dir: Path) -> Path:
    """Place the assembled mock reports section at ``site_dir/reports/``."""
    return build_mock_site(Path(site_dir) / "reports")


if __name__ == "__main__":
    import sys

    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("artifacts/docs/html")
    print(build_docs_reports(dest))
