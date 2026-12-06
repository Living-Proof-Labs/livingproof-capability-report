"""Markdown report from stored decisions and run assessments.

Each result is one trial. Evidence 1.0.0 numbers it by seed; evidence 2.0.0 numbers
identical trials by index and stores that index in the same ``seed`` fields. Status,
failures and the run's k of N, interval and grade are the capability verifier's
(bundle 1.1.0); nothing here grades. Failed checks carry structured fields
{check, observed, limit, unit, t, seed, wall}. Step names and limit lines come from
the bundle's scenario description. Checks recorded in the frozen evidence format
are read by ``legacy_evidence``.
"""

from . import legacy_evidence

PASS, FAIL, INSUFFICIENT, INCOMPATIBLE = "PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE"
ORDER = legacy_evidence.order()


MARKER = "<!-- livingproof-verification -->"
GRADE = {
    PASS: "✅ PASS",
    FAIL: "❌ FAIL",
    INSUFFICIENT: "⚠️ INSUFFICIENT EVIDENCE",
    INCOMPATIBLE: "⚠️ INCOMPATIBLE",
}


def _label(value, where):
    """Display label for a stored grade or status; a malformed one is a clear error."""
    if not isinstance(value, str) or value not in GRADE:
        raise ValueError(f"Report {where} is {value!r}; expected one of {', '.join(GRADE)}")
    return GRADE[value]


def _fmt(value, other=None, decimals=2):
    """Fixed decimals; one more digit at a time only when value and other would read equal."""
    if value is None:
        return "—"
    for d in range(decimals, 7):
        if other is None or f"{value:.{d}f}" != f"{other:.{d}f}":
            return f"{value:.{d}f}"
    return f"{value:.6g}"


def _wall(name):
    side = (name or "").removeprefix("wall-")
    return f"{side} wall" if side else "a wall"


def _robot(system):
    robot, _, conf = system["id"].partition("/")
    return f"{robot} · {conf}" if conf else robot


def repeat_name(result=None, *, report=None, result_ids=(), plural=False, capital=False):
    """``trial`` for evidence 2.0.0, ``seed`` for the earlier run model.

    2.0.0 is the result that stores ``original_result.index``, or whose
    ``provenance.plan.trials`` is a dict with ``count`` (1.0.0 stores an int plus
    ``plan.seeds``). ``original_result.seed`` equals the index on 2.0.0, so the
    number is not a signal. Either marker selects ``trial``.
    """
    if result is None and isinstance(report, dict):
        results = {
            item["id"]: item
            for item in (report.get("source_bundle") or {}).get("results") or []
            if isinstance(item, dict) and "id" in item
        }
        result = next((results[i] for i in result_ids if i in results), None)
    original, plan = {}, {}
    if isinstance(result, dict):
        if isinstance(result.get("original_result"), dict):
            original = result["original_result"]
        provenance = result.get("provenance")
        if isinstance(provenance, dict) and isinstance(provenance.get("plan"), dict):
            plan = provenance["plan"]
    word = "trial" if "index" in original or isinstance(plan.get("trials"), dict) else "seed"
    if plural:
        word += "s"
    if capital:
        word = word.capitalize()
    return word


def _interval(w):
    return f"{round(w[0] * 100)}–{round(w[1] * 100)}%"


def _verdict(run):
    from .steps import compared_block, repeat_statement, stored_finding_text, success_summary

    subject = f"{_robot(run['system'])} {'passes' if run['grade'] == PASS else 'does not pass'}"
    block = compared_block(run)
    if block is not None:
        # One stored outcome. The statement or the finding text, not a rate.
        parts = [str(run["grade"])]
        statement = repeat_statement(run)
        detail = stored_finding_text(block)
        if statement:
            parts.append(statement)
        elif detail:
            parts.append(detail)
        text = ". ".join(parts)
        if not text.endswith("."):
            text += "."
        return f"{subject} {run['spec']['capability']}: {text}"
    if run["grade"] in (PASS, FAIL):
        summary = success_summary(
            run.get("k"), run.get("n"), run.get("grade"), run.get("required_passes")
        )
        return f"{subject} {run['spec']['capability']}: {summary}"
    return f"{_robot(run['system'])} cannot be graded on {run['spec']['capability']}: {_label(run['grade'], 'summary grade')}."


