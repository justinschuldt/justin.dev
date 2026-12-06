#!/usr/bin/env python3
"""CI helper for this blog on the self-hosted Gitea runner (preview per PR + publish to GitHub). Stdlib only.

Always runs from the BASE branch checkout. Nothing site-specific is hard-coded: hosts and buckets come from the
environment (Gitea repo variables / secrets), so this public file names no private host.

  blogci.py theme   --repo DIR --cache DIR --out DIR      theme pinned by DIR's gitlink + .gitmodules (github.com only)
  blogci.py build   --src DIR --config FILE --themes DIR --out DIR --base-url URL [--drafts]
                    Hugo in a scrubbed environment: no secrets, exec/http/getenv allowlists forced to none,
                    config from --config only (a PR cannot change mounts, theme or security settings)
  blogci.py list    --src DIR --config FILE --themes DIR  > pages.csv      (hugo list published, same sandbox)
  blogci.py s3-sync --dir DIR --prefix pr-N/              upload (assets first, index.html last), delete stale keys
  blogci.py s3-delete --prefix pr-N/                       delete every key under the prefix (index.html first)
  blogci.py pipeline-files --repo DIR --base SHA --head SHA   changed files that steer the pipeline (JSON)
  blogci.py comment --pr N --kind preview|publish --status ok|fail [--url U] [--reports F...] [--pipeline F] [--note T]
                    create or update this bot's one marked comment on the PR (env GITEA_API_TOKEN)
  blogci.py pr-for-commit --sha SHA                        number of the PR merged as SHA (prints "" if none)
  blogci.py changed-urls --repo DIR --old SHA --new SHA --pages pages.csv --site URL
  blogci.py pages-wait --github-repo OWNER/REPO --sha SHA [--timeout 1200]   anonymous GitHub API, ETag polling
  blogci.py check-urls --file urls.txt --tag SHORT        GET each URL (cache-busted), expect 200, with retries
S3 env: S3_ENDPOINT, S3_REGION, S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY (path-style SigV4, Garage).
Gitea env: GITEA_SERVER (e.g. the gitea.server_url), GITEA_REPO (owner/name), GITEA_API_TOKEN.
"""
import argparse, csv, datetime, hashlib, hmac, json, mimetypes, os, re, shutil, subprocess, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

PREFIX_RX = re.compile(r"^pr-[1-9][0-9]{0,5}/$")
MARK = "<!-- blog-ci:{kind}:v1 -->"
PIPELINE = [r"^\.gitea/", r"^\.github/", r"^hugo\.(ya?ml|toml|json)$", r"^config/", r"^\.gitmodules$", r"^themes/",
            r"^go\.(mod|sum|work)$", r"^package(-lock)?\.json$", r"^(postcss|tailwind)\.config\."]
ALLOWLIST_RX = r"^\.gitea/leak-allow/"


def log(*a):
    print("blogci:", *a, flush=True)


def die(msg, code=1):
    print(f"blogci: FAILED: {msg}", flush=True)
    sys.exit(code)


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if p.returncode:
        sys.stderr.write((p.stdout or "")[-3000:] + (p.stderr or "")[-3000:])
        die(f"{' '.join(cmd[:3])} ... exit {p.returncode}")
    return p.stdout


# ---------------------------------------------------------------- theme + hugo
def cmd_theme(a):
    gitmodules = os.path.join(a.repo, ".gitmodules")
    cfg = run(["git", "config", "-f", gitmodules, "--get-regexp", r"^submodule\..*\.(path|url)$"])
    mods = {}
    for line in cfg.splitlines():
        k, v = line.split(" ", 1)
        name, field = k[len("submodule."):].rsplit(".", 1)
        mods.setdefault(name, {})[field] = v
    if len(mods) != 1:
        die(f"expected exactly one submodule (the theme), found {len(mods)}")
    m = next(iter(mods.values()))
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(\.git)?", m.get("url", "")):
        die("theme submodule URL must be a https://github.com/ repository")
    ls = run(["git", "-C", a.repo, "ls-tree", "HEAD", m["path"]]).split()
    if len(ls) < 3 or ls[0] != "160000":
        die(f"{m['path']} is not a gitlink in HEAD")
    sha, name = ls[2], os.path.basename(m["path"])
    cdir = os.path.join(a.cache, sha)
    if not os.path.isfile(os.path.join(cdir, ".blogci-ok")):
        # The temp dir must be on the cache's filesystem: os.rename below cannot cross devices.
        os.makedirs(a.cache, exist_ok=True)
        tmp = tempfile.mkdtemp(prefix="theme-", dir=a.cache)
        run(["git", "init", "-q", tmp])
        run(["git", "-C", tmp, "fetch", "-q", "--depth", "1", m["url"], sha])
        run(["git", "-C", tmp, "checkout", "-q", "FETCH_HEAD"])
        if run(["git", "-C", tmp, "rev-parse", "HEAD"]).strip() != sha:
            die("theme checkout does not match the pinned commit")
        shutil.rmtree(os.path.join(tmp, ".git"))
        open(os.path.join(tmp, ".blogci-ok"), "w").write(sha + "\n")
        if os.path.exists(cdir):
            shutil.rmtree(cdir)
        os.rename(tmp, cdir)
        log(f"theme {name} {sha[:10]} fetched into cache")
    out = os.path.join(a.out, name)
    if os.path.exists(out):
        shutil.rmtree(out)
    shutil.copytree(cdir, out, symlinks=False)
    log(f"theme {name} {sha[:10]} ready in {a.out}")


