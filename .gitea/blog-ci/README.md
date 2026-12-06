# Blog CI (self-hosted Gitea runner)

Private review happens in a Gitea copy of this repository; merging there publishes here. These files run on
that Gitea instance's runner, never on GitHub. GitHub Pages is still built by `.github/workflows/deploy.yaml`.

| file | role |
|---|---|
| `../workflows/preview.yml` | per pull request: gate, sandboxed Hugo build with drafts, upload to a LAN-only preview site, PR comment; `merge-check` job enforces one commit with the public identity; deletes the preview when the PR closes |
| `../workflows/publish.yml` | on merge to `main`: gate (commits, tree, built site), production build, fast-forward-only push of `main` to GitHub, wait for Pages, check the changed URLs, report on the PR. Disabled (dry run) unless the repo variable `BLOG_PUBLISH_ENABLED` is `true` |
| `leak_gate.py` | the leak gate: hashed private values, secret patterns, identifier lint (+ allowlist in `../leak-allow/`), photo metadata; also checks file and directory names, and fails any file that is neither UTF-8 text nor an accepted kind (images, video, binary STL, icons) |
| `tests/test_leak_gate.py` | gate tests with synthetic values: `python3 -m unittest discover -s .gitea/blog-ci/tests` |
| `blogci.py` | theme pin, Hugo sandbox build, S3 sync, PR comments, publish checks |
| `github_known_hosts` | pinned github.com SSH host keys (checked against `api.github.com/meta`) |

Rules that keep this safe in public:
- The workflow, the gate and `hugo.yaml` always come from `main` (`pull_request_target`); a PR cannot change what
  checks it. Changes to pipeline files are listed in the PR comment and take effect only after merge.
- Hugo runs with exec, remote HTTP and `getenv` disabled, no secrets in its environment, and the base config only.
  Symlinks and extra submodules are rejected before the build.
- No private host name, address or identifier pattern is in this repository. They come from repository variables
  and from files on the runner.
- Merge style is fast-forward only: the commit reviewed in the PR is the commit published, with the public author.
