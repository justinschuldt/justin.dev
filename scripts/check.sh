#!/usr/bin/env bash
# Builds the site the way the deploy does and checks the result. Runs on every pull request and before each
# deploy; also runnable locally.
#
#   scripts/check.sh [OUT_DIR]      OUT_DIR defaults to a temporary directory
#
# Fails when
#   - the Hugo on PATH is not the version pinned in .hugo-version (in CI; locally this is a notice)
#   - the build prints an error or a warning (templates warn about posts that break authoring.md)
#   - scripts/check_site.py finds invalid structured data, a broken internal link, an image without
#     alt text, or a sitemap that does not match the indexable pages
set -euo pipefail
cd "$(dirname "$0")/.."

pinned="$(tr -d '[:space:]' < .hugo-version)"
have="$(hugo version | sed -E 's/^hugo v([0-9.]+).*/\1/')"
if [ "$have" != "$pinned" ]; then
  echo "Hugo $have is installed, .hugo-version pins $pinned" >&2
  [ -z "${CI:-}" ] || exit 1
fi

out="${1:-$(mktemp -d)}"
base="$(sed -nE 's/^baseURL: *"?([^"]+)"?.*/\1/p' hugo.yaml)"
log="$(mktemp)"

hugo --gc --minify --cleanDestinationDir --destination "$out" 2>&1 | tee "$log"
if grep -E '^(WARN|ERROR)' "$log" >/dev/null; then
  echo "check failed: the build printed warnings or errors (above)" >&2
  exit 1
fi

python3 scripts/check_site.py "$out" "$base"
echo "check passed"
