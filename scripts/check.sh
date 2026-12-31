#!/usr/bin/env bash
# Builds the site the way the deploy does and checks the result. Runs on every push and before each deploy
# (scripts/cloudflare-build.sh); also runnable locally.
#
#   scripts/check.sh [OUT_DIR]          OUT_DIR defaults to a temporary directory
#   scripts/check.sh --built OUT_DIR    checks a site that scripts/build.sh already built
#
# Fails when
#   - scripts/build.sh fails
#   - scripts/check_site.py finds invalid structured data, a broken internal link, an image without
#     alt text, or a sitemap that does not match the indexable pages
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${1:-}" = --built ]; then
  out="${2:?usage: check.sh --built OUT_DIR}"
else
  out="${1:-$(mktemp -d)}"
  scripts/build.sh "$out"
fi
base="$(sed -nE 's/^baseURL: *"?([^"]+)"?.*/\1/p' hugo.yaml)"

python3 scripts/check_site.py "$out" "$base"
echo "check passed"
