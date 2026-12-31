#!/usr/bin/env bash
# Build command for Cloudflare Workers Builds: theme, pinned Hugo, then the same check as every pull request.
# The checked output in public/ is what gets deployed (wrangler.jsonc).
set -euo pipefail
cd "$(dirname "$0")/.."

git submodule update --init --recursive
scripts/install-hugo.sh "${HOME}/.local/hugo"
export PATH="${HOME}/.local/hugo:${PATH}"
CI=1 scripts/check.sh public
cp cloudflare/_headers public/_headers
