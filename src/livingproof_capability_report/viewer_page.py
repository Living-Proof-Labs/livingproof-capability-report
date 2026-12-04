"""Compose exact Reporter panel fragments without taking ownership of a site's shell."""

from .core import render
from .evaluators import (
    _legacy_provenance_line,
    _loose_panel,
    _panel,
    _provenance_records,
    advisory_views,
)
from .trusted_viewer import FRAME_ENDINGS, viewer_panels

__all__ = [
    "compose_viewer_page",
    "shell_after_removing_viewer",
    "validate_viewer_page",
]


def _source_forms(view, report):
    """The current panel view, then the pre-#149 Source wording when provenance exists."""
    forms = [view]
    record = _provenance_records(report).get(view["identity"])
    if record is not None and view.get("source"):
        line = _legacy_provenance_line(record)
        if line != view.get("source"):
            forms.append(dict(view, source=line))
    return forms


def _panel_forms(view, report, frame):
    """``(original, decorated)`` pairs for every panel form a Reporter has published.

    The current panel (labelled details row, #162) comes first. A page rendered
    before #162 has the same panel with its facts as loose lines, so that layout
    is matched too. Each layout is tried with the current Source line and, when
    provenance exists, the pre-#149 one.
    """
    pairs = []
    forms = _source_forms(view, report)
    for render_panel in (_panel, _loose_panel):
        for form in forms:
            original = render_panel(form, show_time=False)
            decorated = render_panel(dict(form, trusted_viewer_html=frame), show_time=False)
            pairs.append((original, decorated))
    return pairs


def _fragments(report, trusted_viewers, asset_root, *, restoring=False):
    # Keep the ordinary report integrity/grade validation, including bundle digest.
    render(report, "json")
    layouts = FRAME_ENDINGS if restoring else ("page-flow-v1",)
    variants = [
        viewer_panels(trusted_viewers, report, asset_root, layout=layout) for layout in layouts
    ]
    result = []
    for view in advisory_views(report):
        forms = []
        for panels in variants:
            if view["identity"] in panels:
                forms.extend(_panel_forms(view, report, panels[view["identity"]]))
        if forms:
            result.append(forms)
    return result


def _checked_shell(page, validate_shell):
    if not isinstance(page, str) or not callable(validate_shell):
        raise ValueError("A page and the caller's existing shell validator are required")
    # Validators may sanitize other inputs; here any change is a refusal. The
    # caller must use its trusted publication policy, never an evaluator callback.
    if validate_shell(page) != page:
        raise ValueError("Page differs from the validated shell")


def _published_pair(page, forms, *, decorated, mismatch):
    """The one ``(original, decorated)`` pair that matches this published page.

    Returns None when no form is present. A duplicate, mixed, or already-composed
    match is a refusal with ``mismatch``.
    """
    chosen = None
    for original, composed in forms:
        # An already-composed panel in either Source form refuses a compose.
        if not decorated and composed in page:
            raise ValueError(mismatch)
        fragment = composed if decorated else original
        count = page.count(fragment)
        if count == 0:
            continue
        if count != 1 or chosen is not None:
            raise ValueError(mismatch)
        chosen = (original, composed)
    return chosen


def compose_viewer_page(page, report, *, trusted_viewers, asset_root, validate_shell):
    """Fill exact native advisory panels in a caller-validated existing page.

    No shell parsing, new navigation, file writes or execution. The caller supplies
    its existing trusted shell validator. Every byte outside the exact Reporter
    panel fragments is preserved. This is not an arbitrary-HTML sanitizer.

    A page whose native panel still has the pre-#149 Source line
    (``Source <repo>@<ref> (<commit[:12]>)``) is accepted; the composed page keeps
    that wording. New renders use the current Source line.
    """
    _checked_shell(page, validate_shell)
    if any(pin.evaluator_kind == "scenario" for pin in trusted_viewers):
        # Initial graded composition supports only the exact full native page.
        if page != render(report, "html"):
            raise ValueError("Graded composition requires exact native report shell")
        return render(report, "html", trusted_viewers=trusted_viewers, asset_root=asset_root)
    fragments = _fragments(report, trusted_viewers, asset_root)
    for forms in fragments:
        chosen = _published_pair(
            page, forms, decorated=False, mismatch="Expected one unchanged native evaluator panel"
        )
        if chosen is None:
            raise ValueError("Expected one unchanged native evaluator panel")
        original, decorated = chosen
        before, _, after = page.partition(original)
        page = before + decorated + after
    return page


def validate_viewer_page(page, report, *, trusted_viewers, asset_root, validate_shell):
    """Read-only restore check; returns None and never rewrites published bytes.

    Revalidate current caller pins, raw data and trial binding, then check the
    exact native generated panels. Validate the remaining shell under the caller's
    unchanged publication policy. An extra/altered iframe is never exempted.
    The caller must first verify the complete incoming file manifest, and pin the
    compatible Reporter release used for these immutable page fragments.

    A page published with the pre-#149 Source line is accepted and left unchanged.
    """
    if any(pin.evaluator_kind == "scenario" for pin in trusted_viewers):
        expected = render(report, "html", trusted_viewers=trusted_viewers, asset_root=asset_root)
        if page != expected:
            raise ValueError("Graded composition differs from exact native report")
        _checked_shell(render(report, "html"), validate_shell)
        return
    fragments = _fragments(report, trusted_viewers, asset_root, restoring=True)
    for forms in fragments:
        chosen = _published_pair(
            page,
            forms,
            decorated=True,
            mismatch="Published viewer differs from the native bound panel",
        )
        if chosen is None:
            raise ValueError("Published viewer differs from the native bound panel")
        original, decorated = chosen
        before, _, after = page.partition(decorated)
        page = before + original + after
    _checked_shell(page, validate_shell)


def shell_after_removing_viewer(page, report, frame, *, bound=None):
    """Return the page with the composed viewer panel replaced by the original panel.

    The frame has to be a whole element in the exact place `compose_viewer_page` puts it
    (inside the native advisory panel). The same bytes inside a start tag, an attribute
    value or a script do not form that panel and are refused. This does not read
    `trusted-viewer/`; the caller supplies the frame it already matched.

    `bound` maps an evaluator id to the one frame that evaluator's result may carry (see
    `trusted_viewer.expected_viewer_frames`). When it is given, the panel must be the one
    of an evaluator whose bound frame is exactly `frame`, so a frame whose digest, run,
    configuration or trial does not belong to that result is refused, as
    `validate_viewer_page` refuses it.

    A composed panel that still has the pre-#149 Source line is put back to that same
    wording, not to the current Source line.
    """
    if not isinstance(page, str) or not isinstance(frame, str) or not frame:
        raise ValueError("A page and the composed viewer frame are required")
    found = None
    for view in advisory_views(report):
        if bound is not None and bound.get(view["identity"]) != frame:
            continue
        chosen = _published_pair(
            page,
            _panel_forms(view, report, frame),
            decorated=True,
            mismatch="Expected one unchanged native evaluator panel",
        )
        if chosen is None:
            continue
        if found is not None:
            raise ValueError("Expected one unchanged native evaluator panel")
        found = chosen
    if found is None:
        raise ValueError("Published viewer differs from the native bound panel")
    original, decorated = found
    before, _, after = page.partition(decorated)
    return before + original + after
