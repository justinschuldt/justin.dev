#!/usr/bin/env python3
"""Leak gate for this blog. Everything merged to main becomes public, so nothing private may pass.

Runs on the self-hosted Gitea runner, always from the BASE branch (pull_request_target / push to main).
This file is public too: it holds only generic patterns. Site-specific identifiers (domains, host names, serials,
names, location, public address) come from a JSON file on the runner (env BLOG_IDENTIFIERS), and the private
values to block come as salted sha256 hashes (env BLOG_DENYLIST). Neither file is in the repository.

  leak_gate.py source REPO_DIR [--allow-dir DIR] [--report FILE]
        tree checks on REPO_DIR's HEAD (no symlinks, no submodule other than the theme, size limits),
        then layers 1-4 over every tracked file
  leak_gate.py site PUBLIC_DIR [--ignore-host HOST] [--allow-dir DIR] [--report FILE]
        layers 1-4 over a built site (allowlist entries apply site-wide here)
  leak_gate.py commits REPO_DIR --base SHA --head SHA [--identity "Name <mail>"] [--max N] [--report FILE]
        commit messages base..head through layers 1-3; optional: every commit's author AND committer must equal
        --identity, no merge commits, at most N commits

Layers: 1 hashed denylist (private values), 2 secret patterns (keys, tokens, ESPHome/Wi-Fi secrets),
3 identifiers (private addresses, MACs, e-mail, coordinates, serials + the runner's identifier list),
4 media metadata (GPS, camera/device, location tags; text metadata also goes through layers 1-3).
File and directory names go through layers 1-3 too (rules show as "<rule> (path)").
A file that is not UTF-8 text must have an extension on the accepted list (BINARY_OK: the image/video kinds that
layer 4 reads, binary STL models, icons); anything else is the finding `unreadable-file`: the gate cannot read it,
so it must not pass unseen. Accepted binary files get no content check beyond layer 4: a person looks at them.
Listed names match whether their parts are joined by '-', '_' or a space (Home Assistant entity ids).
Only layer-3 findings can be allowlisted, per post, in .gitea/leak-allow/*.txt (see README there); never the
public address (rule public-ip) or anything near the home location.
Exit 0 = clean, 1 = findings, 2 = the gate could not run (missing denylist/identifiers/exiftool): fail closed.
Output never contains a matched value: findings show rule, file, line and an excerpt with the match masked.
Stdlib only.
"""
import argparse, fnmatch, hashlib, html, ipaddress, json, os, re, shutil, subprocess, sys

MAX_FILE = 25 * 1024 * 1024      # GitHub rejects > 100 MB; posts should carry resized media
WARN_FILE = 3 * 1024 * 1024
THEME_PATH = "themes/PaperMod"   # the only submodule allowed (pinned theme)
MEDIA = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".tif", ".tiff", ".heic", ".heif", ".avif", ".dng",
         ".mp4", ".mov", ".m4v", ".pdf")
# Non-text kinds that may pass: the image/video kinds above (layer 4 checks their metadata), binary STL models
# (accepted as is) and icons (the site's favicon). PDF is not on it: its text cannot be read here. Every other
# file that is not UTF-8 text fails as `unreadable-file`. Extend this list only in a reviewed PR.
BINARY_OK = tuple(x for x in MEDIA if x != ".pdf") + (".stl", ".ico")
NOT_ALLOWABLE = ("home-location", "public-ip")
SEP = re.compile(r"[\s\"'`<>()\[\]{},;|&]+")   # same tokenizer as the wiki's secret gate
MAXTOK = 4096
F = re.IGNORECASE


