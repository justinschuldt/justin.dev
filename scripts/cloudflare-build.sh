#!/usr/bin/env bash
# Build command for Cloudflare Workers Builds: theme, pinned Hugo, build, check. The build and the check each show
# as their own check on the commit in GitHub (scripts/github-check.mjs).
# public/ is what gets deployed (wrangler.jsonc). On main it is exactly the checked output.
set -euo pipefail
cd "$(dirname "$0")/.."

git submodule update --init --recursive
scripts/install-hugo.sh "${HOME}/.local/hugo"
export PATH="${HOME}/.local/hugo:${PATH}"

if ! CI=1 node scripts/github-check.mjs "Build site" scripts/build.sh public; then
  node scripts/github-check.mjs --skipped "Check site"
  exit 1
fi
node scripts/github-check.mjs "Check site" scripts/check.sh --built public

# Branch previews: rebuild with root-relative links, so they stay on the preview instead of going to justin.dev.
# The check above needs the real address. Workers Builds sets WORKERS_CI_BRANCH.
if [ "${WORKERS_CI_BRANCH:-main}" != main ]; then
  hugo --gc --minify --cleanDestinationDir --destination public --baseURL /
fi
