# Reporter browser tooling mirror

This package is an unchanged copy of Microsoft's
[Playwright Python v1.56.0 Noble image](https://mcr.microsoft.com/en-us/artifact/mar/playwright/python/tag/v1.56.0-noble),
not a Living Proof runtime image. It adds no tools, packages, labels, or layers.
Reporter still installs the Playwright Python client from its project lockfile.
The container already has Chromium and its headless shell (revision 1194) in
`/ms-playwright`.

The [image lock](../tools/browser-tooling.json) records the version, browser
revision, image index, and native Linux AMD64 and ARM64 manifests. The producer
runs only after a protected `main` push that changes an input or the producer
workflow. It first launches both Chromium binaries on each native architecture
without network access. It then uses the repository job's temporary GitHub token
to copy the exact index and layers to
`ghcr.io/living-proof-labs/livingproof-capability-report/browser-tooling:v1.56.0-noble`.
It refuses another digest at that tag, an unknown registry response, and changed
index, platform, config, or layer descriptors. A repeat of the exact successful
copy checks the destination without republishing. Future mirror updates should
change the reviewed lock and use a new upstream version tag, never overwrite an
old tag or add `latest`.

## Provenance and notices

The upstream [Dockerfile](https://github.com/microsoft/playwright-python/blob/75ceca04b7f4b29c1c026130696568fca68c9e88/utils/docker/Dockerfile.noble)
and [Playwright copyright and Apache-2.0 license](https://github.com/microsoft/playwright-python/blob/75ceca04b7f4b29c1c026130696568fca68c9e88/LICENSE)
are pinned to the release source. The Microsoft image catalog labels the image
Apache-2.0; this does not replace the licenses of individual bundled components.
The exact copy preserves Ubuntu and browser notices and metadata already in the
image. See Microsoft's [container legal notice](https://github.com/microsoft/containerregistry/blob/eb98065e3b860d9cc87c6ab8613fc13662d07557/legal/Container-Images-Legal-Notice.md)
and [Linux metadata and corresponding source instructions](https://github.com/microsoft/containerregistry/blob/eb98065e3b860d9cc87c6ab8613fc13662d07557/legal/Linux-Legal-Metadata.md)
for Ubuntu package versions, copyright files, and source references. Before first
distribution, check the bundled browser and system-package notice/source
requirements for both architectures, not just the Playwright project license.

## Before changing a consumer

GitHub creates new container packages private by default. This workflow does
not change package access or visibility. Do not switch ordinary or fork pull
requests until the reviewed access route works. For an approved public package,
pull the locked GHCR digest without credentials on both native architectures and
run `bash tools/smoke_browser_tooling.sh <ghcr-image@digest> <arch> 1194` on each.
For a private package, audit the base repository token's linked package access,
then prove digest-pinned pull on ordinary and actual fork `pull_request` runs
with the repository's temporary `packages: read` token. Do not use
`pull_request_target`, a personal token, or a Microsoft fallback. Pin consumers
to the verified destination digest, not the mutable tag.