# ---------------------------------------------------------------- helpers
class Report:
    def __init__(self, mode):
        self.mode, self.findings, self.allowed, self.warnings, self.stats = mode, [], [], [], {}

    def add(self, layer, rule, path, line=0, excerpt="", value=None, allowable=False):
        self.findings.append({"layer": layer, "rule": rule, "file": path, "line": line, "excerpt": excerpt,
                              "_value": value, "_allowable": allowable})

    def warn(self, msg):
        self.warnings.append(msg)

    def apply_allowlist(self, allow, sitewide):
        keep = []
        for f in self.findings:
            if f["_allowable"] and f["_value"] is not None and allow.permits(f["rule"], f["_value"], f["file"], sitewide):
                self.allowed.append(f)
            else:
                keep.append(f)
        self.findings = keep

    def dump(self, path):
        clean = lambda xs: [{k: v for k, v in x.items() if not k.startswith("_")} for x in xs]
        d = {"mode": self.mode, "result": "fail" if self.findings else "pass", "findings": clean(self.findings),
             "allowed": len(self.allowed), "allowed_rules": sorted({a["rule"] for a in self.allowed}),
             "warnings": self.warnings, "stats": self.stats}
        if path:
            with open(path, "w") as fh:
                json.dump(d, fh, indent=1)
        for f in d["findings"]:
            loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"FAIL L{f['layer']} {f['rule']:<20} {loc}  {f['excerpt']}")
        for w in self.warnings:
            print("WARN", w)
        print(f"leak_gate {self.mode}: {len(d['findings'])} finding(s), {len(self.allowed)} allowlisted, "
              f"{len(self.warnings)} warning(s); {json.dumps(self.stats, sort_keys=True)}")
        return 1 if d["findings"] else 0


def fail_closed(msg):
    print(f"leak_gate: CANNOT RUN: {msg} (fail closed)")
    sys.exit(2)


def mask(line, start, end, rule):
    a = max(0, start - 30)
    b = min(len(line), end + 30)
    s = (line[a:start] + f"[{rule}]" + line[end:b]).replace("\n", " ").replace("\r", " ")
    return ("..." if a else "") + s.strip() + ("..." if b < len(line) else "")


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def line_at(text, pos):
    a = text.rfind("\n", 0, pos) + 1
    b = text.find("\n", pos)
    return a, text[a:b if b >= 0 else len(text)]


def as_text(data):
    """The file's text if it is UTF-8 without NUL bytes (BOM allowed), else None."""
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def term_pattern(v):
    """A listed name whose parts are joined by '-', '_' or a space matches with any of the three."""
    return "[-_ ]".join(re.escape(p) for p in re.split(r"[-_ ]", v))


def norm_term(s):
    return re.sub(r"[-_ ]", "-", s.lower())


# ---------------------------------------------------------------- layer 1: hashed denylist
class Denylist:
    def __init__(self, path):
        if not path or not os.path.isfile(path):
            fail_closed(f"denylist {path!r} missing")
        d = json.load(open(path))
        self.salt = bytes.fromhex(d["salt"])
        self.hashes = set(d["hashes"])
        self.lengths = sorted(d["lengths"])
        self.sep_lengths = d.get("sep_lengths", [])
        self.count = d.get("count", len(self.hashes))
        if not self.hashes or not self.lengths:
            fail_closed("empty denylist")
        self.cache = {}

    def scan(self, text):
        sha, salt, hs, found = hashlib.sha256, self.salt, self.hashes, set()
        for L in self.sep_lengths:                      # values containing separators: sliding window
            for t in {text, html.unescape(text)}:
                for i in range(len(t) - L + 1):
                    h = sha(salt + t[i:i + L].encode()).hexdigest()
                    if h in hs:
                        found.add((h[:8], L))
        for tok in set(SEP.split(text)) | set(SEP.split(html.unescape(text))):
            n = len(tok)
            if n < self.lengths[0]:
                continue
            if tok not in self.cache:
                hit = set()
                for L in self.lengths:
                    if L > n:
                        break
                    if n > MAXTOK and L > 128:
                        continue
                    for i in range(n - L + 1):
                        h = sha(salt + tok[i:i + L].encode()).hexdigest()
                        if h in hs:
                            hit.add((h[:8], L))
                self.cache[tok] = hit
            found |= self.cache[tok]
        return found


# ---------------------------------------------------------------- layer 2: secret patterns (never allowlisted)
PLACEHOLDER = re.compile(r"^(!secret|<|\$|\{\{|\*{3}|x{3,}|redacted|changeme|example|placeholder|your[_-]|none$|null$|"
                         r"true$|false$|secrets\.|env\.|vars\.)", F)