def hugo_env(work):
    home = os.path.join(work, "hugo-home")
    os.makedirs(home, exist_ok=True)
    return {"PATH": "/usr/local/bin:/usr/bin:/bin:" + os.path.expanduser("~/.local/bin"), "HOME": home,
            "TMPDIR": home, "LANG": "C.UTF-8",
            "HUGO_SECURITY_EXEC_ALLOW": "none", "HUGO_SECURITY_HTTP_URLS": "none",
            "HUGO_SECURITY_FUNCS_GETENV": "none", "HUGO_SECURITY_ENABLEINLINESHORTCODES": "false",
            "HUGO_MODULE_WORKSPACE": "off", "HUGO_ENABLEGITINFO": "false", "HUGO_CACHEDIR": os.path.join(home, "cache")}


def hugo_args(a, work):
    empty = os.path.join(work, "empty-configdir")
    os.makedirs(empty, exist_ok=True)
    return ["hugo", "--source", os.path.abspath(a.src), "--config", os.path.abspath(a.config), "--configDir", empty,
            "--themesDir", os.path.abspath(a.themes), "--noBuildLock"]


def cmd_build(a):
    work = tempfile.mkdtemp(prefix="hugo-")
    try:
        out = os.path.abspath(a.out)
        if os.path.exists(out):
            shutil.rmtree(out)
        args = hugo_args(a, work) + ["--destination", out, "--baseURL", a.base_url, "--gc", "--minify", "--cleanDestinationDir"]
        if a.drafts:
            args += ["--buildDrafts", "--buildFuture"]
        p = subprocess.run(args, env=hugo_env(work), capture_output=True, text=True)
        print((p.stdout or "")[-4000:])
        if p.returncode:
            print((p.stderr or "")[-4000:])
            die(f"hugo exit {p.returncode}")
        if not os.path.isfile(os.path.join(out, "index.html")):
            die("hugo produced no index.html")
        n = sum(len(f) for _, _, f in os.walk(out))
        log(f"built {n} files into {a.out} (baseURL {a.base_url}{', drafts+future' if a.drafts else ''})")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_list(a):
    work = tempfile.mkdtemp(prefix="hugo-")
    try:
        p = subprocess.run(hugo_args(a, work)[:1] + ["list", "published"] + hugo_args(a, work)[1:], env=hugo_env(work),
                           capture_output=True, text=True)
        if p.returncode:
            print((p.stderr or "")[-2000:])
            die(f"hugo list exit {p.returncode}")
        sys.stdout.write(p.stdout)
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- S3 (SigV4, path-style; same code as the wiki publish)
def s3cfg():
    keys = ("S3_ENDPOINT", "S3_REGION", "S3_BUCKET", "S3_ACCESS_KEY", "S3_SECRET_KEY")
    missing = [k for k in keys if not os.environ.get(k)]
    if missing:
        die("missing S3 settings: " + ", ".join(missing))
    return {k: os.environ[k] for k in keys}


