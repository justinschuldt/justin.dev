#!/usr/bin/env python3
"""Checks a built copy of the site. Run by scripts/check.sh; stdlib only.

  check_site.py PUBLIC_DIR BASE_URL

  1. structured data: every application/ld+json block parses, and every {"@id": ...} reference points at a
     node defined on the same page
  2. internal links: every href/src that points into the site (root-relative, relative, or starting with
     BASE_URL) resolves to a file in PUBLIC_DIR; the same for links in llms.txt and the Markdown copies
  3. images inside a post (cover and body) have non-empty alt text
  4. search indexing: sitemap.xml lists exactly the pages that are indexable (canonical address is their own,
     no noindex, not a redirect), its images exist, and robots.txt names the sitemap and blocks nothing

Exit 0 = clean, 1 = findings (one per line: file: message).
"""
import json, os, re, sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
IMAGE_NS = "{http://www.google.com/schemas/sitemap-image/1.1}"
CONTENT_CLASSES = ("post-content", "entry-cover")


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.jsonld, self.bad_alt = [], [], []
        self.canonical, self.noindex, self.redirect = None, False, False
        self._in_ld, self._buf = False, []
        self._stack = []          # True for each open element that is (or is inside) post content

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        inside = bool(self._stack and self._stack[-1]) or any(c in (a.get("class") or "") for c in CONTENT_CLASSES)
        if tag not in VOID:
            self._stack.append(inside)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld, self._buf = True, []
        if tag == "link" and (a.get("rel") or "").lower() == "canonical":
            self.canonical = a.get("href")
        if tag == "meta" and (a.get("name") or "").lower() == "robots" and "noindex" in (a.get("content") or "").lower():
            self.noindex = True
        if tag == "meta" and (a.get("http-equiv") or "").lower() == "refresh":
            self.redirect = True
        for key in ("href", "src"):
            if a.get(key):
                self.links.append(a[key])
        for part in (a.get("srcset") or "").split(","):
            if part.strip():
                self.links.append(part.split()[0])
        if tag == "img" and inside and not (a.get("alt") or "").strip():
            self.bad_alt.append(a.get("src") or "?")

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.jsonld.append("".join(self._buf))
        if tag not in VOID and self._stack:
            self._stack.pop()

    def handle_data(self, data):
        if self._in_ld:
            self._buf.append(data)


def walk(node, defined, refs):
    if isinstance(node, dict):
        if "@id" in node:
            (refs if len(node) == 1 else defined).add(node["@id"])
        for v in node.values():
            walk(v, defined, refs)
    elif isinstance(node, list):
        for v in node:
            walk(v, defined, refs)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    root, base = os.path.abspath(sys.argv[1]), sys.argv[2].rstrip("/") + "/"
    base_path = urlsplit(base).path
    findings, pages, blocks, links = [], 0, 0, 0
    indexable = set()

    def target(url, page_url):
        """Path under root for an internal URL, or None when the URL leaves the site."""
        u = urlsplit(urljoin(page_url, url))
        if u.scheme not in ("http", "https") or u.netloc != urlsplit(base).netloc or not u.path.startswith(base_path):
            return None
        return unquote(u.path[len(base_path):])

    def exists(rel):
        p = os.path.join(root, rel)
        return os.path.isfile(p) or os.path.isfile(os.path.join(p, "index.html"))

    for dirpath, _, files in os.walk(root):
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root)
            page_url = urljoin(base, rel.replace(os.sep, "/"))
            if name.endswith(".html"):
                page = Page()
                page.feed(open(path, encoding="utf-8").read())
                pages += 1
                own_url = page_url[:-len("index.html")] if name == "index.html" else page_url
                if name != "404.html" and not page.noindex and not page.redirect:
                    if page.canonical == own_url:
                        indexable.add(own_url)
                    else:
                        findings.append(f"{rel}: canonical is {page.canonical}, expected {own_url}")
                found = page.links
                for raw in page.jsonld:
                    blocks += 1
                    try:
                        data = json.loads(raw)
                    except ValueError as e:
                        findings.append(f"{rel}: JSON-LD does not parse: {e}")
                        continue
                    defined, refs = set(), set()
                    walk(data, defined, refs)
                    for r in sorted(refs - defined):
                        findings.append(f"{rel}: JSON-LD reference to {r} has no node on this page")
                for src in page.bad_alt:
                    findings.append(f"{rel}: image without alt text: {src}")
            elif name.endswith((".md", ".txt")) and name != "robots.txt":
                found = re.findall(r"\]\(([^)\s]+)\)", open(path, encoding="utf-8").read())
            else:
                continue
            for url in found:
                if url.startswith(("#", "mailto:", "data:", "javascript:")):
                    continue
                t = target(url, page_url)
                if t is None:
                    continue
                links += 1
                if not exists(t):
                    findings.append(f"{rel}: broken internal link: {url}")

    try:
        sitemap = ET.parse(os.path.join(root, "sitemap.xml"))
        listed = {e.text for e in sitemap.iter(SITEMAP_NS + "loc")}
        for url in sorted(indexable - listed):
            findings.append(f"sitemap.xml: indexable page is missing: {url}")
        for url in sorted(listed - indexable):
            findings.append(f"sitemap.xml: lists a page that is not indexable: {url}")
        for e in sitemap.iter(IMAGE_NS + "loc"):
            t = target(e.text, base)
            if t is not None and not exists(t):
                findings.append(f"sitemap.xml: image does not exist: {e.text}")
    except (OSError, ET.ParseError) as e:
        findings.append(f"sitemap.xml: cannot be read: {e}")

    try:
        robots = open(os.path.join(root, "robots.txt"), encoding="utf-8").read().splitlines()
        if f"Sitemap: {base}sitemap.xml" not in [line.strip() for line in robots]:
            findings.append(f"robots.txt: does not name {base}sitemap.xml")
        if any(re.match(r"\s*disallow:\s*[^\s#]", line, re.I) for line in robots):
            findings.append("robots.txt: blocks crawling")
    except OSError as e:
        findings.append(f"robots.txt: cannot be read: {e}")

    for f in findings:
        print(f)
    print(f"checked {pages} pages, {blocks} JSON-LD blocks, {links} internal links: "
          f"{len(findings)} finding(s)", file=sys.stderr)
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
