#!/bin/sh
# Install apt packages without depending on one Ubuntu mirror (issue #187).
#
#   sh apt-install.sh [apt-get install options] PACKAGE_OR_DEB...
#   sh apt-install.sh --chromium
#
# Every attempt retries, times out and runs `apt-get update --error-on=any`, so
# a dead mirror fails the attempt instead of leaving apt with no package lists
# ("Unable to locate package python3").
#
# Ubuntu amd64 first uses the image's own sources (archive.ubuntu.com and
# security.ubuntu.com). If that fails it points every pocket at one fallback
# mirror at a time. Fallbacks are official Ubuntu mirrors serving the same
# signed indexes: apt still checks them against the image's
# ubuntu-archive-keyring, and no version pin changes. The image's sources file
# is restored afterwards. Ubuntu arm64 and Debian keep their own sources. A
# Noble arm64 Ports index mismatch gets one bounded, no-cache retry from the
# same source without changing APT's signature, freshness or hash checks.
#
# LPL_APT_SOURCES_DIR, LPL_OS_RELEASE and LPL_APT_ARCH exist for
# tests/test_apt_resilience.py. LPL_APT_UPDATE_TIMEOUT (seconds, default 120)
# bounds each update attempt.
set -eu

if [ "$#" -eq 0 ]; then
  echo "usage: apt-install.sh [apt-get install options] PACKAGE... | --chromium" >&2
  exit 2
fi

sources_dir=${LPL_APT_SOURCES_DIR:-/etc/apt/sources.list.d}
os_release=${LPL_OS_RELEASE:-/etc/os-release}
arch=${LPL_APT_ARCH:-$(dpkg --print-architecture)}
os_id=$(sed -n 's/^ID=//p' "$os_release" | tr -d '"')
codename=$(sed -n 's/^VERSION_CODENAME=//p' "$os_release" | tr -d '"')

is_noble_arm64() {
  [ "$os_id" = ubuntu ] && [ "$codename" = noble ] && [ "$arch" = arm64 ]
}

ports_index_mismatch() {
  # Match only the observed official Noble Security arm64 package-index error.
  LC_ALL=C grep -Eq \
    '^E: Failed to fetch https?://ports[.]ubuntu[.]com/ubuntu-ports/dists/noble-security/(main|universe)/binary-arm64/Packages[.](gz|xz)[[:space:]]+(File has unexpected size|Hash Sum mismatch)([[:space:](]|$)' "$1"
}

run_logged() {
  log=$1
  shift
  if LC_ALL=C "$@" >"$log" 2>&1; then
    cat "$log"
  else
    status=$?
    cat "$log" >&2
    return "$status"
  fi
}

retry_notice() {
  echo 'apt-install: retrying the Ubuntu Ports indexes once without cached responses' >&2
}

install_chromium() {
  if ! is_noble_arm64; then
    exec uv run --locked --no-sync playwright install --with-deps chromium
  fi

  work=$(mktemp -d) || exit 1
  apt_conf=
  cleanup() {
    cleanup_status=$?
    trap - EXIT
    if [ -n "$apt_conf" ]; then
      sudo -n rm -f -- "$apt_conf" || cleanup_status=1
    fi
    rm -rf -- "$work" || cleanup_status=1
    exit "$cleanup_status"
  }
  trap cleanup EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM

  if run_logged "$work/apt.log" uv run --locked --no-sync playwright install --with-deps chromium; then
    exit 0
  else
    first_status=$?
  fi
  ports_index_mismatch "$work/apt.log" || exit "$first_status"

  # Playwright starts apt through sudo; a caller's APT_CONFIG need not reach it.
  # This unique root-owned snippet is only present for the bounded retry.
  apt_conf=$(sudo -n mktemp /etc/apt/apt.conf.d/99-lpl-ports-retry-XXXXXX) || exit 1
  cat > "$work/apt.conf" <<'APT' || exit 1
Acquire::http::No-Cache "true";
Acquire::https::No-Cache "true";
APT::Update::Error-Mode "any";
APT
  sudo -n install -m 0644 -- "$work/apt.conf" "$apt_conf" || exit 1
  retry_notice
  LC_ALL=C timeout -k 10 180 uv run --locked --no-sync playwright install --with-deps chromium
}

if [ "$1" = --chromium ]; then
  if [ "$#" -ne 1 ]; then
    echo "usage: apt-install.sh --chromium" >&2
    exit 2
  fi
  install_chromium
  exit $?
fi

# Fallback mirrors for Ubuntu amd64, tried in order after the image's sources.
# azure.archive.ubuntu.com is the mirror GitHub-hosted runner images use.
fallbacks=""
if [ "$os_id" = ubuntu ] && [ "$arch" = amd64 ]; then
  fallbacks="http://azure.archive.ubuntu.com/ubuntu/ http://mirrors.edge.kernel.org/ubuntu/"
fi

apt_options="-o Acquire::Retries=3 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20"

# A mirror that silently drops connections can keep one `apt-get update` waiting
# for hours: apt's per-connection timeout applies to every address, retry and
# index file (issue #268; livingproof-common PR 63 run 46431292274). Bound each
# update attempt so a hung source fails the attempt and the fallback moves on;
# -k 10 sends SIGKILL if apt-get ignores the SIGTERM. Install stays unbounded:
# the job timeout-minutes covers it.
update() {
  # shellcheck disable=SC2086 # apt_options is deliberately split into words.
  timeout -k 10 "${LPL_APT_UPDATE_TIMEOUT:-120}" apt-get $apt_options "$@" update --error-on=any
}

ports_update() (
  log_file=$(mktemp) || exit 1
  trap 'rm -f -- "$log_file"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  if run_logged "$log_file" update; then
    exit 0
  else
    first_status=$?
  fi
  ports_index_mismatch "$log_file" || exit "$first_status"
  retry_notice
  LC_ALL=C update -o Acquire::http::No-Cache=true -o Acquire::https::No-Cache=true
)

attempt() {
  if is_noble_arm64; then
    ports_update || return $?
  else
    update || return $?
  fi
  # shellcheck disable=SC2086 # apt_options is deliberately split into words.
  DEBIAN_FRONTEND=noninteractive apt-get $apt_options install -y "$@"
}

if attempt "$@"; then
  echo "apt-install: using the image's own apt sources" >&2
  exit 0
fi

ubuntu_sources="$sources_dir/ubuntu.sources"
if [ -n "$fallbacks" ]; then
  saved=$(mktemp)
  cp "$ubuntu_sources" "$saved"
  trap 'cp "$saved" "$ubuntu_sources"; rm -f "$saved"' EXIT
  for mirror in $fallbacks; do
    echo "apt-install: the image's apt sources failed; trying mirror $mirror" >&2
    cat > "$ubuntu_sources" <<SOURCES
Types: deb
URIs: $mirror
Suites: $codename $codename-updates $codename-backports $codename-security
Components: main universe restricted multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
SOURCES
    if attempt "$@"; then
      echo "apt-install: using mirror $mirror" >&2
      exit 0
    fi
  done
fi

echo "apt-install: every apt source failed (the image's own${fallbacks:+, $fallbacks})" >&2
exit 100
