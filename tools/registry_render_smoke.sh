#!/usr/bin/env bash
set -euo pipefail
# Registry re-render smoke (#261), shared by the pre-merge `registry-render-smoke` job
# and the post-release `verify-registry` job so both test exactly the same thing:
# install the candidate architecture-independent .deb on each named distribution and
# re-render capability-verifier v1.1.1's released report.json with it.
# Usage: tools/registry_render_smoke.sh <packages-directory> <image> [<image>...]
packages="$(cd "$1" && pwd)"
shift
test "$#" -gt 0 || { echo "usage: $0 <packages-directory> <image>..." >&2; exit 2; }
ls "$packages"/*_all.deb >/dev/null
curl -fsSL --retry 3 \
  https://github.com/Living-Proof-Labs/capability-verifier/releases/download/v1.1.1/report.json \
  -o "$packages/report.json"
for distro in "$@"; do
  echo "Registry render smoke on $distro"
  docker run --rm -v "$packages:/packages:ro" "$distro" sh -ec '
    apt-get update -qq
    apt-get install -y /packages/*_all.deb
    livingproof-capability-report --version
    livingproof-capability-report render /packages/report.json > /tmp/table.txt
    grep -q "Separate contexts" /tmp/table.txt
    livingproof-capability-report render /packages/report.json --format json -o /tmp/copy.json
    python3 -c "import json; assert len(json.load(open(\"/tmp/copy.json\"))[\"decisions\"]) == 8"
  '
done