def markdown(report, links=None, retention=None, evidence_results=None):
    """PR-comment summary in Art's layout (review of 2026-11-01); update one comment in place."""
    runs = report.get("summaries", [])
    # An ungraded run (no grade stored, #252) gets no verdict, grade row or failures.
    graded = [s for s in runs if "grade" in s]
    results = {r["id"]: r for r in report["source_bundle"]["results"]}
    lines = [MARKER]
    if runs:
        plans = {canonical_plan(results[s["result_ids"][0]]) for s in runs}
        for plan in sorted(plans):
            lines.append(f"## {plan}")
        # #39 header: the stored verdict above the table. No Expected, Actual or failure
        # bullets of the reporter's own: no evaluator declares them (#233).
        lines += ["", *[_verdict(s) for s in graded]]
        from .steps import repeat_statement, required_percentage, success_count

        if graded:
            lines += [
                "",
                "| Robot · configuration | Grade | Passed | Needs |",
                "|---|---|---|---|",
            ]
        for s in graded:
            passed = repeat_statement(s) or success_count(s.get("k"), s.get("n")) or "—"
            needs = required_percentage(s.get("required_passes"), s.get("n")) or "—"
            lines.append(
                f"| {_robot(s['system'])} {s['system']['version']} | "
                f"**{_label(s['grade'], 'summary grade')}** | {passed} | {needs} |"
            )
        from .evaluators import advisory_markdown_lines, markdown_line

        contributing = markdown_line(report)
        block = [contributing] if contributing else []
        block.extend(advisory_markdown_lines(report, evidence_results))
        if block:
            lines += ["", *block]
        for s in runs:
            assets = [(r, results[r]["provenance"].get("assets")) for r in s["result_ids"]]
            assets = [(r, a) for r, a in assets if isinstance(a, dict) and a.get("thumbnail")]
            if assets:
                status = {d["result_id"]: d["status"] for d in report["decisions"]}
                fails = [x for x in assets if status.get(x[0]) == FAIL]
                passes = [x for x in assets if status.get(x[0]) == PASS]
                cells = [
                    f"[![{label} {r}]({a['thumbnail']})]({a.get('clip', a['thumbnail'])})"
                    for label, pick in (("worst fail", fails), ("pass", passes))
                    if pick
                    for r, a in pick[:1]
                ]
                lines += ["", f"{_robot(s['system'])}: " + " ".join(cells)]
        from . import links as evidence_links

        for s in runs:
            found = evidence_links.lines(report, s, retention)
            if found:
                head = f"**Evidence links · {_robot(s['system'])}**" if len(runs) > 1 else None
                lines += ["", *([head] if head else []), *found]
        if links:
            row = [
                f"[{label}]({links[key]})"
                for key, label in (
                    ("report", "Full report"),
                    ("clips", "All clips"),
                    ("lock_diff", "Lock diff"),
                )
                if links.get(key)
            ]
            if row:
                lines += ["", " · ".join(row)]
        for s in graded:
            sample = results[s["result_ids"][0]]
            name = repeat_name(sample)
            head = repeat_name(sample, capital=True)
            lines += [
                "",
                f"<details><summary>Per-{name} failures · {_robot(s['system'])}</summary>",
                "",
            ]
            checks = _check_lines(report, s, results)
            if not s["failures"] and not checks:
                lines.append("No failed checks.")
            by_check = {}
            for f in s["failures"]:
                by_check.setdefault(f["check"], []).append(f)
            ordered = [c for c in ORDER if c in by_check]
            ordered += [c for c in by_check if c not in ordered]
            for check in ordered:
                items = sorted(
                    by_check[check], key=lambda f: (f["seed"] is None, f["seed"] or 0, f["t"] or 0)
                )
                lines += [f"**{check}**", ""]
                if legacy_evidence.is_contact(check):
                    lines += [f"| {head} | Contact |", "|---|---|"]
                    lines += [
                        f"| {f['seed']} | touched {_wall(f.get('wall'))} at {_fmt(f['t'])} s |"
                        for f in items
                    ]
                else:
                    unit = items[0]["unit"]
                    lines += [
                        f"| {head} | Observed ({unit}) | Limit ({unit}) | t (s) |",
                        "|---|---|---|---|",
                    ]
                    lines += [
                        f"| {f['seed']} | {_fmt(f['observed'], f['limit'])} | "
                        f"{_fmt(f['limit'], f['observed'])} | {_fmt(f['t'])} |"
                        for f in items
                    ]
                lines.append("")
            if checks:
                lines += checks + [""]
            lines.append("</details>")
    others = [
        d for d in report["decisions"] if not any(d["result_id"] in s["result_ids"] for s in runs)
    ]
    if others:
        lines += ["", "| Result | Grade | Reason |", "|---|---|---|"]
        lines += [
            f"| `{d['result_id']}` | **{GRADE[d['status']]}** | {d['reason'].replace('|', '/')} |"
            for d in others
        ]
    from .provenance import commit_link

    catalogs = sorted({commit_link(s["spec"]) for s in runs}) or sorted(
        {commit_link(r["spec"]) for r in results.values()}
    )
    # An ungraded bundle may have no policy (#271).
    footer = [f"Policy {report['policy']}"] if "policy" in report else []
    footer.append("catalog " + ", ".join(catalogs))
    footer += [f"run {s['run_id']}" for s in runs if s.get("run_id")]
    note = next(
        (item for item in (legacy_evidence.mujoco_note(report, run) for run in runs) if item),
        None,
    )
    if note:
        footer.append(note)
    footer += ["stored decisions, no regrading", "simulation evidence, not hardware validation"]
    lines += ["", "<sub>" + " · ".join(footer) + "</sub>"]
    notes = sorted({s["prototype"] for s in runs if s.get("prototype")})
    if notes:
        lines += ["", "<sub>" + " ".join(notes) + "</sub>"]  # own paragraph, one line
    return "\n".join(lines) + "\n"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _check_lines(report, summary, results):
    """Stored per-step results that did not pass, for each trial that did not (or []).

    A step the trial's decision already lists in ``failures`` is in the table above, so it
    is not repeated here. A placeholder note is shown once, under the table.
    """
    from . import assessments, sections

    status = {d["result_id"]: d["status"] for d in report["decisions"]}
    decisions = {d["result_id"]: d for d in report["decisions"]}
    rows, shown = [], []
    for rid in summary["result_ids"]:
        if status.get(rid) == PASS or rid not in results:
            continue
        result = results[rid]
        decision = decisions.get(rid, {})
        listed = {f.get("check") for f in decision.get("failures") or [] if isinstance(f, dict)}
        seed = sections._seed(result, decision)
        trial = f"{repeat_name(result)} {seed}" if seed is not None else rid
        for row in assessments.rows(result):
            if row["status"] == PASS or row["step"] in listed:
                continue  # The comment names the checks that did not pass; the page lists all.
            shown.append(row)
            rows.append(
                f"| {_cell(trial)} | {_cell(row['step'])} | {_cell(row['status'])} | "
                f"{_cell(row['summary'])} | {_cell(assessments.made_by(row))} |"
            )
    if not rows:
        return []
    return [
        "**Checks**",
        "",
        "| Trial | Step | Status | Summary | Evaluator |",
        "|---|---|---|---|---|",
        *rows,
        *(
            ["", *(_cell(note) for note in assessments.notes(shown))]
            if assessments.notes(shown)
            else []
        ),
    ]


