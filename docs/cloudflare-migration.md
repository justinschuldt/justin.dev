# Moving justin.dev from GitHub Pages to Cloudflare

Target: a Cloudflare **Worker with static assets** named `justin-dev`, built and deployed by **Workers Builds**.
Not Pages: Cloudflare directs new static sites to Workers, and there is no Worker code to maintain either way.

```
Gitea PR -> Gitea publish.yml -> push to GitHub main -> Workers Builds -> Worker justin-dev -> justin.dev
                    ^                    |
                    +--- waits for a GitHub Actions push run (must keep existing, see step 5)
```

## Constraint: `.gitea/` stays as it is

After pushing to GitHub, `.gitea/workflows/publish.yml` runs `blogci.py pages-wait`. It takes the first GitHub
Actions run with `event=push` for the published commit and needs it to succeed within 20 minutes.

- Deleting `deploy.yaml` without a replacement makes every Gitea publish fail.
- There must be exactly one push-triggered workflow on `main`, or it may wait for the wrong one.

So `deploy.yaml` is replaced by a small workflow that waits for the Cloudflare build. The Gitea messages will
still say "Pages".

## Steps

| # | Step | Who | State |
|---|---|---|---|
| 1 | Worker `justin-dev` (placeholder, no public address) and the `www` redirect rule (inactive while `www` is DNS-only) | Claude, connector | done |
| 2 | `wrangler.jsonc`, `scripts/cloudflare-build.sh` | Claude, this branch | done |
| 3 | Connect the repository to Workers Builds | owner, dashboard | done |
| 4 | Merge this branch, check the site on its `workers.dev` address, switch DNS | owner merges; Claude, connector | to do |
| 5 | Replace the GitHub workflows, turn off GitHub Pages | Claude by pull request; owner for the Pages setting | to do |

### 3. Connect the repository

1. GitHub: give the "Cloudflare Workers and Pages" app access to `justinschuldt/justin.dev`.
2. Cloudflare: Workers & Pages > `justin-dev` > Settings > Builds > Connect, with:

| Setting | Value |
|---|---|
| Production branch | `main` |
| Build command | `scripts/cloudflare-build.sh` |
| Deploy command | `npx wrangler@4.177.0 deploy` |
| Preview builds | on |
| Preview command | `npx wrangler@4.177.0 preview` |
| API token | let Cloudflare create one |

The build runs `scripts/check.sh`, so a site that fails the check is not deployed. Branches on GitHub get a
preview address; Gitea pull requests keep their own LAN preview. Branch previews are built with root-relative
links so they stay on the preview; `main` is built for justin.dev, so its `workers.dev` copy links there.

### 4. Merge and switch

Merge first. GitHub Pages keeps serving justin.dev and both hosts build from `main`. If the merge happens on
GitHub, pull GitHub `main` into Gitea `main` before the next post, or `publish.yml` refuses to push.

On the `workers.dev` address, check the pages, `/llms.txt`, a Markdown copy, the feed, and that a missing page
shows the site's own 404 page. Branch previews answer a bare "Not found" there, so this has to be checked on the
production build; do not switch DNS until it is right. Then:

1. Set the zone's Browser Cache TTL to "respect existing headers" (now 4 hours), so edits show up promptly.
2. Add the Worker route `justin.dev/*`. It has no effect while the records are DNS-only.
3. Turn on the proxy for the existing `justin.dev` records and for `www`. Traffic moves to the Worker.
4. Check https, http to https, `www` to apex, and the pages above on justin.dev.

**Rollback:** set the same records back to DNS-only. GitHub Pages still has the site and its custom domain.
Leave the TXT record alone (Google site verification).

### 5. Clean up, after about a week

Delete `deploy.yaml` and add this as `.github/workflows/cloudflare.yaml` in the same commit:

```yaml
name: Cloudflare deploy

# Succeeds when Workers Builds has deployed this commit. The Gitea publish job waits for this run, so keep it
# the only workflow that runs on push to main.
on:
  push:
    branches: [main]

permissions:
  checks: read

jobs:
  wait:
    runs-on: ubuntu-latest
    timeout-minutes: 18
    steps:
      - name: Wait for the Workers Builds check on this commit
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          while :; do
            state="$(gh api "repos/${GITHUB_REPOSITORY}/commits/${GITHUB_SHA}/check-runs?per_page=100" --jq \
              '[.check_runs[] | select(.app.slug == "cloudflare-workers-and-pages")][0] | "\(.status) \(.conclusion)"' || true)"
            echo "${state:-no answer}"
            case "$state" in
              "completed success") exit 0 ;;
              "completed "*) exit 1 ;;
            esac
            sleep 15
          done
```

The check's app name was confirmed on this branch's first build. Then:

- Delete `check.yaml` once preview builds have proved themselves; keep it to check pull requests from forks.
- Turn off GitHub Pages in the repository settings and remove `static/CNAME`.
- Replace the route and old records with a Workers custom domain for `justin.dev`; point `www` at a proxied
  placeholder record so the redirect keeps working.
- Update `README.md`, which still describes GitHub Pages.

## Differences visitors could notice

Compared locally (`wrangler dev`) with the live site on 16 paths: same status and content type, except

- `/about` redirects to `/about/` with 307 instead of 301.
- `/about/index.html` redirects to `/about/`; GitHub serves it directly.
- HTML has no `charset` in its content type; every page declares it in a `<meta>` tag. `cloudflare/_headers`
  adds it back for Markdown, text and JSON.
- `/CNAME` has no content type.
