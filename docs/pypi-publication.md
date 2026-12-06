# Reporter PyPI publication

This follows [Guidelines #27](https://github.com/Living-Proof-Labs/collaboration-guidelines/issues/27).
The Trusted Publisher remains the repository-local `publish-pypi.yml`:
owner `Living-Proof-Labs`, repository and project
`livingproof-capability-report`, environment `pypi` restricted to protected
`main`. The shared sender is pinned to immutable Guidelines v9.14.0,
resolved to `199cab38f274dcfba96252bf6eb0403a1bbcf052`. The standalone
`verify-pypi` byte guard is pinned to immutable Guidelines v9.14.1
(`03e25e8967c9c9ba482cc2742040348988081bca`). This change does not configure
environments or PyPI.

## Automatic handoff

No approval, runtime flag or manual dispatch is required for normal releases.
`queue-pypi.yml` runs separately after the same repository's protected-main
`verify.yml` push reaches terminal success. The read-only job confirms the
specific release publication and public-download check passed and identifies
the version from that run's native build and registry artifact **metadata**.
It does not download or execute source-run artifacts. A successful Verify run
that did not make a release queues nothing.

The isolated sender has no checkout or OIDC token. It uses only the
repository's short-lived token to queue its own `publish-pypi.yml` on main
for the fixed tag and SHA. It links the receiver run without waiting for it.
A handoff or PyPI failure cannot change GitHub publication, a required merge
check or another repository. The upload route accepts only the GitHub Actions
bot; the workflow dispatch event is the machine transport, not an operator
step.

The receiver independently authenticates the handoff run and its exact
successful Verify source run and attempt before downloading. The prepare job
checks out that exact source SHA (the tagged commit), never main, so checks
use the release tag's files. It requires the stable,
immutable release tag to resolve to that source SHA on main and the release
publication time to fall within that run's verified publish step. It checks the
original wheel's embedded provenance, and both distributions against GitHub
release asset digests and the release checksum manifest. Only the original
wheel and source archive move to `pypi-dist/`; Common, Debian, wheelhouses
and report artifacts are not uploaded to PyPI.

Preparation rejects releases before the Common registry migration in #279:
the sdist's build and runtime requirements and the wheel's runtime metadata
must declare a compatible registry minimum supported by that release tag's
`uv.lock`. Direct URLs, source overrides, conditional/extra
requirements and equality pins are refused. Ineligible releases such as
v4.0.20 are neither rebuilt nor relabeled. The #283 release-asset work stays
in the source workflow.

The read-only preparation runs Twine, clean public-index wheel and isolated
sdist installs, `pip check`, CLI help and installed plugin checks. These
checks may build a temporary wheel from the sdist; they do not change the
published files. The separate environment job uses the same run's prepared
artifact and checksums, with only `id-token: write`. It does not check out
or execute package code. The standalone guard verifies the hashes immediately
before the same repository job invokes the pinned official PyPA publish action
directly, not through a composite action. This keeps Docker action resolution
and the Trusted Publisher identity in the calling repository.

## Recover the original receiver run

Inspect the receiver URL from the handoff summary. Compare the exact expected
filenames and SHA-256 hashes with the PyPI version's JSON metadata. Don't
treat a transport or API error as an empty release.

- If PyPI has no files, fix the cause and select **Re-run all jobs** on the
  **original receiver run**. This rechecks the same source run attempt, tag and
  immutable GitHub files without rebuilding the release or dispatching again.
  A later Verify attempt cannot replace the original proof. Rerunning all
  receiver jobs also restores the test artifact if its 14-day retention
  has elapsed.
- If both files already match, verify the public installs and record success.
  Do not upload again.
- If only some files match, do not retry the ordinary full upload. Use a
  reviewed missing-files-only recovery that authenticates the originals and
  the files already on PyPI. Stop and investigate any unexpected filename
  or digest.

[GitHub permits reruns for 30 days](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs)
from the original receiver run. After that boundary, or if an original
receiver run was never created, use a separately reviewed recovery path;
do not make a manual dispatch into the bot-only uploader, rerun release
builds or retag an immutable release.

After the first authorized publication, independently download and
clean-install both PyPI files and compare their hashes with the verified
GitHub release. The public Renovate update and lock-file proof is a
separate consumer check.
