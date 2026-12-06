"""A result's stored ``assessments`` (bundle 1.1.0), passed through for display.

One entry per declared step verdict: the step, its stored status, its stored rationale
and the evaluator that wrote it. Nothing is computed, ranked or re-graded here, and the
stored order is kept. A bundle whose results carry no assessments yields no rows, so
every format renders it exactly as before.

A trial whose decision already stores ``failures`` keeps showing those, as before. The
assessments are listed for a trial whose decision stores none (a v6 bundle), which is
where the failing check was otherwise missing from the report (#401).

An assessment written for an unreleased evaluator stores the placeholder ``0.0.0`` as
its version and the real one in ``provenance.evaluator_version``, with a ``note``. The
placeholder is never shown as a version: the real one is, with the note.
"""

PLACEHOLDER = "0.0.0"


def _dict(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) else ""


def rows(result):
    """Display rows for ``result``: step, status, summary, evaluator, version, note."""
    out = []
    for item in _dict(result).get("assessments") or []:
        if not isinstance(item, dict):
            continue
        prov = _dict(item.get("provenance"))
        ident = _text(item.get("id"))
        step = _text(prov.get("step")) or ident.rsplit("/", 1)[-1]
        version, note = _text(item.get("version")), ""
        if version == PLACEHOLDER:
            version = _text(prov.get("evaluator_version"))
            note = _text(prov.get("note"))
        out.append(
            {
                "step": step,
                "status": _text(item.get("status")),
                "summary": _text(item.get("rationale")),
                "evaluator": _text(item.get("evaluator")),
                "version": version,
                "note": note,
            }
        )
    return out


def made_by(row):
    """``evaluator version`` as stored, or whichever of the two is known."""
    return " ".join(part for part in (row["evaluator"], row["version"]) if part)


def shown(result, decision):
    """Rows to list for a trial: its assessments when the decision stores no failures."""
    if _dict(decision).get("failures"):
        return []
    return rows(result)
