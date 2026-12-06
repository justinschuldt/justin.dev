# Leak-gate allowlist

Everything merged to `main` is public. The leak gate (`.gitea/blog-ci/leak_gate.py`) blocks private values,
secrets, identifiers and photo metadata. Some identifier findings are legitimate in a post (an example address
the post explains, a part's serial number on purpose). Those exceptions live here, one file per post, and every
change to this directory is listed in the PR comment for review.

File `<post-slug>.txt`:

```
# why this exception is fine
scope content/posts/<post-slug>/**
scope content/posts/<post-slug>.md
<rule> <exact text>
```

- `scope` lines are glob patterns on repository paths. Entries apply to source files matching a scope. On the
  built site they apply everywhere (list pages, RSS and search index repeat the text).
- `<rule>` is the rule name the gate printed, e.g. `email`, `private-ip`, `mac-address`, `coordinates`, `serial`,
  `internal-domain`, `hostname`, `room-name`, `name`. Matching is case-insensitive on the exact text; `-`, `_`
  and a space count as the same character. A finding in a file or directory name shows as `<rule> (path)`; the
  entry uses the plain rule name.
- Only identifier rules (layer 3) can be allowlisted. Never: private values (layer 1), keys/tokens/passwords
  (layer 2), photo GPS/device/location metadata (layer 4), the public address (`public-ip`), anything near the
  home location, commit messages, or `unreadable-file` (convert the file to text or an accepted kind instead).
- Prefer a placeholder in the post over an exception (`192.0.2.10`, `example.com`, `Node A`).
