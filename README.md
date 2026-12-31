# justin.dev

Source of [justin.dev](https://justin.dev/), a static site built with [Hugo](https://gohugo.io/) and the
[PaperMod](https://github.com/adityatelange/hugo-PaperMod) theme, served by a Cloudflare Worker.

## Working on it

```sh
git clone --recurse-submodules git@github.com:justinschuldt/justin.dev.git
hugo server              # preview at http://localhost:1313/
hugo new content posts/my-post.md
scripts/check.sh         # the checks every pull request and deploy must pass
```

What a post should contain, and the front matter it can use, is in [authoring.md](authoring.md).

## Versions

| What | Pinned in | Now |
|---|---|---|
| Hugo (extended) | `.hugo-version` | see file |
| PaperMod | the `themes/PaperMod` submodule commit | see `git submodule status` |

The Cloudflare build installs exactly the Hugo version in `.hugo-version` and verifies its checksum. `scripts/check.sh`
notes when the local Hugo differs.

To update Hugo, change `.hugo-version` and run `scripts/check.sh` with that version installed.

To update the theme, move the submodule to the new commit, then re-sync the two files that are copies of
theme files with a small local change (each says what the change is in a comment at the point of change):

- `layouts/_default/single.html` from the theme's `layouts/single.html`
- `layouts/partials/footer.html` from the theme's `layouts/_partials/footer.html`

## Deploying

Cloudflare Workers Builds builds every push with `scripts/cloudflare-build.sh`, which runs `scripts/check.sh`:

- `main` is deployed to the `justin-dev` Worker, which serves justin.dev.
- Any other branch gets a preview, linked from its pull request. A failed check fails the build.

The build and deploy commands are set in the Cloudflare dashboard, under the Worker's build settings.

On GitHub, a commit gets three checks: `Build site` and `Check site` for those two steps, and
`Workers Builds: justin-dev` for the whole run including the deploy, which is the one `main` requires. The first two
are reported by `scripts/github-check.mjs` through a GitHub App; its header says which credentials it needs.

## Layout

| Path | What |
|---|---|
| `content/` | Posts and pages. |
| `archetypes/` | Templates for new content. |
| `layouts/` | Local templates: structured data, `uses` box, `photo` shortcode, `llms.txt`, Markdown copies, and the theme overrides above. |
| `assets/css/extended/` | Local styles, bundled by the theme. |
| `static/` | Files published as they are (favicons, images, `_headers` for Cloudflare). |
| `scripts/` | Site build and check, the pinned Hugo installer, the Cloudflare build command, and its GitHub check reporter. |
| `wrangler.jsonc` | The Cloudflare Worker that serves the site. |
| `.gitea/` | CI for a mirror of this repository. |