L2 = [
    ("private-key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")),
    ("private-key", re.compile(r"PuTTY-User-Key-File-\d")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("aws-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("google-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-|ant-|live-)?[A-Za-z0-9_-]{20,}")),
    ("stripe-key", re.compile(r"\b[rs]k_live_[A-Za-z0-9]{16,}")),
    ("tailscale-key", re.compile(r"\btskey-[a-z]+-[A-Za-z0-9-]{10,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("telegram-token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b")),
    ("discord-webhook", re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}", F)),
    ("auth-header", re.compile(r"\bAuthorization:\s*(?:Bearer|token|Basic)\s+(?P<v>[A-Za-z0-9._~+/=-]{16,})", F)),
    ("url-credentials", re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@\"'<>]+:(?P<v>[^/\s@\"'<>]{3,})@", F)),
    ("esphome-api-key", re.compile(r"(?m)^\s*key:\s*[\"']?(?P<v>[A-Za-z0-9+/]{43}=)")),
    ("wifi-ssid", re.compile(r"(?m)^\s*-?\s*ssid:\s*[\"']?(?P<v>[^\s\"'#][^\"'#\n]*)")),
    ("wifi-qr", re.compile(r"WIFI:(?:[TSPH]:[^;]*;){2,}", F)),
    ("secret-assignment", re.compile(
        r"(?<![A-Za-z0-9_])(?:pass(?:word|wd)?|pwd|secret|token|api[_-]?key|psk|passphrase|wpa_passphrase|"
        r"auth[_-]?key|client[_-]?secret|ota[_-]?password|encryption[_-]?key)(?![A-Za-z0-9_])[\"']?\s*[:=]\s*"
        r"[\"']?(?P<v>[^\s\"'`,;#]{6,})", F)),
]


def scan_l2(text, path, rep, where=""):
    for rule, rx in L2:
        for m in rx.finditer(text):
            v = m.groupdict().get("v")
            if v is not None and (PLACEHOLDER.search(v) or re.search(r"[(){}\[\]$%]", v)):
                continue
            if rule == "wifi-ssid" and v is not None and v.strip().startswith("!secret"):
                continue
            s, e = (m.start("v"), m.end("v")) if v is not None else (m.start(), m.end())
            a, ln = line_at(text, s)
            rep.add(2, rule + where, path, line_of(text, s), mask(ln, s - a, e - a, rule))


# ---------------------------------------------------------------- layer 3: identifiers (allowlistable per post)
RX_IPV4 = re.compile(r"(?<![\d.])(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?![\d])")
RX_IPV6 = re.compile(r"(?<![0-9A-Fa-f:])((?:f[cd][0-9a-f]{2}|fe80):[0-9a-f:]{2,})", F)
RX_MAC = re.compile(r"(?<![0-9A-Fa-f:-])([0-9A-Fa-f]{2}(?:([:-])[0-9A-Fa-f]{2})(?:\2[0-9A-Fa-f]{2}){4})(?![0-9A-Fa-f:-])"
                    r"|(?<![0-9a-f.])([0-9a-f]{4}\.[0-9a-f]{4}\.[0-9a-f]{4})(?![0-9a-f.])", F)
RX_EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})")
EMAIL_OK = re.compile(r"^git@github\.com$|@example\.(com|org|net)$|@users\.noreply\.github\.com$", F)
RX_COORD = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,})\s*[,;/ ]\s*(-?\d{1,3}\.\d{4,})(?![\d.])")
RX_COORD_KEY = re.compile(r"(?im)\b(?:latitude|longitude|lat|lon|lng)\b[\"']?\s*[:=]\s*[\"']?(-?\d{1,3}\.\d{3,})")
RX_SERIAL = re.compile(r"\bserial(?:[ _-]?(?:no|number|num|#))?\b[\"']?\s*[:=#]\s*[\"']?([A-Z0-9][A-Z0-9-]{5,})", F)
RX_NUMPAIR = re.compile(r"(?<![\d.])(-?\d{1,3}\.\d{2,})\s*[,;/ ]\s*(-?\d{1,3}\.\d{2,})(?![\d.])")


CGNAT = ipaddress.ip_network((0x64400000, 10))   # RFC 6598 shared address space (Tailscale etc.)


