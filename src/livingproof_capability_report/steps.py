"""Success wording and stored-repeat text for the report.

Counts become words ("12 successes, 60%") and the stored reproducibility
statement, finding and disagreement text are read back as stored. Nothing here
grades. The Scenario step panels this module used to draw are gone (#207, #213):
an evaluator that wants step panels declares them through the evaluator contract.
``durations_by_result`` reads observation ``duration_s`` when that file is readable
beside the manifest.
"""

import json
from pathlib import Path

from .core import safe_relative


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def durations_by_result(bundle, root):
    """``duration_s`` from each result's evidence JSON, when the file is present.

    Missing, unreadable or non-observation files are skipped. Symlinks are not followed.
    """
    found = {}
    if not isinstance(bundle, dict) or root is None:
        return found
    root = Path(root).resolve()
    for result in bundle.get("results") or []:
        if not isinstance(result, dict) or "id" not in result:
            continue
        for item in result.get("evidence") or []:
            duration = _duration(root, item)
            if duration is not None:
                found[result["id"]] = duration
                break
    return found


def _duration(root, item):
    if not isinstance(item, dict) or not isinstance(item.get("path"), str):
        return None
    try:
        relative = safe_relative(item["path"])
    except ValueError:
        return None
    file = root.joinpath(*relative.parts)
    if any(path.is_symlink() for path in [file, *file.parents] if path != root.parent):
        return None
    if not file.is_file():
        return None
    try:
        if not file.resolve().is_relative_to(root):
            return None
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    duration = data.get("duration_s") if isinstance(data, dict) else None
    return duration if _number(duration) else None


def describe_success(passed, total):
    """Words and ring fill for a success count.

    The check and the complete-success sentence require every trial to have passed.
    A rounded 100 with one miss is ">99%"; a rounded 0 with one success is "<1%".
    """
    if not _number(passed) or not _number(total) or int(total) <= 0:
        return None
    passed, total = int(passed), int(total)
    exact = 100 * passed / total
    rounded = int(round(exact))
    complete = passed == total
    if complete:
        face = "100%"
    elif passed > 0 and rounded == 0:
        face = "<1%"
    elif passed < total and rounded == 100:
        face = ">99%"
    else:
        face = f"{rounded}%"
    return {"face": face, "phrase": f"{face} success", "complete": complete, "fill": exact}


def _counted(count, total, singular):
    """'{count} successes, 60%'. Never a k-of-n fraction."""
    shown = describe_success(count, total)
    if shown is None:
        return None
    number = int(count)
    plural = {"success": "successes", "failure": "failures"}.get(singular, f"{singular}s")
    word = singular if number == 1 else plural
    return f"{number} {word}, {shown['face']}"


def success_count(passed, total):
    return _counted(passed, total, "success")


def compared_block(summary):
    """The stored reproducibility object when this run compared its repeats.

    Anything else, including a missing key, is a k-of-n run and keeps that
    rendering. No count or bound is filled in here.
    """
    if not isinstance(summary, dict):
        return None
    block = summary.get("reproducibility")
    if isinstance(block, dict) and block.get("compared") is True:
        return block
    return None


def repeat_statement(summary):
    """``reproducibility.statement`` when it is stored text, else None."""
    block = compared_block(summary)
    if block is None:
        return None
    statement = block.get("statement")
    if isinstance(statement, str) and statement.strip():
        return statement.strip()
    return None


def stored_finding_text(block):
    """The finding's stored text. A missing finding adds nothing."""
    if not isinstance(block, dict):
        return ""
    finding = block.get("finding")
    if isinstance(finding, str) and finding.strip():
        return finding.strip()
    if isinstance(finding, dict):
        detail = finding.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
    return ""


def disagreement_text(summary):
    """Stored statement and finding when compared repeats disagreed, else None.

    Only ``identical`` set to false counts. Agreeing repeats, a single trial and
    a run without a ``reproducibility`` key keep their wording. No count is added.
    """
    block = compared_block(summary)
    if block is None or block.get("identical") is not False:
        return None
    parts = ["The repeats disagreed."]
    statement = repeat_statement(summary)
    if statement:
        parts.append(statement if statement.endswith(".") else statement + ".")
    finding = stored_finding_text(block)
    if finding:
        parts.append(finding if finding.endswith(".") else finding + ".")
    return " ".join(parts)


def failure_count(failed, total):
    return _counted(failed, total, "failure")


def required_percentage(required, total):
    """Acceptance as a percentage of the stored trial count."""
    shown = describe_success(required, total)
    if shown is None:
        return None
    return f"{shown['face']} required"


def success_summary(passed, total, grade=None, required=None):
    """'12 successes, 60%; overall FAIL. 90% required.'

    The percentage words come from ``success_count`` and ``required_percentage``.
    A trial total of zero, or a count that is not a number, adds no percentage.
    """
    counted = success_count(passed, total)
    needed = required_percentage(required, total)
    if counted and grade:
        observed = f"{counted}; overall {grade}"
    elif counted:
        observed = counted
    elif grade:
        observed = f"overall {grade}"
    else:
        observed = None
    parts = [part for part in (observed, needed) if part]
    if not parts:
        return ""
    return ". ".join(parts) + "."
