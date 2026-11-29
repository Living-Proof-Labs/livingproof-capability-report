"""Caller-authorized executable assets, kept separate from evaluator result data."""

from dataclasses import dataclass
import hashlib
from html import escape
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urlencode

__all__ = ["TrustedViewer", "expected_viewer_frames", "viewer_panels"]

# Legacy frame bytes remain immutable. New pages use the exact page-flow suffix below.
# The site command matches only these complete native forms, never arbitrary markup.
FRAME_START = (
    '<iframe title="Recorded replay" sandbox="allow-scripts allow-same-origin" loading="lazy" src="'
)
FRAME_END = (
    '" style="display:block;width:100%;height:660px;border:1px solid #bcc;max-width:100%">'
    "</iframe><noscript>Replay needs JavaScript; Recorded data remains available.</noscript>"
)


# Versioned exact host markup. Legacy published bytes remain valid, never rewritten.
# This script operates only on its immediately preceding, already-bound native frame.
PAGE_FLOW_SCRIPT = """<script>(function(){
const frame=document.currentScript.previousElementSibling;
let observer;
const connect=()=>{
  observer?.disconnect();
  try {
    if(frame.getAttribute('sandbox')!=='allow-scripts allow-same-origin')return;
    if(frame.contentWindow.location.origin!==location.origin)return;
    const body=frame.contentDocument.body;
    const resize=()=>{
      const height=Math.ceil(body.getBoundingClientRect().height);
      if(Number.isFinite(height)&&height>0&&height<100000)frame.style.height=(height+2)+'px';
    };
    observer=new ResizeObserver(resize);
    observer.observe(body);
    resize();
  } catch (_) { /* Keep Recorded data available for inaccessible content. */ }
};
frame.addEventListener('load',connect);
connect();
})();</script>"""
PAGE_FLOW_END = FRAME_END.replace("</iframe>", "</iframe>" + PAGE_FLOW_SCRIPT)
FRAME_ENDINGS = {"fixed-v1": FRAME_END, "page-flow-v1": PAGE_FLOW_END}


@dataclass(frozen=True)
class TrustedViewer:
    evaluator_id: str
    evaluator_version: str
    evaluator_publisher: str
    viewer_href: str
    viewer_sha256: str
    recording_format: str
    evaluator_kind: str = "advisory"

    def __post_init__(self):
        if self.evaluator_kind not in {"advisory", "scenario"}:
            raise ValueError("Unsupported approved evaluator kind")
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", self.evaluator_id):
            raise ValueError("Trusted viewer requires a stable evaluator id")
        for value in (self.evaluator_version, self.evaluator_publisher, self.recording_format):
            if not isinstance(value, str) or not value or len(value) > 128:
                raise ValueError("Trusted viewer identity and format must be bounded strings")
        if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\.html", self.viewer_href):
            raise ValueError("Trusted viewer href must be a local HTML asset path")
        if not re.fullmatch(r"[a-f0-9]{64}", self.viewer_sha256):
            raise ValueError("Trusted viewer requires exact asset SHA-256")


def _read(root, relative, limit):
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError("Trusted viewer inputs must be local paths")
    root = Path(root)
    current = root
    if root.is_symlink():
        raise ValueError("Asset root cannot be a symlink")
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Trusted viewer inputs cannot contain symlinks")
    if not current.is_file() or current.stat().st_size > limit:
        raise ValueError("Missing or oversized trusted viewer input")
    with current.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Trusted viewer input exceeds size limit")
    return raw


def _index(value):
    return type(value) is int and value > 0


def recording_documents(report):
    from .evaluators import advisory_documents

    docs = list(advisory_documents(report))
    for result in report["source_bundle"]["results"]:
        for document in result.get("evaluator_results", []):
            if document.get("evaluator", {}).get("kind") == "scenario" and any(
                i.get("role") == "recording" for i in document.get("inputs", [])
            ):
                docs.append(document)
    return docs


