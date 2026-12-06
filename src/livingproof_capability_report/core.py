"""Versioned portable bundles: validate, load and render stored decisions; never grade."""

import copy
import csv
import hashlib
import html
import io
import json
import re
import textwrap
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator

from . import narrative
from . import html_theme
from . import links as elinks

PASS, FAIL, INSUFFICIENT, INCOMPATIBLE = ("PASS", "FAIL", "INSUFFICIENT_EVIDENCE", "INCOMPATIBLE")
GRADES = (PASS, FAIL, INSUFFICIENT, INCOMPATIBLE)
# Bundle 1.0.0 carries assessments but no decisions; the reporter no longer grades (#30).
UNGRADED = "1.0.0"


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def validate_bundle(bundle):
    """Validate the manifest, without reading evidence or assigning grades."""
    schema = decode(Path(__file__).with_name("bundle.schema.json").read_text())
    errors = sorted(Draft202012Validator(schema).iter_errors(bundle), key=lambda e: str(e.path))
    if errors:
        message = f"Invalid bundle at {list(errors[0].path)}: {errors[0].message}"
        if (
            isinstance(bundle, dict)
            and not {"schema_version", "producer", "results"}.intersection(bundle)
            and isinstance(bundle.get("requested"), str)
            and isinstance(bundle.get("observed"), str)
            and isinstance(bundle.get("motion_inhibited"), bool)
            and isinstance(bundle.get("assessments"), dict)
        ):
            message = (
                "Expected a bundle manifest containing version information, evidence paths "
                "and assessment references. This looks like an individual pause observation.\n"
                "Use the containing bundle's manifest. For the bundled example, run from "
                "the repository root:\n"
                "  livingproof-capability-report validate examples/bundle/manifest.json\n"
                "Then render it to view the verifier's stored decisions; see "
                "livingproof-capability-report --help for the full workflow.\n"
                "Do not add schema_version to the observation.\n"
                f"Details: {message}"
            )
        raise ValueError(message)
    canonical(bundle)  # Reject non-finite numbers in extension/provenance fields too.
    ids = [r["id"] for r in bundle["results"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate result identifier")
    for result in bundle["results"]:
        evidence = {e["id"] for e in result["evidence"]}
        if len(evidence) != len(result["evidence"]):
            raise ValueError("Duplicate evidence identifier")
        assessments = result["assessments"]
        if len({a["id"] for a in assessments}) != len(assessments):
            raise ValueError("Duplicate assessment identifier")
        for item in result["evidence"]:
            safe_relative(item["path"])
        for assessment in assessments:
            if not set(assessment["evidence_ids"]) <= evidence:
                raise ValueError("Assessment refers to undeclared evidence")
    return copy.deepcopy(bundle)


def safe_relative(name):
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or ":" in name
        or path.is_absolute()
        or any(p in {"", ".", ".."} for p in name.split("/"))
    ):
        raise ValueError(f"Unsafe bundle path: {name!r}")
    return path


def load_bundle(manifest):
    """Read local portable evidence only. Never fetch URLs or extract archives."""
    manifest = Path(manifest)
    bundle = validate_bundle(decode(manifest.read_text(encoding="utf-8")))
    root = manifest.parent.resolve()
    evidence_state = {}
    for result in bundle["results"]:
        evidence_state[result["id"]] = {}
        for item in result["evidence"]:
            relative = safe_relative(item["path"])
            path = root.joinpath(*relative.parts)
            # Reject all symlink components, including links that stay inside the root.
            if any(p.is_symlink() for p in [path, *path.parents] if p != root.parent):
                raise ValueError(f"Symlink evidence is unsupported: {relative}")
            if not path.resolve().is_relative_to(root):
                raise ValueError("Evidence escapes bundle directory")
            state = "missing"
            if path.is_file():
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
                state = "verified" if actual == item["sha256"] else "digest_mismatch"
            evidence_state[result["id"]][item["id"]] = state
    return {"bundle": bundle, "evidence_state": evidence_state}


def aggregate(results):
    """Partition exact contract/system/environment combinations; never grade."""
    groups = {}
    for result in results:
        key = canonical({k: result[k] for k in ("spec", "system", "environment")})
        groups.setdefault(key, []).append(result["id"])
    return [{"context": decode(key), "result_ids": ids} for key, ids in sorted(groups.items())]


def require_decisions(bundle):
    """Refuse a bundle without the verifier's decisions: the reporter never grades.

    ``bundle`` is a decoded manifest or what ``load_bundle`` returns.
    """
    if isinstance(bundle, dict) and isinstance(bundle.get("bundle"), dict):
        bundle = bundle["bundle"]
    version = bundle.get("schema_version") if isinstance(bundle, dict) else None
    if version == UNGRADED:
        raise ValueError(
            "Bundle 1.0.0 has no decisions to render, and this reporter does not grade. "
            "Assess the evidence with capability-verifier (v1.9.0 or later writes bundle 1.1.0 "
            "with its decisions and run assessments), then render that bundle's manifest"
        )


_SCENARIO_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def markdown_filename(report):
    """Markdown file name from the scenario id stored on the bundle.

    The description's scenario id wins. Otherwise the first result's capability
    is used. A value that is not a scenario id becomes ``report.markdown``.
    """
    ident = None
    bundle = report.get("source_bundle") if isinstance(report, dict) else None
    if isinstance(bundle, dict):
        description = bundle.get("description")
        scenario = description.get("scenario") if isinstance(description, dict) else None
        if isinstance(scenario, dict) and isinstance(scenario.get("id"), str):
            ident = scenario["id"]
        if ident is None:
            for result in bundle.get("results") or []:
                spec = result.get("spec") if isinstance(result, dict) else None
                if isinstance(spec, dict) and isinstance(spec.get("capability"), str):
                    ident = spec["capability"]
                    break
    if not isinstance(ident, str) or _SCENARIO_ID.fullmatch(ident) is None:
        ident = "report"
    return f"{ident}.markdown"


_SUMMARY_GRADE_KEYS = ("grade", "k", "n", "required_passes", "wilson95", "failures")


def check_grade(grade):
    """A stored summary grade must be one the verifier writes; anything else is refused."""
    if not isinstance(grade, str) or grade not in GRADES:
        raise ValueError(f"Report summary grade is {grade!r}; expected one of {', '.join(GRADES)}")
    return grade


def _header_label(report):
    """Optional stored hero label; blank, missing or non-string values are omitted."""
    value = report.get("header_label") if isinstance(report, dict) else None
    return value.strip() if isinstance(value, str) else ""


def render(
    report,
    format="json",
    links=None,
    *,
    observations=None,
    evaluator_results=None,
    evaluator_presentations=None,
    trusted_viewers=None,
    asset_root=None,
    history=None,
    retention=None,
    pinned_inputs=None,
):
    """Render stored decisions, never invoke grading or apply a current policy.

    ``history`` is an optional ``{"href", "label"}`` slot on the HTML page. Omit it
    and the page has no run-history link. ``retention`` is the caller's evidence
    retention in days, used when HTML or markdown names a pruned file. There is no
    default. ``pinned_inputs`` is the caller's list of resolved pin records
    (``name`` and ``status``); the HTML page shows a Pinned inputs section for them and
    no other format takes it. Every format refuses the same stored reports: an unknown, null or
    non-string summary grade stops JSON, Markdown, HTML, CSV and table output alike.
    """
    from .presentation import validate_presentations

    presentations = validate_presentations(evaluator_presentations, report)
    if trusted_viewers and format != "html":
        raise ValueError("Trusted viewers are supported only for HTML")
    if presentations and not report.get("summaries"):
        raise ValueError("Optional evaluator presentations require a run summary")
    if presentations and format != "html":
        raise ValueError("Optional evaluator presentations are supported only for HTML")
    if report.get("report_version") != "1.0.0":
        raise ValueError("Unsupported report version")
    source = report.get("source_bundle")
    ungraded_allowed = isinstance(source, dict) and source.get("schema_version") == "1.1.0"
    for s in report.get("summaries") or []:
        # In a 1.1.0 bundle an ungraded run leaves every grade field out entirely (#252).
        # A summary that keeps a count or interval but drops its grade, or stores a null
        # one, is refused. A 1.0.0 bundle's summary always needs its grade.
        if (
            ungraded_allowed
            and isinstance(s, dict)
            and not any(key in s for key in _SUMMARY_GRADE_KEYS)
        ):
            continue
        check_grade(s.get("grade") if isinstance(s, dict) else None)
    bundle = validate_bundle(report["source_bundle"])
    if digest(bundle) != report["source_bundle_sha256"]:
        raise ValueError("Source bundle digest does not match report")
    decisions = report["decisions"]
    # In a 1.1.0 bundle a trial with no stored decision has none in the report either
    # (#252). In a 1.0.0 bundle the reporter made every decision, so each result has one.
    if bundle.get("schema_version") == "1.1.0":
        decided = [r for r in bundle["results"] if "decision" in r]
    else:
        decided = bundle["results"]
    if (
        len(decisions) != len(decided)
        or {d["result_id"] for d in decisions} != {r["id"] for r in decided}
        or any(d["status"] not in {PASS, FAIL, INSUFFICIENT, INCOMPATIBLE} for d in decisions)
    ):
        raise ValueError("Invalid stored decisions")
    if "evidence_links" in report:
        elinks.validate(report["evidence_links"])
    history = elinks.check_history(history)
    retention = elinks.check_retention(retention)
    from . import pinned_inputs as pins

    pinned = pins.check(pinned_inputs)
    if pinned_inputs is not None and format != "html":
        raise ValueError("Pinned inputs are supported only for HTML")
    if format in {"html", "markdown"}:
        retention = elinks.ensure_retention(report, retention)
    if format == "json":
        return json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if format in {"html", "markdown", "table"}:
        # Refuse a bad advisory result before any format writes it. No advisory
        # results leaves this empty, so existing bundles render as before.
        from .evaluators import advisory_views

        advisory_views(report, evaluator_results)
    if format == "markdown":
        return narrative.markdown(report, links, retention, evidence_results=evaluator_results)
    results = {r["id"]: r for r in bundle["results"]}
    rows = [
        {
            "result_id": d["result_id"],
            "spec_tag": results[d["result_id"]]["spec"]["tag"],
            "revision": results[d["result_id"]]["spec"]["revision"],
            "environment": canonical(results[d["result_id"]]["environment"]),
            "status": d["status"],
            "reason": d["reason"],
        }
        for d in decisions
    ]
    if format == "table":
        text = terminal_table(rows, aggregate(bundle["results"]))
        from . import sections
        from .steps import compared_block, repeat_statement, stored_finding_text, success_summary

        details = []
        for s in report.get("summaries", []):
            statement = repeat_statement(s)
            if statement:
                grade = s.get("grade") or ""
                summary = f"{grade}. {statement}." if grade else f"{statement}."
            else:
                summary = success_summary(
                    s.get("k"), s.get("n"), s.get("grade"), s.get("required_passes")
                )
            block = compared_block(s)
            finding = (
                stored_finding_text(block) if block and block.get("identical") is False else ""
            )
            if finding and finding not in summary:
                summary = f"{summary} {finding}" if summary else finding
            line = f"Run {s['system']['id']}:"
            details.append(f"{line} {summary}" if summary else line)
        if "policy" in report:  # An ungraded bundle may have none (#271).
            details.append("Policy: " + canonical(report["policy"]))
        details.append("Grade revision: " + str(report.get("grade_revision", 1)))
        for decision in decisions:
            details.append(json.dumps(decision, ensure_ascii=True, sort_keys=True))
        from . import assessments

        shown = []
        for decision in decisions:
            if decision["status"] == PASS:
                continue
            # A step the decision lists in ``failures`` is already in its line above.
            listed = {f.get("check") for f in decision.get("failures") or [] if isinstance(f, dict)}
            for row in assessments.rows(results[decision["result_id"]]):
                if row["status"] == PASS or row["step"] in listed:
                    continue
                shown.append(row)
                line = f"Check {decision['result_id']} {row['step']}: {row['status']}"
                parts = (line, row["summary"], assessments.made_by(row))
                details.append(" · ".join(x for x in parts if x))
        details.extend(f"Note: {note}" for note in assessments.notes(shown))
        from .evaluators import advisory_text_lines

        details.extend(advisory_text_lines(report, evaluator_results))
        return text + "\n".join(details) + "\n"
    if format == "csv":
        if any("assessment_details" in d for d in decisions):
            for row, decision in zip(rows, decisions):
                row.update(
                    policy=report["policy"],
                    grade_revision=str(report.get("grade_revision", 1)),
                    assessments=canonical(decision.get("assessment_details", [])),
                    evidence_groups=canonical(decision.get("evidence_groups", [])),
                )
        stream = io.StringIO(newline="")
        # No stored decisions (#252) writes the header only.
        fields = (
            list(rows[0])
            if rows
            else ["result_id", "spec_tag", "revision", "environment", "status", "reason"]
        )
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            # Explicitly flattened and spreadsheet-safe; JSON remains lossless.
            writer.writerow(
                {k: "'" + v if re.match(r"^[\s]*[=+@-]", v) else v for k, v in row.items()}
            )
        return stream.getvalue()
    if format != "html":
        raise ValueError("Unknown output format")

    def escape(value):
        return html.escape(str(value), quote=True)

    from . import sections

    runs = [s for s in report.get("summaries") or [] if isinstance(s, dict)]
    in_runs = {r for s in runs for r in s.get("result_ids", [])}

    # Results outside any stored run keep these columns; no Environment JSON column (#40).
    # The status chip repeats the stored decision. It is not a new grade.
    def cell(key, value):
        if key == "status":
            cls = html_theme.CHIP.get(value, "chip")
            return f"<td><span class='{cls}'>{escape(value)}</span></td>"
        return f"<td>{escape(value)}</td>"

    columns = ("result_id", "spec_tag", "revision", "status", "reason")
    table = "".join(
        "<tr>" + "".join(cell(key, row[key]) for key in columns) + "</tr>"
        for row in rows
        if row["result_id"] not in in_runs
    )
    public = elinks.scrub_public(report)
    full = escape(json.dumps(public, indent=2, ensure_ascii=False, allow_nan=False))
    evidence = elinks.html_block(report, retention)
    nav = html_theme.history_markup(history)
    summary = html_summary(report, bundle, escape)
    detail = "".join(
        "<section class='run-detail'>"
        + sections.failures(report, s)
        + sections.trials(report, s, retention)
        + "</section>"
        for s in runs
    )
    others = ""
    if table:
        others = (
            ("<h2>Other results</h2>" if runs else "")
            + "<table class='results'><thead><tr><th>Result</th><th>Catalog</th>"
            "<th>Revision</th><th>Status</th><th>Reason</th></tr></thead><tbody>"
            + table
            + "</tbody></table>"
        )
    lossless = (
        "<details class='lossless'><summary>Full lossless report</summary><pre>"
        + full
        + "</pre></details>"
    )
    if runs:
        from .evaluators import summary_front

        from .trusted_viewer import viewer_panels

        panels = viewer_panels(trusted_viewers, report, asset_root)
        # The cards show only what their evaluators declared. The reporter-built
        # scenario panels are not rendered; the rest of the run record stays at run
        # level, after the cards (#207).
        front = summary_front(
            report,
            evaluator_results,
            presentations=presentations,
            viewer_panels=panels,
        )
        return html_theme.page(
            title="Living Proof Labs capability report",
            lede=(
                "Fixture evidence, not robot safety certification. Stored decisions; "
                "no regrading. Incompatible environments and revisions remain separate."
            ),
            summary=summary,
            detail=detail,
            table=others,
            evidence=evidence,
            pins=pins.section(pinned),
            full=lossless,
            steps=front,
            history=nav,
            header_label=_header_label(report),
        )
    return html_theme.page(
        title="Living Proof Labs capability report",
        lede=(
            "Fixture evidence, not robot safety certification. Stored decisions; "
            "no regrading. Incompatible environments and revisions remain separate."
        ),
        summary=summary,
        detail=detail,
        table=others,
        evidence=evidence,
        full=(
            "<details class='lossless'><summary>Full lossless report</summary><pre>"
            + full
            + "</pre></details>"
        ),
        history=nav,
        header_label=_header_label(report),
    )


def html_summary(report, bundle, escape):
    """The supplied run summaries and provenance, shown above the trial table.

    Everything comes from stored fields (``summaries``, ``policy``, the source bundle's
    ``assessment`` and ``producer``); a field that is absent is left out, and nothing is
    graded or recalculated here.
    """

    def ref(value):
        if not isinstance(value, dict):
            return None if value is None else str(value)
        name = value.get("id") or value.get("tag")
        version = value.get("version") or value.get("revision")
        return f"{name}@{version}" if name and version else name

    from .provenance import commit_link

    def items(pairs, references=None):
        return "".join(
            f"<dt>{escape(k)}</dt><dd>{(references or {}).get(k, escape(v))}</dd>"
            for k, v in pairs
            if v not in (None, "")
        )

    from .steps import (
        compared_block,
        repeat_statement,
        required_percentage,
        stored_finding_text,
        success_count,
    )

    parts = []
    for s in report.get("summaries") or []:
        if "grade" in s:  # an ungraded run stores no grade (#252)
            check_grade(s.get("grade"))
        spec = s.get("spec") if isinstance(s.get("spec"), dict) else {}
        statement = repeat_statement(s)
        # Repeats that disagreed show the verifier's stored finding, word for word,
        # beside the stored outcome. The run card no longer carries it (#226).
        block = compared_block(s)
        finding = stored_finding_text(block) if block and block.get("identical") is False else ""
        stored = [text for text in (statement, finding) if text]
        if stored:
            observed = "; ".join(stored)
        else:
            counted = success_count(s.get("k"), s.get("n"))
            observed = f"{counted}; overall {s['grade']}" if counted and s.get("grade") else counted
        required = required_percentage(s.get("required_passes"), s.get("n"))
        title = " ".join(x for x in (ref(s.get("system")), s.get("grade")) if x)
        parts.append(
            f"<section class='run'><h3>{escape(title or 'Run')}</h3><dl>"
            + items(
                [
                    ("Robot", ref(s.get("system"))),
                    ("Run", s.get("run_id")),
                    ("Overall status", s.get("grade")),
                    ("Observed", observed),
                    ("Threshold", required),
                    ("Capability", s.get("capability")),
                    ("Spec", spec or None),
                    ("Environment", ref(s.get("environment"))),
                ],
                {
                    "Spec": commit_link(spec)
                    + (f" revision {escape(spec['revision'])}" if spec.get("revision") else "")
                },
            )
            + "</dl></section>"
        )
    assessment = bundle.get("assessment") if isinstance(bundle.get("assessment"), dict) else {}
    producer = bundle.get("producer") if isinstance(bundle.get("producer"), dict) else {}
    provenance = items(
        [
            ("Policy", report.get("policy")),
            ("Grade revision", str(report.get("grade_revision", 1))),
            ("Aggregation", ref(assessment.get("aggregation"))),
            ("Assessment format", assessment.get("format")),
            ("Assessed by", producer or None),
            ("Bundle", bundle.get("schema_version") and f"schema {bundle['schema_version']}"),
        ],
        {"Assessed by": commit_link(producer, assessor=True)},
    )
    if not parts and not provenance:
        return ""
    return (
        "<section id='summary'><h2>Summary</h2>"
        + "".join(parts)
        + (f"<h3>Provenance</h3><dl>{provenance}</dl>" if provenance else "")
        + "</section>"
    )


def terminal_table(rows, groups):
    """Plain ASCII table of stored decisions; safe for terminals and redirected output."""

    def safe(value):
        # Escape terminal controls (including ANSI and bidi controls), preserve data in exports.
        return json.dumps(str(value), ensure_ascii=True)[1:-1]

    columns = [
        ("Result", "result_id", 30),
        ("Catalog", "spec_tag", 10),
        ("Revision", "revision", 8),
        ("Status", "status", 21),
    ]
    widths = [
        min(limit, max([len(title), *(len(safe(row[key])) for row in rows)]))
        for title, key, limit in columns
    ]
    separator = "-+-".join("-" * width for width in widths)
    lines = [
        "Living Proof Labs capability report",
        "Stored decisions; no regrading.",
        "",
        " | ".join(title.ljust(width) for (title, _, _), width in zip(columns, widths)),
        separator,
    ]
    for row in rows:
        cells = [
            textwrap.wrap(safe(row[key]), width=width) or [""]
            for (_, key, _), width in zip(columns, widths)
        ]
        for index in range(max(map(len, cells))):
            lines.append(
                " | ".join(
                    (cell[index] if index < len(cell) else "").ljust(width)
                    for cell, width in zip(cells, widths)
                ).rstrip()
            )
    lines += ["", "Separate contexts (no overall grade):"]
    for group in groups:
        context = group["context"]
        lines.append("  " + safe(canonical(context)))
        lines.append("    Results: " + ", ".join(safe(i) for i in group["result_ids"]))
    lines += [
        "",
        "Fixture evidence, not robot safety certification.",
        "Use --format json/html/csv for full export details.",
    ]
    return "\n".join(lines) + "\n"
