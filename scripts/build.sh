#!/usr/bin/env bash
# Builds the site the way the deploy does. scripts/check.sh runs this first; scripts/cloudflare-build.sh runs it
# as its own step.
#
#   scripts/build.sh OUT_DIR
#
# Fails when
#   - the Hugo on PATH is not the version pinned in .hugo-version (in CI; locally this is a notice)
#   - the build prints an error or a warning (templates warn about posts that break authoring.md)
set -euo pipefail
out="${1:?usage: build.sh OUT_DIR}"
cd "$(dirname "$0")/.."

pinned="$(tr -d '[:space:]' < .hugo-version)"
have="$(hugo version | sed -E 's/^hugo v([0-9.]+).*/\1/')"
if [ "$have" != "$pinned" ]; then
  echo "Hugo $have is installed, .hugo-version pins $pinned" >&2
  [ -z "${CI:-}" ] || exit 1
fi

log="$(mktemp)"
hugo --gc --minify --cleanDestinationDir --destination "$out" 2>&1 | tee "$log"
if grep -E '^(WARN|ERROR)' "$log" >/dev/null; then
  echo "build failed: it printed warnings or errors (above)" >&2
  exit 1
fi
