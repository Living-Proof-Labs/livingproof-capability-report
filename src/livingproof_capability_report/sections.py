"""HTML sections (#39 header, #40 context card, failure section and trial grid).

Everything shown is a stored value: the bundle's top-level ``description`` (specs v1.9.0
text), each result's ``provenance.limits`` and per-trial ``decision`` (``primary_failure``,
``secondary_failures``), and the assessment run's ``failure_summary`` and ``worst``
(capability-verifier v1.12.0). Nothing is counted, ranked, derived or re-graded here: a
field that an older bundle lacks is left out with a short note saying which producer adds
it, rather than being recomputed.
"""

import html

from . import assessments, html_theme, narrative
from .links import html_links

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


def _seed(result, decision):
    """The trial number that keys this result's per-trial evidence links.

    Older bundles store it as ``original_result.seed`` or a ``failures[].seed``. A bundle
    whose trials are seedless stores only ``original_result.index``, and its evidence
    links carry that index in their ``seed`` field, so the index is the key there.
    """
    original = _dict(result.get("original_result"))
    seed = original.get("seed")
    if seed is None:
        for f in _list(decision.get("failures")):
            if isinstance(f, dict) and f.get("seed") is not None:
                return f["seed"]
        return original.get("index")
    return seed


def failures(report, summary):
    """#40 failure section. The reporter draws none of its own any more: no "Why trials
    failed" section or Primary failure table (#229), and no "Worst value per check" table
    or "No worst values stored" sentence (#230). No evaluator declares those values."""
    return ""


def _value(inner):
    """One grid item for a stacked failed-trials cell; empty cells stay truly empty."""
    return f"<span class='cell-value'>{inner}</span>" if inner else ""


def _checks(result):
    """A trial's stored per-step results as a list, or empty without assessments."""
    rows = assessments.rows(result)
    items = []
    for row in rows:
        chip = html_theme.CHIP.get(row["status"], "chip")
        by = assessments.made_by(row)
        by_html = f" <small>{esc(by)}</small>" if by else ""
        summary = f" {esc(row['summary'])}" if row["summary"] else ""
        items.append(
            f"<li class='check'><span class='{chip}'>{esc(row['status'])}</span> "
            f"<strong>{esc(row['step'])}</strong>{summary}{by_html}</li>"
        )
    if not items:
        return ""
    # A placeholder note is provenance for the list, shown once under its heading.
    notes = "".join(
        f"<p class='meta check-note'>{esc(note)}</p>" for note in assessments.notes(rows)
    )
    return (
        f"{notes}<ul class='checks' style='list-style:none;margin:0;padding:0'>"
        f"{''.join(items)}</ul>"
    )


def trials(report, summary, retention=None):
    """#40 trial list: each non-passing trial with its stored status and evidence links,
    passes as chips. The reporter writes no failure wording or column of its own (#231)."""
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
        seed = _seed(result, decision)
        label = f"{narrative.repeat_name(result)} {seed}" if seed is not None else rid
        linked = html_links(per_seed.get(seed, []), retention)
        links = f" {linked}" if linked else ""
        if decision.get("status") == PASS:
            chips.append(f"<li class='chip pass' title='{esc(rid)}'>{esc(label)}{links}</li>")
            continue
        rows.append((rid, label, decision.get("status", ""), _checks(result), links))
    out = [f"<section class='trials'><h3>Trials · {esc(narrative._robot(summary['system']))}</h3>"]
    if rows:
        body = "".join(
            f"<tr><td data-label='Trial' title='{esc(rid)}'>{esc(label)}</td>"
            f"<td data-label='Status'>{esc(status)}</td>"
            f"<td data-label='Evidence'>{_value(links.strip())}</td></tr>"
            for rid, label, status, _, links in rows
        )
        out.append(
            "<table class='failed'><thead><tr><th>Trial</th><th>Status</th>"
            f"<th>Evidence</th></tr></thead><tbody>{body}</tbody></table>"
        )
        # Each listed trial's stored per-step results, under the table so its columns stay.
        for rid, label, _, checks, _ in rows:
            if checks:
                out.append(
                    f"<div class='trial-checks' data-result='{esc(rid)}'>"
                    f"<p>Checks · {esc(label)}</p>{checks}</div>"
                )
    if chips:
        out.append("<p>Passed:</p><ul class='chips'>" + "".join(chips) + "</ul>")
    out.append("</section>")
    return "".join(out)
