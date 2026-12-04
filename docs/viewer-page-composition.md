# Narrow existing-page viewer composition (candidate)

This isolated follow-up is based on Reporter #139 at
191e18c2310574ce9728580d171d552741ab30b5; it does not amend that branch.
It does not move the site renderer, navigation or history command from Action #75.

`viewer_page.compose_viewer_page(page, report, trusted_viewers=..., asset_root=...,
validate_shell=...)` composes a player only into the exact advisory-panel fragment
produced by Reporter's existing `_panel` renderer. There is no HTML scraper,
arbitrary insertion selector, evaluator-supplied code or new wire schema. The
existing page must have exactly one unchanged native panel. All surrounding bytes,
including site navigation, anchors, Pinned inputs and provenance, are preserved.

`viewer_page.validate_viewer_page` is read-only and returns None. It revalidates
report integrity, caller pins, asset/data hashes and exact trial binding, verifies
the exact generated native panel, and passes an undecorated in-memory projection
to the caller's existing shell validator. It never writes that projection or
regenerates history. A missing or altered viewer, extra iframe or rejected shell
fails. The caller verifies the complete incoming file set and manifest BEFORE this
check and keeps all published bytes unchanged after success.

The mandatory `validate_shell` callback is trusted caller code, never evaluator
input. Its existing policy must reject executable content not previously approved
for that site. It must return the input unchanged; sanitization changes are a
refusal. This API does not certify arbitrary HTML as safe on its own. Action can
pass `lambda page: checked_report_html(page, location)` without adding HTML logic.

Consumer integration after independent review/release:
- Fresh run: ordinary site processing first, stage Health-owned immutable assets,
  call compose on the resulting page, write only its returned page and asset files.
- Restore: complete manifest validation; call validate on decorated pages before
  the normal recheck. The normal recheck uses Reporter's validated projection for
  its existing shell policy (within the callback); it must not separately reject
  the already-validated generated wrapper, nor skip other evidence checks.
- Never run fresh composition on old pages. Keep Reporter compatibility pinned for
  immutable fragments; unknown old renderer output fails rather than being rewritten.
  One compatibility exception: a page published before the #149 Source wording, whose
  native panel still reads ``Source <repo>@<ref> (<commit[:12]>)``, is accepted by
  `compose_viewer_page`, `validate_viewer_page` and `shell_after_removing_viewer`.
  The published wording is kept; it is not rewritten to the current Source line.
  New renders use the current wording (a release tag alone, or a neutral
  commit-only label). Other differences from an older renderer still fail.
- Existing ordinary page expiration rewrites remain a separate integration edge:
  do not strip the player or regenerate old pages implicitly. An independently
  reviewed retention policy is required before the consumer advertises that case.

Proof: 40 focused tests passed including #139 checks. Local genuine 574-sample G1
recording and the existing site-generated shell compose successfully and validate
twice without writes; the unchanged Action sanitizer rejects an extra iframe.
This uses the already prepared explicit valid local report fixture, not a claim
that a historical published report's stale digest has been repaired. No data or
executable viewer is committed here. No release, publish or Action push occurred.

## Public surface

`viewer_page` declares `compose_viewer_page`, `validate_viewer_page` and
`shell_after_removing_viewer` in `__all__`; `trusted_viewer` declares `TrustedViewer`,
`viewer_panels` and `expected_viewer_frames`. Those are the names a caller such as
verification-reports-action may import. Anything else in these modules is internal and
can change without notice. `tests/test_public_viewer_surface.py` pins the lists.

## Candidate: normal page scrolling

New composition uses the same trusted frame and binds the same recording, then
adds one exact Reporter-owned sizing script. It observes that frame's same-origin
body and sizes to its content, including later disclosure and width changes. It
never accepts a message, modifies child styles, or changes sandbox/CSP. Inaccessible
or out-of-bounds content leaves the existing Recorded data fallback available.

Restore accepts exactly two generated forms: the unchanged legacy fixed-height
frame, and the complete new frame plus exact sizing script. Both must match the
bound native evaluator panel. Moved, duplicated or edited scripts/frames fail;
other shell checks remain intact. No script is added to the generic HTML allowlist.
The caller still authenticates history and verifies every manifest and asset before
requesting this read-only validation. This change supplies no executable approval.

Local proof (not a publication): `tools/review/mixed_viewer_history.py SOURCE NEW_OUTPUT`
uses the exact manifest-bound public Action run 46230888758, keeps all its bytes,
and composes an alternate local page from the same report/approved player. Two
subsequent `site.build` calls preserve both histories byte-for-byte. Synthetic
publication identifiers distinguish local copies; no new trial is claimed. Raw
fixtures are not committed. The fixture's existing caller pin is supplied, not
independently authenticated by this experiment.

Serve the resulting reports directory on loopback and run
`node tools/review/viewer_page_browser.cjs URL` with Playwright/Chromium installed
(`VIEWPORT=390` or `1280`). No script injection is used: the composed Reporter page
must perform its own sizing. This checks touch scrub, keyboard stepping and outer
scroll with zero frame scroll. The approved old Health asset still has its own
420px diagnostic cap: Health #44 removes that separately. End-to-end page-only
scrolling with that new asset requires its independent approval and release; this
candidate does not authorize it, complete descriptor-only parity, or claim live UX.

## Explicit native graded pages

A caller may explicitly approve `TrustedViewer(evaluator_kind="scenario", ...)`
for a graded result carrying the existing recording and observation input
citations described in the API manual. Direct `render` attaches the verified
frame to that result's existing card; it adds no extra evaluator.

For this initial graded composition scope, `compose_viewer_page` accepts only the
exact full native `render(report, "html")` output. It refuses a custom site shell,
including extra navigation, instead of scraping or replacing arbitrary HTML.
Read-only `validate_viewer_page` likewise requires the exact decorated native
output and validates the plain native page through the caller callback. This
scope does not yet activate graded players through an existing Action site shell.
Advisory fragment composition and legacy restore forms remain unchanged.

No release, asset, evaluator or origin approval is bundled in Reporter. Consumers
must supply independently reviewed pins and verify complete restored manifests.
