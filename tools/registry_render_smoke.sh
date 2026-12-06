#!/usr/bin/env bash
set -euo pipefail
# Render capability-verifier v1.1.1's released report.json with the exact candidate (#261).
# Required Python smoke: tools/registry_render_smoke.sh --wheel <packages-directory>
# Optional Debian smoke: tools/registry_render_smoke.sh <packages-directory> <image> [<image>...]
tools="$(cd "$(dirname "$0")" && pwd)"
release_report=https://github.com/Living-Proof-Labs/capability-verifier/releases/download/v1.1.1/report.json

# The report fetch is the only remaining network call. Authenticate when a
# token is present, retry, and bound the wait so an anonymous docker.io pull
# can never be the failure mode again (#336).
fetch_release_report() {
  dest=$1
  auth=()
  token="${GITHUB_TOKEN:-${GH_TOKEN:-}}"
  if [ -n "$token" ]; then
    auth=(-H "Authorization: Bearer $token")
  fi
  curl -fsSL --retry 3 --retry-all-errors --connect-timeout 20 --max-time 60 \
    "${auth[@]}" "$release_report" -o "$dest"
}

render_assertions() {
  report=$1
  livingproof-capability-report --version
  livingproof-capability-report render "$report" > "$work/table.txt"
  grep -q "Separate contexts" "$work/table.txt"
  livingproof-capability-report render "$report" --format json -o "$work/copy.json"
  python3 -c "import json; assert len(json.load(open(\"$work/copy.json\"))[\"decisions\"]) == 8"
}

if [ "${1:-}" = --wheel ]; then
  test "$#" -eq 2 || { echo "usage: $0 --wheel <packages-directory>" >&2; exit 2; }
  packages="$(cd "$2" && pwd)"
  case "$(uname -m)" in
    x86_64) architecture=amd64 ;;
    aarch64|arm64) architecture=arm64 ;;
    *) echo "Unsupported native wheel architecture" >&2; exit 2 ;;
  esac
  work="$(mktemp -d)"
  trap 'rm -rf -- "$work"' EXIT
  wheel="$(python3 "$tools/release_assets.py" --prepare-render-wheelhouse "$packages" "$work/wheels" "$architecture")"
  fetch_release_report "$work/report.json"
  # No apt, package index, or registry pull: install the exact top-level
  # candidate from its SHA256-verified internal wheelhouse into a clean venv
  # on the job's own Python (#336).
  python3 -m venv "$work/report"
  unset PYTHONPATH
  PATH="$work/report/bin:$PATH"
  export PATH
  python -m pip install --no-index --find-links="$work/wheels" "$work/wheels/$wheel"
  python -m pip check
  render_assertions "$work/report.json"
  exit
fi

test "$#" -ge 2 || { echo "usage: $0 <packages-directory> <image> [<image>...]" >&2; exit 2; }
packages="$(cd "$1" && pwd)"
shift
ls "$packages"/*_all.deb >/dev/null
fetch_release_report "$packages/report.json"
for distro in "$@"; do
  echo "Registry render smoke on $distro"
  # Install through tools/apt-install.sh, like tools/smoke.py, so an Ubuntu archive
  # outage (issue #187) falls back to another official mirror instead of failing.
  docker run --rm -v "$packages:/packages:ro" -v "$tools/apt-install.sh:/apt-install.sh:ro" "$distro" sh -ec '
    sh /apt-install.sh /packages/*_all.deb
    livingproof-capability-report --version
    livingproof-capability-report render /packages/report.json > /tmp/table.txt
    grep -q "Separate contexts" /tmp/table.txt
    livingproof-capability-report render /packages/report.json --format json -o /tmp/copy.json
    python3 -c "import json; assert len(json.load(open(\"/tmp/copy.json\"))[\"decisions\"]) == 8"
  '
done