def private_ip(s):
    try:
        ip = ipaddress.ip_address(s)
    except ValueError:
        return False
    if ip.version == 4 and ip in CGNAT:
        return True
    return ip.is_private and not ip.is_loopback and not ip.is_unspecified and ip.version == 4 and \
        not any(ip in ipaddress.ip_network(n) for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"))


class Identifiers:
    """Runner file: {"v":1, "domains":[...], "terms":[{"rule":..,"value":..}], "home":{"lat":..,"lon":..,"radius_deg":..}}"""

    def __init__(self, path):
        if not path or not os.path.isfile(path):
            fail_closed(f"identifier list {path!r} missing")
        d = json.load(open(path))
        self.domains = [x.lower().strip(".") for x in d.get("domains", []) if x.strip(".")]
        self.home = d.get("home")
        if not self.domains:
            fail_closed("identifier list has no domains")
        self.rx_domain = re.compile(r"(?<![A-Za-z0-9-])((?:[A-Za-z0-9-]+\.)*(?:" +
                                    "|".join(re.escape(x) for x in sorted(self.domains, key=len, reverse=True)) +
                                    r"))(?![A-Za-z0-9-])", F)
        by_rule = {}   # term options: "case": true = case-sensitive match; "level": "warn" = report, don't block
        for t in d.get("terms", []):
            v = str(t.get("value", "")).strip()
            if len(v) >= 3:
                key = (t.get("rule", "identifier"), bool(t.get("case")), t.get("level", "fail"))
                by_rule.setdefault(key, set()).add(v)
        self.rx_terms = [(rule, level, re.compile(r"(?<![A-Za-z0-9])(" + "|".join(term_pattern(v) for v in
                          sorted(vals, key=len, reverse=True)) + r")(?![A-Za-z0-9])", 0 if case else F))
                         for (rule, case, level), vals in sorted(by_rule.items())]
        self.count = len(self.domains) + sum(len(v) for v in by_rule.values()) + (1 if self.home else 0)


def scan_l3(text, path, rep, ids, where=""):
    def hit(rule, m, grp=1, allowable=True):
        s, e = m.start(grp), m.end(grp)
        a, ln = line_at(text, s)
        rep.add(3, rule + where, path, line_of(text, s), mask(ln, s - a, e - a, rule), m.group(grp), allowable)

    for m in RX_IPV4.finditer(text):
        if private_ip(m.group(1)):
            hit("private-ip", m)
    for m in RX_IPV6.finditer(text):
        if m.group(1).count(":") >= 2:
            hit("private-ipv6", m)
    for m in RX_MAC.finditer(text):
        hit("mac-address", m, 1 if m.group(1) else 3)
    for m in RX_EMAIL.finditer(text):
        if not EMAIL_OK.search(m.group(1)):
            hit("email", m)
    for m in RX_COORD.finditer(text):
        la, lo = float(m.group(1)), float(m.group(2))
        if abs(la) <= 90 and abs(lo) <= 180:
            hit("coordinates", m, 0)
    for m in RX_COORD_KEY.finditer(text):
        hit("coordinates", m)
    for m in RX_SERIAL.finditer(text):
        hit("serial", m)
    for m in ids.rx_domain.finditer(text):
        hit("internal-domain", m)
    for rule, level, rx in ids.rx_terms:
        for m in rx.finditer(text):
            if level == "warn":
                a, ln = line_at(text, m.start(1))
                rep.warn(f"{rule}{where} {path}:{line_of(text, m.start(1))} "
                         f"{mask(ln, m.start(1) - a, m.end(1) - a, rule)} (redact unless intended)")
            else:
                hit(rule, m, allowable=rule not in NOT_ALLOWABLE)
    if ids.home:   # anything near home, even at low precision, is never allowlisted
        hl, ho, r = float(ids.home["lat"]), float(ids.home["lon"]), float(ids.home.get("radius_deg", 0.5))
        for m in RX_NUMPAIR.finditer(text):
            for la, lo in ((m.group(1), m.group(2)), (m.group(2), m.group(1))):
                if abs(float(la) - hl) <= r and abs(float(lo) - ho) <= r:
                    hit("home-location", m, 0, allowable=False)
                    break


# ---------------------------------------------------------------- allowlist (layer 3 only)
class Allowlist:
    """.gitea/leak-allow/<post>.txt: 'scope <glob>' lines (repo paths) and '<rule> <literal>' lines."""

    def __init__(self, d, rep):
        self.entries = []   # (rule, literal_lower, [scopes], file)
        self.files = []
        if not d or not os.path.isdir(d):
            return
        for fn in sorted(os.listdir(d)):
            p = os.path.join(d, fn)
            if not fn.endswith(".txt") or os.path.islink(p) or not os.path.isfile(p):
                continue
            self.files.append(fn)
            scopes, items = [], []
            for raw in open(p, errors="replace"):
                ln = raw.strip()
                if not ln or ln.startswith("#"):
                    continue
                k, _, v = ln.partition(" ")
                if k == "scope":
                    scopes.append(v.strip())
                elif v.strip():
                    items.append((k, v.strip().lower()))
            if not scopes:
                rep.warn(f"allowlist {fn}: no 'scope' line, entries apply to the built site only")
            for k, v in items:
                if k in NOT_ALLOWABLE or not k.replace("-", "").isalnum():
                    rep.warn(f"allowlist {fn}: rule {k!r} cannot be allowlisted, entry ignored")
                    continue
                self.entries.append((k, v, scopes, fn))

    def permits(self, rule, value, path, sitewide):
        base_rule = rule.split(" ")[0]
        for k, v, scopes, fn in self.entries:
            if k != base_rule or norm_term(v) != norm_term(value):
                continue
            if sitewide or any(fnmatch.fnmatch(path, s) for s in scopes) or path == ".gitea/leak-allow/" + fn:
                return True   # an allowlist file may contain its own (layer-3) entries
        return False


# ---------------------------------------------------------------- layer 4: media metadata
GPS_TAG = re.compile(r"^GPS|GPS(Latitude|Longitude|Position|Coordinates|Altitude)", F)
DEVICE_TAGS = {"make", "model", "serialnumber", "internalserialnumber", "bodyserialnumber", "lensserialnumber",
               "cameraserialnumber", "ownername", "cameraownername", "hostcomputer", "uniquecameramodel", "lensmake",
               "lensmodel", "artist", "creator", "author", "by-line", "deviceserialnumber", "imageuniqueid"}
LOCATION_TAGS = {"city", "state", "country", "countrycode", "sub-location", "sublocation", "province-state",
                 "location", "locationname", "locationcreated", "locationshown", "countryname", "provincestate",
                 "worldregion", "countrycodes"}


def scan_media(files, root, rep, dl, ids):
    if not files:
        return
    exiftool = shutil.which("exiftool")
    if not exiftool:
        fail_closed("exiftool not installed")
    for i in range(0, len(files), 200):
        chunk = files[i:i + 200]
        p = subprocess.run([exiftool, "-j", "-G1", "-a", "-n", "-q", "-q", "-x", "System:all", "-x", "File:all",
                            "-x", "ExifTool:all", "-x", "Composite:all"] + [os.path.join(root, f) for f in chunk],
                           capture_output=True, text=True)
        try:
            data = json.loads(p.stdout or "[]")
        except ValueError:
            fail_closed(f"exiftool output unreadable ({p.stderr.strip()[:200]})")
            return
        by_src = {os.path.relpath(x.get("SourceFile", ""), root): x for x in data}
        for f in chunk:
            meta = by_src.get(f)
            if meta is None:
                rep.add(4, "media-unreadable", f, 0, "exiftool returned nothing")
                continue
            texts = []
            for key, val in meta.items():
                if key == "SourceFile":
                    continue
                grp, _, tag = key.rpartition(":")
                if grp.startswith("ICC"):
                    continue
                t = tag.lower()
                if GPS_TAG.search(tag) or grp.upper().startswith("GPS"):
                    rep.add(4, "media-gps", f, 0, f"{key} present")
                elif grp.startswith("MakerNotes") or t.startswith("makernote"):
                    rep.add(4, "media-makernotes", f, 0, f"{key} present")
                elif t in DEVICE_TAGS and str(val).strip():
                    rep.add(4, "media-device", f, 0, f"{key} present")
                elif t in LOCATION_TAGS and str(val).strip():
                    rep.add(4, "media-location", f, 0, f"{key} present")
                if isinstance(val, str) and len(val) >= 3 and not val.startswith("(Binary data"):
                    texts.append(val)
            if texts:
                blob = "\n".join(texts)
                for h8, L in sorted(dl.scan(blob)):
                    rep.add(1, "denylist (metadata)", f, 0, f"hashed private value {h8} (len={L})")
                scan_l2(blob, f, rep, " (metadata)")
                scan_l3(blob, f, rep, ids, " (metadata)")


# ---------------------------------------------------------------- scanning a set of files
def scan_paths(paths, rep, dl, ids, ignore_host=None):
    """File and directory names are public too: each name once, through layers 1-3, shown with its full path."""
    for p in sorted(set(paths)):
        name = p.rstrip("/").rsplit("/", 1)[-1]
        if ignore_host:
            name = re.sub(re.escape(ignore_host), "preview-host.invalid", name, flags=F)
        for h8, L in sorted(dl.scan(name)):
            rep.add(1, "denylist (path)", p, 0, f"hashed private value {h8} (len={L})")
        scan_l2(name, p, rep, " (path)")
        scan_l3(name, p, rep, ids, " (path)")
    rep.stats["paths"] = len(set(paths))


def with_dirs(files):
    out = set(files)
    for f in files:
        parts = f.split("/")
        out.update("/".join(parts[:i]) for i in range(1, len(parts)))
    return out


def scan_files(root, files, rep, dl, ids, ignore_host=None):
    media, ntext, nbin = [], 0, 0
    for f in files:
        p = os.path.join(root, f)
        try:
            st = os.lstat(p)
        except FileNotFoundError:
            continue
        if not os.path.isfile(p) or os.path.islink(p):
            continue
        if st.st_size > MAX_FILE:
            rep.add(0, "file-too-large", f, 0, f"{st.st_size // 1048576} MB > {MAX_FILE // 1048576} MB")
        elif st.st_size > WARN_FILE and f.lower().endswith(MEDIA):
            rep.warn(f"{f}: {st.st_size // 1024} KB, consider resizing")
        if f.lower().endswith(MEDIA):
            media.append(f)
        data = open(p, "rb").read()
        text = as_text(data)
        if text is None:
            nbin += 1
            if not f.lower().endswith(BINARY_OK):
                rep.add(0, "unreadable-file", f, 0, "not UTF-8 text and not an accepted file kind "
                        f"({' '.join(BINARY_OK)}): the gate cannot read it. Use text or an accepted kind.")
            continue
        if ignore_host:
            text = re.sub(re.escape(ignore_host), "preview-host.invalid", text, flags=F)
        ntext += 1
        for h8, L in sorted(dl.scan(text)):
            rep.add(1, "denylist", f, 0, f"hashed private value {h8} (len={L})")
        scan_l2(text, f, rep)
        scan_l3(text, f, rep, ids)
    scan_media(media, root, rep, dl, ids)
    rep.stats.update({"files": len(files), "text_files": ntext, "media_files": len(media), "binary_files": nbin,
                      "denylist_values": dl.count, "identifiers": ids.count})


def gitb(repo, *a):
    p = subprocess.run(["git", "-C", repo] + list(a), capture_output=True)
    if p.returncode:
        fail_closed(f"git {' '.join(a[:2])}: {p.stderr.decode(errors='replace').strip()[:200]}")
    return p.stdout


def git(repo, *a):
    return gitb(repo, *a).decode()


def tree_checks(repo, rep):
    """Untracked trickery is impossible (we only scan tracked files), but the checkout itself must be clean."""
    files = []
    for ent in gitb(repo, "ls-tree", "-r", "-z", "--full-tree", "HEAD").split(b"\0"):
        if not ent:
            continue
        meta, path = ent.split(b"\t", 1)
        mode, typ, _ = meta.decode().split()
        path = path.decode("utf-8", errors="replace")
        if mode == "120000":
            rep.add(0, "symlink", path, 0, "symlinks are not allowed (Hugo would copy the link target)")
        elif mode == "160000":
            if path != THEME_PATH:
                rep.add(0, "submodule", path, 0, f"only {THEME_PATH} may be a submodule")
        elif typ == "blob":
            files.append(path)
    for dp, dns, fns in os.walk(repo):
        dns[:] = [d for d in dns if not (dp == repo and d == ".git")]
        for n in dns + fns:
            p = os.path.join(dp, n)
            if os.path.islink(p):
                rel = os.path.relpath(p, repo)
                if not any(x["file"] == rel and x["rule"] == "symlink" for x in rep.findings):
                    rep.add(0, "symlink", rel, 0, "symlink in the checkout")
    return files


def cmd_source(a):
    rep = Report("source")
    dl, ids = Denylist(os.environ.get("BLOG_DENYLIST")), Identifiers(os.environ.get("BLOG_IDENTIFIERS"))
    allow = Allowlist(a.allow_dir, rep)
    files = tree_checks(a.repo, rep)
    scan_files(a.repo, files, rep, dl, ids)
    scan_paths(with_dirs(files), rep, dl, ids)
    rep.apply_allowlist(allow, sitewide=False)
    rep.stats["allowlist_files"] = len(allow.files)
    return rep.dump(a.report)


def cmd_site(a):
    rep = Report("site")
    dl, ids = Denylist(os.environ.get("BLOG_DENYLIST")), Identifiers(os.environ.get("BLOG_IDENTIFIERS"))
    allow = Allowlist(a.allow_dir, rep)
    files, dirs = [], []
    for dp, dns, fns in os.walk(a.public):
        for n in dns + fns:
            p = os.path.join(dp, n)
            if os.path.islink(p):
                rep.add(0, "symlink", os.path.relpath(p, a.public), 0, "symlink in the built site")
        files += [os.path.relpath(os.path.join(dp, n), a.public) for n in fns]
        dirs += [os.path.relpath(os.path.join(dp, n), a.public) for n in dns]
    if "index.html" not in files:
        rep.add(0, "no-index", "index.html", 0, "built site has no index.html")
    scan_files(a.public, sorted(files), rep, dl, ids, a.ignore_host)
    scan_paths(with_dirs(files) | set(dirs), rep, dl, ids, a.ignore_host)
    rep.apply_allowlist(allow, sitewide=True)
    return rep.dump(a.report)


def cmd_commits(a):
    rep = Report("commits")
    dl, ids = Denylist(os.environ.get("BLOG_DENYLIST")), Identifiers(os.environ.get("BLOG_IDENTIFIERS"))
    for s in (a.base, a.head):
        if not re.fullmatch(r"[0-9a-f]{40}", s or ""):
            fail_closed("base/head must be full commit ids")
    shas = git(a.repo, "rev-list", "--reverse", f"{a.base}..{a.head}").split()
    if not shas:
        rep.add(0, "no-commits", a.head[:10], 0, "head adds no commits to base")
    if a.max and len(shas) > a.max:
        rep.add(0, "too-many-commits", a.head[:10], 0,
                f"{len(shas)} commits; squash to {a.max} before merge (fast-forward of one reviewed commit)")
    if subprocess.run(["git", "-C", a.repo, "merge-base", "--is-ancestor", a.base, a.head]).returncode != 0:
        rep.add(0, "not-fast-forward", a.head[:10], 0, "head is not based on the current base; rebase onto it")
    for sha in shas:
        parents, an, ae, cn, ce = git(a.repo, "show", "-s", "--format=%P%x00%an%x00%ae%x00%cn%x00%ce", sha).rstrip("\n").split("\0")
        msg = git(a.repo, "show", "-s", "--format=%B", sha)
        tag = f"commit {sha[:10]}"
        if len(parents.split()) > 1:
            rep.add(0, "merge-commit", tag, 0, "merge commits are not allowed")
        if a.identity:
            if f"{an} <{ae}>" != a.identity:
                rep.add(0, "author-identity", tag, 0, "author is not the public identity (BLOG_PUBLIC_IDENTITY)")
            if f"{cn} <{ce}>" != a.identity:
                rep.add(0, "committer-identity", tag, 0, "committer is not the public identity (BLOG_PUBLIC_IDENTITY)")
        for h8, L in sorted(dl.scan(msg)):
            rep.add(1, "denylist", tag, 0, f"hashed private value {h8} (len={L}) in the message")
        scan_l2(msg, tag, rep, " (message)")
        scan_l3(msg, tag, rep, ids, " (message)")
    rep.stats.update({"commits": len(shas)})
    return rep.dump(a.report)   # no allowlist for commit messages


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("source"); s.add_argument("repo"); s.add_argument("--allow-dir"); s.add_argument("--report")
    s = sub.add_parser("site"); s.add_argument("public"); s.add_argument("--ignore-host"); s.add_argument("--allow-dir")
    s.add_argument("--report")
    s = sub.add_parser("commits"); s.add_argument("repo"); s.add_argument("--base", required=True)
    s.add_argument("--head", required=True); s.add_argument("--identity"); s.add_argument("--max", type=int)
    s.add_argument("--report")
    a = ap.parse_args()
    sys.exit({"source": cmd_source, "site": cmd_site, "commits": cmd_commits}[a.cmd](a))


if __name__ == "__main__":
    main()