def canonical_plan(result):
    """Header: scenario, N, command speed, pass bar and the lock it came from."""
    from .steps import required_percentage

    prov = result["provenance"]
    plan = prov.get("plan") or {}
    spec = result["spec"]
    # 1.0.0 stores an int. 2.0.0 stores {"count": N}, which must not render as a dict.
    trials = plan.get("trials", "?")
    count = trials["count"] if isinstance(trials, dict) else trials
    record = prov.get("reproducibility")
    compared = isinstance(record, dict) and record.get("compared") is True
    parts = [f"{spec['capability']}@{spec['revision']}"]
    if compared:
        # plan.trials.count is how many repeats were compared, not a sample size.
        if type(count) is int:
            parts.append(f"{count} repeats")
    else:
        parts.append(f"N={count}")
    if "command_speed" in plan:
        parts.append(f"{_fmt(plan['command_speed'])} m/s")
    if "required_passes" in plan:
        # "90% required" from the shared helper; the header already says pass bar.
        acceptance = required_percentage(plan.get("required_passes"), count)
        if acceptance:
            parts.append(f"pass bar {acceptance.removesuffix(' required')}")
    lock = prov.get("lock")
    if isinstance(lock, dict) and isinstance(lock.get("sha256"), str):
        parts.append(f"`{lock.get('path', 'verification.lock.json')} @ {lock['sha256'][:7]}`")
    return " · ".join(parts)