def _sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def s3(c, method, key="", query=None, body=b"", headers=None):
    ep = c["S3_ENDPOINT"].rstrip("/")
    u = urllib.parse.urlparse(ep)
    path = "/" + c["S3_BUCKET"] + ("/" + urllib.parse.quote(key, safe="/-_.~") if key else "")
    cq = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(str(v), safe='-_.~')}"
                  for k, v in sorted((query or {}).items()))
    phash = hashlib.sha256(body).hexdigest()
    now = datetime.datetime.now(datetime.timezone.utc)
    amzdate, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    hdrs = {"host": u.netloc, "x-amz-content-sha256": phash, "x-amz-date": amzdate}
    hdrs.update({k.lower(): v for k, v in (headers or {}).items()})
    signed = ";".join(sorted(hdrs))
    creq = "\n".join([method, path, cq, "".join(f"{k}:{hdrs[k]}\n" for k in sorted(hdrs)), signed, phash])
    scope = f"{day}/{c['S3_REGION']}/s3/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope, hashlib.sha256(creq.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(("AWS4" + c["S3_SECRET_KEY"]).encode(), day), c["S3_REGION"]), "s3"), "aws4_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    hdrs["Authorization"] = f"AWS4-HMAC-SHA256 Credential={c['S3_ACCESS_KEY']}/{scope}, SignedHeaders={signed}, Signature={sig}"
    hdrs.pop("host")
    req = urllib.request.Request(ep + path + ("?" + cq if cq else ""), data=body if method == "PUT" else None,
                                 method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def s3_list(c, prefix):
    out, tok = {}, None
    while True:
        q = {"list-type": "2", "prefix": prefix}
        if tok:
            q["continuation-token"] = tok
        st, b = s3(c, "GET", query=q)
        if st != 200:
            die(f"list HTTP {st} {b[:200]!r}")
        root = ET.fromstring(b)
        ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
        for x in root.findall(f"{ns}Contents"):
            out[x.find(f"{ns}Key").text] = (x.find(f"{ns}ETag").text or "").strip('"')
        if root.findtext(f"{ns}IsTruncated") != "true":
            return out
        tok = root.findtext(f"{ns}NextContinuationToken")


def check_prefix(p):
    if not PREFIX_RX.match(p or ""):
        die(f"refusing prefix {p!r} (must be pr-<1-6 digits>/)")


def cmd_s3_sync(a):
    check_prefix(a.prefix)
    c = s3cfg()
    remote = s3_list(c, a.prefix)
    local = {}
    for dp, _, fs in os.walk(a.dir):
        for f in fs:
            p = os.path.join(dp, f)
            if os.path.islink(p):
                die(f"symlink in upload tree: {p}")
            local[a.prefix + os.path.relpath(p, a.dir).replace(os.sep, "/")] = p
    idx = a.prefix + "index.html"
    order = sorted(local, key=lambda k: (k == idx, k.endswith(".html"), k))   # assets, pages, root index last
    put = 0
    for key in order:
        body = open(local[key], "rb").read()
        if remote.get(key) == hashlib.md5(body).hexdigest():
            continue
        ctype = mimetypes.guess_type(key)[0] or "application/octet-stream"
        st, b = s3(c, "PUT", key, body=body, headers={"content-type": ctype})
        if st != 200:
            die(f"PUT {key} HTTP {st} {b[:200]!r}")
        put += 1
    dele = 0
    for key in sorted(set(remote) - set(local)):
        st, b = s3(c, "DELETE", key)
        if st not in (200, 204):
            die(f"DELETE {key} HTTP {st} {b[:200]!r}")
        dele += 1
    log(f"synced {len(local)} files to {c['S3_BUCKET']}/{a.prefix}: {put} uploaded, {dele} deleted")


def cmd_s3_delete(a):
    check_prefix(a.prefix)
    c = s3cfg()
    keys = s3_list(c, a.prefix)
    idx = a.prefix + "index.html"
    for key in sorted(keys, key=lambda k: (k != idx, k)):   # index first: the site stops serving immediately
        st, b = s3(c, "DELETE", key)
        if st not in (200, 204):
            die(f"DELETE {key} HTTP {st} {b[:200]!r}")
    left = s3_list(c, a.prefix)
    if left:
        die(f"{len(left)} keys still under {a.prefix}")
    log(f"deleted {len(keys)} keys under {c['S3_BUCKET']}/{a.prefix}")


# ---------------------------------------------------------------- git / Gitea
def cmd_pipeline_files(a):
    names = run(["git", "-C", a.repo, "diff", "--name-only", "--no-renames", f"{a.base}...{a.head}"]).split("\n")
    names = [n for n in names if n]
    out = {"pipeline": [n for n in names if any(re.search(r, n) for r in PIPELINE)],
           "allowlist": [n for n in names if re.search(ALLOWLIST_RX, n)], "changed": len(names)}
    json.dump(out, sys.stdout)
    print()


def gitea(method, path, body=None, token=None):
    srv, tk = os.environ.get("GITEA_SERVER", "").rstrip("/"), token or os.environ.get("GITEA_API_TOKEN", "")
    if not srv:
        die("GITEA_SERVER not set")
    hdr = {"Accept": "application/json"}
    if tk:
        hdr["Authorization"] = "token " + tk
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        hdr["Content-Type"] = "application/json"
    req = urllib.request.Request(srv + "/api/v1" + path, data=data, method=method, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, None


def gate_lines(path):
    try:
        d = json.load(open(path))
    except Exception:
        return [f"- `{os.path.basename(path)}`: not produced (an earlier step failed)"], None
    head = f"- {d['mode']}: **{d['result']}**, {len(d['findings'])} finding(s), {d.get('allowed', 0)} allowlisted"
    lines = [head]
    for f in d["findings"][:15]:
        loc = f"{f['file']}:{f['line']}" if f.get("line") else f["file"]
        lines.append(f"  - L{f['layer']} `{f['rule']}` {loc}: `{f['excerpt'][:120]}`")
    if len(d["findings"]) > 15:
        lines.append(f"  - ... {len(d['findings']) - 15} more in the job log")
    for w in d.get("warnings", [])[:5]:
        lines.append(f"  - warning: {w}")
    return lines, d["result"]


def cmd_comment(a):
    repo = os.environ.get("GITEA_REPO", "")
    if not os.environ.get("GITEA_API_TOKEN"):
        log("GITEA_API_TOKEN not set: PR comment skipped (preview itself is unaffected)")
        return
    mark = MARK.format(kind=a.kind)
    body = [mark, f"### {'Preview' if a.kind == 'preview' else 'Publish'}: {'OK' if a.status == 'ok' else 'FAILED'}"]
    if a.url:
        body.append(f"{'Preview' if a.kind == 'preview' else 'Site'}: {a.url}")
    if a.run_url:
        body.append(f"Run: {a.run_url}")
    if a.commit:
        body.append(f"Commit: `{a.commit[:10]}`")
    if a.note:
        body.append("")
        body.append(a.note)
    if a.reports:
        body += ["", "**Leak gate**"]
        for r in a.reports:
            body += gate_lines(r)[0]
    if a.pipeline and os.path.isfile(a.pipeline):
        pf = json.load(open(a.pipeline))
        body += ["", "**Pipeline files changed in this PR** (workflows, gate, build config: review these first)"]
        body += [f"- `{n}`" for n in pf.get("pipeline", [])] or ["- none"]
        body += ["", "**Gate allowlist changes**"]
        body += [f"- `{n}`" for n in pf.get("allowlist", [])] or ["- none"]
    text = "\n".join(body)
    # Find our earlier comment by its marker. No GET /user, so a token with only the issue scope is enough. A comment
    # by someone else that copies the marker cannot be edited with this token: the PATCH is refused and a new comment
    # is posted. With a token configured, a comment that cannot be written fails the step: the reviewer relies on it.
    mine, seen, page = [], set(), 1
    while page < 20:
        st, cs = gitea("GET", f"/repos/{repo}/issues/{a.pr}/comments?page={page}&limit=50")
        if st != 200:
            die(f"PR comment failed: listing comments returned HTTP {st}")
        new = [c for c in cs or [] if c["id"] not in seen]
        if not new:
            break
        seen.update(c["id"] for c in new)
        mine += [c["id"] for c in new if mark in (c.get("body") or "")]
        page += 1
    for cid in reversed(mine):
        st, _ = gitea("PATCH", f"/repos/{repo}/issues/comments/{cid}", {"body": text})
        if st == 200:
            log(f"PR #{a.pr} comment updated")
            return
    st, _ = gitea("POST", f"/repos/{repo}/issues/{a.pr}/comments", {"body": text})
    if st != 201:
        die(f"PR comment failed: HTTP {st}")
    log(f"PR #{a.pr} comment created")


def cmd_pr_for_commit(a):
    st, pr = gitea("GET", f"/repos/{os.environ.get('GITEA_REPO', '')}/commits/{a.sha}/pull")
    print(pr.get("number", "") if st == 200 and pr else "")


# ---------------------------------------------------------------- publish helpers
def cmd_changed_urls(a):
    changed = run(["git", "-C", a.repo, "diff", "--name-only", "--no-renames", f"{a.old}..{a.new}", "--",
                   "content/", "static/"]).split()
    pages = list(csv.DictReader(open(a.pages)))
    site = a.site.rstrip("/")
    urls = {site + "/"}
    for f in changed:
        if f.startswith("static/"):
            urls.add(site + "/" + urllib.parse.quote(f[len("static/"):]))
            continue
        for p in pages:
            src = p.get("path", "")
            bundle = os.path.dirname(src) if os.path.basename(src) in ("index.md", "_index.md") else None
            if src == f or (bundle and f.startswith(bundle + "/")):
                if p.get("permalink"):
                    urls.add(p["permalink"])
    for u in sorted(urls):
        print(u)


def cmd_pages_wait(a):
    url = f"https://api.github.com/repos/{a.github_repo}/actions/runs?head_sha={a.sha}&event=push&per_page=10"
    etag, data, t0 = None, None, time.time()
    while time.time() - t0 < a.timeout:
        hdr = {"Accept": "application/vnd.github+json", "User-Agent": "blogci"}
        if etag:
            hdr["If-None-Match"] = etag
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30) as r:
                etag, data = r.headers.get("ETag"), json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 304:
                log(f"GitHub API HTTP {e.code}")
        runs = (data or {}).get("workflow_runs", [])
        if runs:
            r0 = runs[0]
            log(f"GitHub run {r0.get('name')!r}: {r0.get('status')} {r0.get('conclusion') or ''}")
            if r0.get("status") == "completed":
                if r0.get("conclusion") == "success":
                    print(r0.get("html_url", ""))
                    return
                die(f"GitHub Pages run concluded {r0.get('conclusion')}: {r0.get('html_url')}")
        time.sleep(30)   # unauthenticated: 60 requests/h; 304 answers do not count
    die(f"no completed GitHub Pages run for {a.sha[:10]} within {a.timeout}s")


def cmd_check_urls(a):
    bad = []
    for u in [x.strip() for x in open(a.file) if x.strip()]:
        code = None
        for attempt in range(6):
            sep = "&" if "?" in u else "?"
            try:
                req = urllib.request.Request(f"{u}{sep}v={a.tag}", headers={"User-Agent": "blogci"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
            except Exception as e:
                code = type(e).__name__
            if code == 200:
                break
            time.sleep(20)
        log(f"{u} -> {code}")
        if code != 200:
            bad.append(u)
    if bad:
        die(f"{len(bad)} URL(s) not 200")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("theme"); s.add_argument("--repo", required=True); s.add_argument("--cache", required=True)
    s.add_argument("--out", required=True)
    for name in ("build", "list"):
        s = sub.add_parser(name)
        for k in ("--src", "--config", "--themes"):
            s.add_argument(k, required=True)
        if name == "build":
            s.add_argument("--out", required=True); s.add_argument("--base-url", required=True)
            s.add_argument("--drafts", action="store_true")
    s = sub.add_parser("s3-sync"); s.add_argument("--dir", required=True); s.add_argument("--prefix", required=True)
    s = sub.add_parser("s3-delete"); s.add_argument("--prefix", required=True)
    s = sub.add_parser("pipeline-files")
    for k in ("--repo", "--base", "--head"):
        s.add_argument(k, required=True)
    s = sub.add_parser("comment"); s.add_argument("--pr", required=True, type=int)
    s.add_argument("--kind", choices=["preview", "publish"], required=True)
    s.add_argument("--status", choices=["ok", "fail"], required=True)
    for k in ("--url", "--run-url", "--commit", "--note", "--pipeline"):
        s.add_argument(k)
    s.add_argument("--reports", nargs="*")
    s = sub.add_parser("pr-for-commit"); s.add_argument("--sha", required=True)
    s = sub.add_parser("changed-urls")
    for k in ("--repo", "--old", "--new", "--pages", "--site"):
        s.add_argument(k, required=True)
    s = sub.add_parser("pages-wait"); s.add_argument("--github-repo", required=True); s.add_argument("--sha", required=True)
    s.add_argument("--timeout", type=int, default=1200)
    s = sub.add_parser("check-urls"); s.add_argument("--file", required=True); s.add_argument("--tag", required=True)
    a = ap.parse_args()
    {"theme": cmd_theme, "build": cmd_build, "list": cmd_list, "s3-sync": cmd_s3_sync, "s3-delete": cmd_s3_delete,
     "pipeline-files": cmd_pipeline_files, "comment": cmd_comment, "pr-for-commit": cmd_pr_for_commit,
     "changed-urls": cmd_changed_urls, "pages-wait": cmd_pages_wait, "check-urls": cmd_check_urls}[a.cmd](a)


if __name__ == "__main__":
    main()
