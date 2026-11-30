"""HTML sections (#39 header, #40 context card, failure section and trial grid).

Everything shown is a stored value: the bundle's top-level ``description`` (specs v1.9.0
text), each result's ``provenance.limits`` and per-trial ``decision`` (``primary_failure``,
``secondary_failures``), and the assessment run's ``failure_summary`` and ``worst``
(capability-verifier v1.12.0). Nothing is counted, ranked, derived or re-graded here: a
field that an older bundle lacks is left out with a short note saying which producer adds
it, rather than being recomputed.
"""

import html

from . import legacy_evidence
from . import narrative
from .links import html_links
from .steps import (
    disagreement_text,
    failure_count,
    success_count,
)

PASS, FAIL = narrative.PASS, narrative.FAIL


def esc(value):
    return html.escape(str(value), quote=True)


def num(value):
    """A stored number as written, unrounded (27.0 reads 27)."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def stored_run(report, summary):
    """The bundle's assessment run behind a report summary (same result_ids), or {}."""
    runs = _dict(report["source_bundle"].get("assessment")).get("runs")
    for run in _list(runs):
        if isinstance(run, dict) and run.get("result_ids") == summary.get("result_ids"):
            return run
    return {}


def words(f):
    """One stored failure in words; observed and limit as stored, two decimals."""
    fmt = narrative._fmt
    stored = legacy_evidence.failure_words(f, fmt, num)
    if stored is not None:
        return stored
    t = f" at {fmt(f['t'])} s" if f.get("t") is not None else ""
    check = f.get("check")
    obs, lim = f.get("observed"), f.get("limit")
    if obs is None:
        return f"{check} not measured"
    return f"{check}: {fmt(obs, lim)} {f.get('unit', '')} vs {fmt(lim, obs)}{t}"


def _seed(result, decision):
    seed = _dict(result.get("original_result")).get("seed")
    if seed is None:
        for f in _list(decision.get("failures")):
            if isinstance(f, dict) and f.get("seed") is not None:
                return f["seed"]
    return seed


def why_lines(report, summary):
    """Markdown bullets from the stored failure_summary and worst values, or None."""
    run = stored_run(report, summary)
    fs = _dict(run.get("failure_summary"))
    if not fs:
        return None
    worst = {w.get("check"): w for w in _list(run.get("worst")) if isinstance(w, dict)}
    ids = summary.get("result_ids") or []
    one = narrative.repeat_name(report=report, result_ids=ids)
    many = narrative.repeat_name(report=report, result_ids=ids, plural=True)
    lines = []
    for b in _list(fs.get("by_primary")):
        if not isinstance(b, dict):
            continue
        w = worst.get(b.get("check"), {})
        tail = ""
        if w.get("observed") is not None:
            tail = f" — worst {num(w['observed'])} {w.get('unit', '')} ({one} {w.get('seed')})"
        seeds = ", ".join(str(x) for x in _list(b.get("seeds")))
        lines.append(
            f"- {b.get('count')}× {legacy_evidence.what(b.get('check')) or b.get('check')} "
            f"(primary) — {many} {seeds}{tail}"
        )
    return lines


def actual(report, summary):
    fs = _dict(stored_run(report, summary).get("failure_summary"))
    if not fs:
        return narrative._verdict(summary)
    failed = fs.get("failed_trials")
    if not failed:
        counted = success_count(summary.get("k"), summary.get("n"))
        disagreed = disagreement_text(summary)
        if disagreed:
            return disagreed
        return f"No trial failed: {counted}." if counted else "No trial failed."
    ids = summary.get("result_ids") or []
    parts = []
    for b in _list(fs.get("by_primary")):
        if not isinstance(b, dict):
            continue
        listed = _list(b.get("seeds"))
        name = narrative.repeat_name(report=report, result_ids=ids, plural=len(listed) != 1)
        parts.append(
            f"{legacy_evidence.what(b['check']) or b['check']} in {b['count']} "
            f"({name} {', '.join(str(s) for s in listed)})"
        )
    text = failure_count(failed, summary.get("n")) or f"{failed} failures"
    if parts:
        text += "; primary failure: " + "; ".join(parts)
    disagreed = disagreement_text(summary)
    return f"{text}. {disagreed}" if disagreed else text + "."


def failures(report, summary):
    """#40 failure section. The reporter draws none of its own any more: no "Why trials
    failed" section or Primary failure table (#229), and no "Worst value per check" table
    or "No worst values stored" sentence (#230). No evaluator declares those values."""
    return ""


def _value(inner):
    """One grid item for a stacked failed-trials cell; empty cells stay truly empty."""
    return f"<span class='cell-value'>{inner}</span>" if inner else ""


def trials(report, summary, retention=None):
    """#40 trial grid: one row per non-passing trial, passes as chips; no JSON column."""
    results = {r["id"]: r for r in report["source_bundle"]["results"]}
    decisions = {d["result_id"]: d for d in report["decisions"]}
    stored = _dict(report.get("evidence_links"))
    per_seed = {}
    for e in _list(stored.get("links")):
        if isinstance(e, dict) and "seed" in e:
            per_seed.setdefault(e["seed"], []).append(e)
    rows, chips = [], []
    for rid in summary.get("result_ids", []):
        result, decision = results.get(rid, {}), decisions.get(rid, {})
        bundle_decision = _dict(result.get("decision"))
        seed = _seed(result, decision)
        label = f"{narrative.repeat_name(result)} {seed}" if seed is not None else rid
        linked = html_links(per_seed.get(seed, []), retention)
        links = f" {linked}" if linked else ""
        if decision.get("status") == PASS:
            chips.append(f"<li class='chip pass' title='{esc(rid)}'>{esc(label)}{links}</li>")
            continue
        primary = bundle_decision.get("primary_failure")
        if isinstance(primary, dict):
            main = words(primary)
            rest = [
                words(f)
                for f in _list(bundle_decision.get("secondary_failures"))
                if isinstance(f, dict)
            ]
            then = ("then " + "; then ".join(rest)) if rest else ""
        else:
            main = decision.get("reason", "")
            then = ""
        rows.append(
            f"<tr><td data-label='Trial' title='{esc(rid)}'>{esc(label)}</td>"
            f"<td data-label='Status'>{esc(decision.get('status', ''))}</td>"
            f"<td data-label='Primary failure, then the others'>"
            f"<span class='cell-value'>{esc(main)}<br>"
            f"<span class='muted'>{esc(then)}</span></span></td>"
            f"<td data-label='Evidence'>{_value(links.strip())}</td></tr>"
        )
    out = [f"<section class='trials'><h3>Trials · {esc(narrative._robot(summary['system']))}</h3>"]
    if rows:
        out.append(
            "<table class='failed'><thead><tr><th>Trial</th><th>Status</th>"
            "<th>Primary failure, then the others</th><th>Evidence</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table>"
        )
    if chips:
        out.append("<p>Passed:</p><ul class='chips'>" + "".join(chips) + "</ul>")
    out.append("</section>")
    return "".join(out)
