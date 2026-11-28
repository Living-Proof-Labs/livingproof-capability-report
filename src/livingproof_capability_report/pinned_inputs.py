# SPDX-License-Identifier: Apache-2.0
"""The "Pinned inputs" section of a run page.

The caller (the Verification Reports Action) supplies the resolved pin records. The
reporter draws the section, so the caller renders no HTML itself. Only ``name`` and
``status`` are read; the status word is the provenance enum.
"""

from __future__ import annotations

import html

STATUS_PHRASE = {
    "verified": "verified (attestation matched)",
    "not-published": "not-published (no attestation published; commit checked)",
    "resolved": "resolved (no published commit; tag peeled)",
    "fixture": "fixture (this repository's fixture; release not checked)",
}


def check(inputs):
    """The pin records as a list, or None when there are none. Refuses a malformed list."""
    if inputs is None:
        return None
    if not isinstance(inputs, list):
        raise ValueError("pinned inputs must be a list of records")
    for record in inputs:
        if not isinstance(record, dict):
            raise ValueError("each pinned input must be an object")
        for field in ("name", "status"):
            value = record.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"each pinned input needs a non-empty string {field}")
    return inputs or None


def line(record):
    """One glanceable line: the name, then the status phrase."""
    status = record["status"]
    return f"{record['name']}: {STATUS_PHRASE.get(status, status)}"


def section(inputs):
    """The section markup, or an empty string when there are no pins."""
    records = check(inputs)
    if not records:
        return ""
    lines = "\n".join(f"<p>{html.escape(line(record), quote=False)}</p>" for record in records)
    return f'<section id="pinned-inputs">\n<h2>Pinned inputs</h2>\n{lines}\n</section>\n'
