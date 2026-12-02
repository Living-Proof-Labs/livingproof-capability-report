# Reporter PyPI publication preparation

This draft follows [Guidelines #27](https://github.com/Living-Proof-Labs/collaboration-guidelines/issues/27).
The caller is `.github/workflows/publish-pypi.yml`, registered for owner
`Living-Proof-Labs`, repository `livingproof-capability-report`, PyPI project
`livingproof-capability-report`, and environment `pypi`.

**Publication is disabled and unwired. Do not merge or dispatch yet.** The pinned
collaboration rules require released cross-repository dependencies. Guidelines
#186 candidate `02f9cffcd00f05018a1b08da7d9c9859aa3c342a` is the reviewed design,
not an executable dependency in this draft. After an immutable reviewed shared
release, replace the final failing placeholder with its pinned composite action,
passing only `needs.prepare.outputs.checksums`. Restore the protected-main and
successful-preparation condition on the publication job and update its gate test.
Do not remove the separate environment/OIDC boundary.

Reporter #279 must also integrate and produce an immutable GitHub release first.
Preparation parses PEP 508 build and runtime Common requirements with the
standard `packaging` library. Each must declare a compatible registry minimum
that excludes versions below, and includes, the Common version in the trusted
caller checkout's `uv.lock`. That lock is the supported-version source; the helper
does not copy a Common version constant. Direct URLs, normalized source
overrides, conditional/extra requirements and exact equality pins are refused. v4.0.20 is therefore not an eligible first PyPI upload. No existing
GitHub release is rebuilt or relabeled.

The manual operator supplies the exact release version and 40-character commit.
The read-only job resolves the authenticated GitHub tag, requires ancestry on main,
and reuses the existing stable immutable release, checksum manifest and clean
wheel provenance checks. It verifies the source archive's release digest and
manifest entry too, without extracting or executing it during verification.
Only the original wheel and sdist are copied into `pypi-dist/`; Common, Debian,
wheelhouses and report artifacts are not uploaded to PyPI.

Preparation runs Twine plus clean wheel and isolated sdist installs using public
Python dependencies, `pip check`, CLI help, version and plugin loading. These
installation checks may build a temporary wheel from the sdist, but publication
retains the original release files. Same-run artifact transfer carries those exact
bytes to the OIDC job; the shared component will verify the complete file set and
hashes immediately before upload. No checkout or package code runs in that job.

Owner confirmation of the pending publisher tuple and protected-main environment
policy, independent review, immutable dependency adoption and green hosted checks
remain required. This change configures no environments and publishes nothing.
After authorized publication, independently install from PyPI and compare wheel
and source hashes with the verified GitHub release. Renovate adoption/proof is a
separate consumer step after that public release exists.
