#!/usr/bin/env bash
# No browser or package installation. Launch both immutable upstream Chromium binaries.
set -euo pipefail

image="${1:?Pass the digest-pinned browser image}"
arch="${2:?Pass the native architecture}"
revision="${3:?Pass the Chromium revision}"
case "$(uname -m):$arch" in
  x86_64:amd64 | aarch64:arm64) ;;
  *) echo "Runner is not native $arch" >&2; exit 1 ;;
esac
[[ "$image" =~ @sha256:[a-f0-9]{64}$ && "$revision" =~ ^[0-9]+$ ]]
docker pull --platform "linux/$arch" "$image"
[[ "$(docker image inspect "$image" --format '{{.Os}}/{{.Architecture}}')" == "linux/$arch" ]]
docker run --rm -i --network none --platform "linux/$arch" --user pwuser \
  --entrypoint bash "$image" -se -- "$revision" <<'BROWSER'
set -euo pipefail
revision="$1"
# Playwright v1.56.0's registry specifies these Linux executable paths.
chromium="/ms-playwright/chromium-$revision/chrome-linux/chrome"
headless="/ms-playwright/chromium_headless_shell-$revision/chrome-linux/headless_shell"
[[ -x "$chromium" && -x "$headless" ]]
doc='data:text/html,<title>Browser%20tooling%20smoke</title><p>reporter-browser-tooling-ok</p>'
for browser in "$chromium" "$headless"; do
  "$browser" --version
  "$browser" --headless --no-sandbox --disable-dev-shm-usage --dump-dom "$doc" |
    grep -F '<p>reporter-browser-tooling-ok</p>'
done
BROWSER