def _graded_binding(document, report):
    matches = [
        r for r in report["source_bundle"]["results"] if r["id"] == document["scenario"]["trial_id"]
    ]
    if len(matches) != 1:
        raise ValueError("Expected one native graded trial")
    result = matches[0]
    observations = [i for i in document["inputs"] if i["role"] == "observation"]
    recordings = [i for i in document["inputs"] if i["role"] == "recording"]
    if len(observations) != 1 or len(recordings) != 1:
        raise ValueError("Ambiguous graded recording citation")
    sha = observations[0]["sha256"]
    if sha not in {e["sha256"] for e in result.get("evidence", [])}:
        raise ValueError("Observation is not evidence for the selected trial")
    if (
        sum(
            sha in {e["sha256"] for e in r.get("evidence", [])}
            for r in report["source_bundle"]["results"]
        )
        != 1
    ):
        raise ValueError("Ambiguous observation-bound result")
    repeats = [t for t in result["provenance"]["repeat_records"] if t["sha256"] == sha]
    if len(repeats) != 1 or not _index(repeats[0]["index"]):
        raise ValueError("Ambiguous graded trial index")
    details = recordings[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.json", details["uri"]):
        raise ValueError("Recording must be a local JSON basename")
    return dict(
        run_id=result["provenance"]["run_id"],
        configuration=result["system"]["id"].rsplit("/", 1)[-1],
        index=repeats[0]["index"],
        observation_sha256=sha,
    ), details


def _bound_trial(document, report):
    """The one trial a document records, bound to its observation: `(selected, details)`."""
    if document.get("evaluator", {}).get("kind") == "scenario":
        return _graded_binding(document, report)
    advisory = document["advisory"]
    trials = advisory.get("trials", [])
    if len(trials) != 1 or not _index(trials[0].get("index")):
        raise ValueError("Trusted viewer requires one positive integer trial index")
    trial = trials[0]
    results = [
        r
        for r in report["source_bundle"]["results"]
        if trial["observation_sha256"] in {e["sha256"] for e in r.get("evidence", [])}
    ]
    if len(results) != 1:
        raise ValueError("Trusted viewer requires one observation-bound result")
    result = results[0]
    selected = dict(
        run_id=result["provenance"]["run_id"],
        configuration=result["system"]["id"].rsplit("/", 1)[-1],
        index=trial["index"],
        observation_sha256=trial["observation_sha256"],
    )
    details = advisory["details_file"]
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.json", details["uri"]):
        raise ValueError("Recording must be a local JSON basename")
    return selected, details


def _frame(viewer_href, details_sha256, selected, *, layout="page-flow-v1", recording_href=None):
    fragment = urlencode(
        dict(
            file="data/recording.json",
            sha256=details_sha256,
            run=selected["run_id"],
            configuration=selected["configuration"],
            trial=selected["index"],
        )
    )
    fallback = (
        '<p><a href="' + escape(recording_href, quote=True) + '">Recorded data</a></p>'
        if recording_href
        else ""
    )
    return (
        fallback
        + FRAME_START
        + escape(viewer_href + "#" + fragment, quote=True)
        + FRAME_ENDINGS[layout]
    )


# Where a published run keeps its viewer: the one filename `site` accepts a frame for.
PUBLISHED_VIEWER_HREF = "trusted-viewer/viewer.html"


def expected_viewer_frames(report, *, layout="page-flow-v1"):
    """The frame each advisory result of `report` would carry once published.

    Maps evaluator id to `(frame, details_file)`, derived from the report alone (the same
    values `viewer_panels` binds), for a viewer at `PUBLISHED_VIEWER_HREF`. A result that
    records no single bound trial and recording has no entry. Reads no file.
    """

    frames = {}
    for document in recording_documents(report):
        try:
            selected, details = _bound_trial(document, report)
            frames[document["evaluator"]["id"]] = (
                _frame(
                    PUBLISHED_VIEWER_HREF,
                    details["sha256"],
                    selected,
                    layout=layout,
                    recording_href=details["uri"]
                    if document["evaluator"]["kind"] == "scenario"
                    else None,
                ),
                details,
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return frames


def viewer_panels(items, report, asset_root, *, layout="page-flow-v1"):
    """Validate local bytes and report identity before producing any HTML."""

    if items is None:
        return {}
    if not isinstance(items, (list, tuple)) or len(items) > 16:
        raise ValueError("trusted_viewers must be a list or tuple of at most 16 typed inputs")
    if items and asset_root is None:
        raise ValueError("Trusted viewers require an explicit local asset_root")
    panels = {}
    seen = set()
    documents = recording_documents(report)
    for item in items:
        if not isinstance(item, TrustedViewer):
            raise ValueError("Use TrustedViewer for caller inputs, never evaluator HTML")
        item.__post_init__()
        if item.evaluator_id in seen:
            raise ValueError("Duplicate trusted viewer evaluator")
        seen.add(item.evaluator_id)
        matches = [d for d in documents if d["evaluator"]["id"] == item.evaluator_id]
        if not matches:
            continue
        if len(matches) != 1:
            raise ValueError("Trusted viewer requires one unambiguous advisory result")
        document = matches[0]
        identity = document["evaluator"]
        if (
            identity.get("version") != item.evaluator_version
            or identity.get("publisher") != item.evaluator_publisher
            or identity.get("kind") != item.evaluator_kind
        ):
            raise ValueError("Trusted viewer evaluator identity mismatch")
        selected, details = _bound_trial(document, report)

        raw = _read(asset_root, details["uri"], 16 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != details["sha256"]:
            raise ValueError("Recording digest differs from report")
        data = json.loads(raw)
        recorded = data.get("trials") if isinstance(data, dict) else None
        if (
            not isinstance(data, dict)
            or data.get("format") != item.recording_format
            or not isinstance(recorded, list)
            or len(recorded) != 1
            or not isinstance(recorded[0], dict)
            or recorded[0].get("format") != item.recording_format
            or not isinstance(recorded[0].get("trial"), dict)
            or not _index(recorded[0]["trial"].get("index"))
            or recorded[0]["trial"] != selected
        ):
            raise ValueError("Recording format or exact selected trial identity mismatch")
        viewer = _read(asset_root, item.viewer_href, 1024 * 1024)
        if hashlib.sha256(viewer).hexdigest() != item.viewer_sha256:
            raise ValueError("Trusted viewer asset digest mismatch")
        adjacent = str(PurePosixPath(item.viewer_href).parent / "data/recording.json")
        if _read(asset_root, adjacent, 16 * 1024 * 1024) != raw:
            raise ValueError("Viewer data copy differs from report recording")
        panels[item.evaluator_id] = _frame(
            item.viewer_href,
            details["sha256"],
            selected,
            layout=layout,
            recording_href=details["uri"] if identity["kind"] == "scenario" else None,
        )
    return panels
