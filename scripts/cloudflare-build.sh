#!/usr/bin/env bash
# Build command for Cloudflare Workers Builds: theme, pinned Hugo, then the same check as every pull request.
# public/ is what gets deployed (wrangler.jsonc). On main it is exactly the checked output.
set -euo pipefail
cd "$(dirname "$0")/.."

git submodule update --init --recursive
scripts/install-hugo.sh "${HOME}/.local/hugo"
export PATH="${HOME}/.local/hugo:${PATH}"
CI=1 scripts/check.sh public

# Branch previews: rebuild with root-relative links, so they stay on the preview instead of going to justin.dev.
# The check above needs the real address. Workers Builds sets WORKERS_CI_BRANCH.
if [ "${WORKERS_CI_BRANCH:-main}" != main ]; then
  hugo --gc --minify --cleanDestinationDir --destination public --baseURL /
fi

cp cloudflare/_headers public/_headers
