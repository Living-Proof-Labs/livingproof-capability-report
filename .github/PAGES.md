# Reporter Pages operation

<a id="reporter-pages-activation-plan"></a>

Canonical URL: https://docs.livingprooflabs.com/livingproof-capability-report/.
No per-project custom domain or CNAME file is needed. Pages uses **GitHub Actions**
and the `github-pages` environment restricts deployment to `main`.
Live browser verification on 2026-10-27 of [the then-current source
revision](https://github.com/Living-Proof-Labs/livingproof-capability-report/tree/fa1a4e708f3d1330667967fe420adcdf18cbb8ef)
is recorded in the [verification guide](../docs/verification.md).

Keep these deployment boundaries when maintaining the manual:

1. Every push to main delivers the manual, including the demo reports.
   Almost every merge cuts a release: under the shared release rules every
   conventional commit type (`feat`, `fix`, `perf`, `docs`, `chore`, `build`,
   `ci`, `test`, `refactor`, `style`, `revert`) cuts at least a patch release.
   Such a push waits for the verified finalizer of that exact immutable release;
   the read-only manual build installs that released wheel, checks its published
   digest, runs `task docs:verify`'s installed scenario and manual checks, and
   seals only `artifacts/docs/html`. As a safety net, a push that cuts no release
   because no commit since the last tag carries a release type (commits marked
   `[skip release]`, or messages outside the conventional format) builds, checks
   and seals the exact planned main preview of that run instead, labelled
   `Docs: preview X.Y.Z-main.N.A`, so the live manual still follows main.
2. Only the separate deployment job is granted `pages: write` and `id-token: write`
   alongside `contents: read`; it uses pinned `actions/deploy-pages`, the `github-pages`
   environment and its returned page URL. Do not checkout or execute repository
   code in that privileged job. No organization-wide default-token change is needed.
3. Serialize deployments and check current main inside the deployment lock so an
   older build cannot replace a newer manual. Verify the sealed Pages archive
   by native artifact ID, name and digest. Never deploy pull request artifacts
   or use `pull_request_target`. The **Reporter documentation** retry takes an
   existing immutable stable tag at current main; it cannot publish a release.
4. Verify the actual URL, assets, navigation, deep links, search-result opening,
   mobile layout, system/light/dark themes and displayed revision. Record the
   source commit and run after each delivery.

The 14-day preview is review evidence, separate from the durable public manual.
This documentation path does not change package, registry or historical
release-recovery behavior.
