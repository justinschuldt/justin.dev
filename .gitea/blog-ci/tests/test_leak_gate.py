#!/usr/bin/env python3
"""Tests for leak_gate.py with synthetic identifiers only (no real values).

  python3 -m unittest discover -s .gitea/blog-ci/tests -v

Values the real gate would flag (private addresses) are assembled at run time, so this file passes the gate.
"""
import hashlib, json, os, struct, subprocess, sys, tempfile, unittest, zipfile

GATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "leak_gate.py")
PRIV = ".".join(["10", "9", "8", "7"])          # a private address
WAN = ".".join(["203", "0", "113", "7"])        # documentation range, used as the synthetic public address
CANARY = "Zz" + "canary" + "4711" + "Qq"         # synthetic private value (layer 1)
HOST = "zq-node-7"
DEVICE = "Qx Sensor 4"
NAME_FAIL, NAME_WARN = "Zelda", "Maylee"


def write(root, rel, data):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())


def binary_stl():
    tri = struct.pack("<12fH", *([0.0] * 12), 0)
    return b"\0" * 80 + struct.pack("<I", 1) + tri


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        salt = os.urandom(16)
        with open(os.path.join(t, "deny.json"), "w") as fh:
            json.dump({"salt": salt.hex(), "hashes": [hashlib.sha256(salt + CANARY.encode()).hexdigest()],
                       "lengths": [len(CANARY)], "count": 1}, fh)
        with open(os.path.join(t, "ids.json"), "w") as fh:
            json.dump({"v": 1, "domains": ["corp.invalid"], "terms": [
                {"rule": "hostname", "value": HOST},
                {"rule": "device-name", "value": DEVICE, "level": "warn"},
                {"rule": "name", "value": NAME_FAIL, "case": True},
                {"rule": "name", "value": NAME_WARN, "case": True, "level": "warn"},
                {"rule": "public-ip", "value": WAN}]}, fh)
        self.env = dict(os.environ, BLOG_DENYLIST=os.path.join(t, "deny.json"),
                        BLOG_IDENTIFIERS=os.path.join(t, "ids.json"), PYTHONDONTWRITEBYTECODE="1")
        self.site = os.path.join(t, "public")
        write(self.site, "index.html", "<html><body>Hello, written on 3 March 2025.</body></html>")

    def tearDown(self):
        self.tmp.cleanup()

    def run_gate(self, *args):
        rep = os.path.join(self.tmp.name, "report.json")
        p = subprocess.run([sys.executable, GATE] + list(args) + ["--report", rep], capture_output=True, text=True,
                           env=self.env)
        self.assertIn(p.returncode, (0, 1), p.stdout + p.stderr)
        with open(rep) as fh:
            d = json.load(fh)
        return p.returncode, {f["rule"] for f in d["findings"]}, d

    def site_gate(self, *extra):
        return self.run_gate("site", self.site, *extra)

    # control
    def test_clean_site_passes(self):
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (0, set()))

    # a: unknown file kinds fail
    def test_binary_stl_passes(self):
        write(self.site, "posts/x/case.stl", binary_stl())
        rc, rules, d = self.site_gate()
        self.assertEqual((rc, rules), (0, set()))
        self.assertEqual(d["stats"]["binary_files"], 1)

    def test_unknown_binary_fails(self):
        write(self.site, "posts/x/model.blend", b"BLENDER\0\x01\x02" * 20)
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"unreadable-file"}))

    def test_zip_fails(self):
        p = os.path.join(self.site, "posts/x/files.zip")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("config.yaml", "static_ip: " + PRIV + "\n")
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"unreadable-file"}))

    def test_non_utf8_text_fails(self):
        write(self.site, "posts/x/bom.csv", "part;price\nWiderstand;0,10 \u20ac\n".encode("cp1252"))
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"unreadable-file"}))

    # b: file and directory names
    def test_private_ip_in_file_name(self):
        write(self.site, f"img/{PRIV}.txt", "nothing here")
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"private-ip (path)"}))

    def test_host_name_in_directory_name(self):
        write(self.site, f"posts/{HOST}-notes/index.html", "nothing here")
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"hostname (path)"}))

    def test_private_value_in_file_name(self):
        write(self.site, f"dl/{CANARY}.txt", "nothing here")
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"denylist (path)"}))

    def test_path_in_source_tree(self):
        repo = os.path.join(self.tmp.name, "repo")
        write(repo, f"content/{HOST}/index.md", "nothing here")
        g = ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(g + ["add", "-A"], check=True)
        subprocess.run(g + ["commit", "-qm", "t"], check=True)
        rc, rules, _ = self.run_gate("source", repo)
        self.assertEqual((rc, rules), (1, {"hostname (path)"}))

    # c: '-' written as '_' or a space
    def test_host_name_spellings(self):
        for spelled in (HOST.replace("-", "_"), HOST.replace("-", " "), "sensor." + HOST.replace("-", "_") + "_temp"):
            with self.subTest(spelled=spelled):
                write(self.site, "posts/x/index.html", f"<p>{spelled}</p>")
                rc, rules, _ = self.site_gate()
                self.assertEqual((rc, rules), (1, {"hostname"}))

    # d: public address blocks and cannot be allowlisted
    def test_public_ip_blocks_even_when_allowlisted(self):
        write(self.site, "posts/x/index.html", f"<p>reach me at {WAN}</p>")
        allow = os.path.join(self.tmp.name, "allow")
        write(allow, "x.txt", f"scope posts/**\npublic-ip {WAN}\n")
        rc, rules, d = self.site_gate("--allow-dir", allow)
        self.assertEqual((rc, rules), (1, {"public-ip"}))
        self.assertTrue(any("cannot be allowlisted" in w for w in d["warnings"]))

    # warning-level terms: device names, a name that is also an ordinary word
    def test_device_name_warns_only(self):
        write(self.site, "posts/x/index.html", f"<p>{DEVICE} and {DEVICE.lower().replace(' ', '_')}</p>")
        rc, rules, d = self.site_gate()
        self.assertEqual((rc, rules), (0, set()))
        self.assertEqual(sum("device-name" in w for w in d["warnings"]), 2)

    def test_warn_name_warns_and_fail_name_blocks(self):
        write(self.site, "posts/x/index.html", f"<p>{NAME_WARN}</p>")
        rc, rules, d = self.site_gate()
        self.assertEqual((rc, rules), (0, set()))
        self.assertTrue(any(w.startswith("name ") for w in d["warnings"]))
        write(self.site, "posts/x/index.html", f"<p>{NAME_FAIL}</p>")
        rc, rules, _ = self.site_gate()
        self.assertEqual((rc, rules), (1, {"name"}))


if __name__ == "__main__":
    unittest.main()
