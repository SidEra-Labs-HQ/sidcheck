"""Scan each version of the demo clinic and check SidCheck reports the right problem, and nothing on the good one.

Run:  python -m unittest discover tests
"""
import os
import socket
import subprocess
import sys
import threading
import time
import unittest

from sidcheck.scan import scan

HERE = os.path.dirname(os.path.abspath(__file__))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Demo:
    """The demo site, served from a thread in this process. stop() shuts it down."""

    def __init__(self, port):
        from http.server import ThreadingHTTPServer
        sys.path.insert(0, HERE)
        import demo_site
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), demo_site.H)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def start_demo(port):
    return Demo(port)


class DemoSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.server = start_demo(cls.port)
        cls.results = {v: scan(f"http://127.0.0.1:{cls.port}/{v}/", max_pages=6)
                       for v in ("works", "divbutton", "unlabeled", "overlay", "login")}

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def ids(self, variant, severity=None):
        return {f["id"] for f in self.results[variant]["findings"] if severity in (None, f["severity"])}

    def test_good_site_is_clean(self):
        r = self.results["works"]
        self.assertEqual(r["findings"], [])
        self.assertEqual(r["score"], 100)

    def test_div_button_blocks(self):
        self.assertIn("not-a-button", self.ids("divbutton", "blocker"))
        self.assertIn("can't be reached", self.results["divbutton"]["note"])

    def test_unlabeled_fields_warn(self):
        r = self.results["unlabeled"]
        self.assertEqual(self.ids("unlabeled"), {"no-label"})
        self.assertEqual(len(r["findings"]), 4)

    def test_cookie_wall_blocks(self):
        self.assertIn("overlay", self.ids("overlay", "blocker"))

    def test_sign_in_wall_blocks(self):
        self.assertIn("sign-in", self.ids("login", "blocker"))

    def test_dead_book_link_blocks(self):
        r = scan(f"http://127.0.0.1:{self.port}/broken/", max_pages=4)
        broken = [f for f in r["findings"] if f["id"] == "broken-link"]
        self.assertEqual(len(broken), 1)
        self.assertEqual(broken[0]["severity"], "blocker")
        self.assertNotIn("refused", {f["id"] for f in r["findings"]})

    def test_every_broken_version_scores_lower(self):
        for v in ("divbutton", "unlabeled", "overlay", "login"):
            self.assertLess(self.results[v]["score"], 100, v)


class Patterns(unittest.TestCase):
    """Real-site patterns that once caused false alarms."""

    def test_patterns(self):
        url = "file:///" + os.path.join(HERE, "patterns.html").replace("\\", "/")
        r = scan(url, max_pages=1)
        names = [e["name"] for e in r["pages"][0]["elements"]]
        # Links in closed sections are hidden, so they're neither listed nor reported as unnamed.
        self.assertNotIn("Driving licences and car tax", names)
        unnamed = [f for f in r["findings"] if f["id"] == "no-name"]
        self.assertEqual(len(unnamed), 1)          # only the real icon-only basket link
        self.assertIn("/basket", unnamed[0]["element"])
        # "Bookcase" isn't a booking action.
        self.assertEqual(r["actions"], [])
        sev = {f["id"]: f["severity"] for f in r["findings"]}
        # An invisible reCAPTCHA badge shows no puzzle, so it's only information.
        self.assertEqual(sev.get("captcha"), "info")
        # An FAQ question about booking is an accessibility warning, not a blocked Book button.
        self.assertEqual(sev.get("not-a-button"), "warning")
        self.assertEqual(r["score"], 90)    # two warnings: the icon-only link and the FAQ heading

    def test_more_patterns(self):
        url = "file:///" + os.path.join(HERE, "patterns2.html").replace("\\", "/")
        r = scan(url, max_pages=1)
        sev = {}
        for f in r["findings"]:
            sev.setdefault(f["id"], set()).add(f["severity"])
        # A fake "Book Online" next to a real booking link, and an accordion heading, are warnings, not blockers.
        self.assertEqual(sev.get("not-a-button"), {"warning"})
        # A CAPTCHA bound to the submit button is the invisible kind.
        self.assertEqual(sev.get("captcha"), {"info"})
        # A closed login dropdown isn't a sign-in wall.
        self.assertNotIn("sign-in", sev)
        self.assertFalse([f for f in r["findings"] if f["severity"] == "blocker"])


class Study(unittest.TestCase):
    def test_study(self):
        import json, tempfile
        from sidcheck.study import main as study
        port = free_port()
        server = start_demo(port)
        try:
            out = tempfile.mkdtemp()
            sites = os.path.join(out, "sites.csv")
            base = f"http://127.0.0.1:{port}"
            with open(sites, "w") as fh:
                fh.write("url,category\n")
                for v in ("works", "divbutton", "unlabeled", "overlay", "login"):
                    fh.write(f"{base}/{v}/,clinic\n")
                fh.write(f"{base}/blocked/,shop\n")
                fh.write(f"http://127.0.0.1:{free_port()}/,shop\n")      # nothing listening
            study([sites, "--out", out, "--pages", "4", "--delay", "0", "--workers", "3"])
            with open(os.path.join(out, "summary.json")) as fh:
                s = json.load(fh)
            self.assertEqual((s["listed"], s["scanned"], s["refused"], s["gone"], s["failed"]), (7, 5, 1, 1, 0))
            # divbutton, overlay and login block; blocked/ is turned away, which also counts
            self.assertEqual(s["with_blocker"], 4)
            self.assertEqual(s["findings"]["refused"]["sites"], 1)
            self.assertEqual(s["task_reached"], 4)
            with open(os.path.join(out, "summary.md"), encoding="utf-8") as fh:
                md = fh.read()
            self.assertNotIn("127.0.0.1", md)                                # the summary names no sites
            # A second run keeps finished sites instead of scanning them again.
            study([sites, "--out", out, "--pages", "4", "--delay", "0"])
        finally:
            server.stop()


class Cli(unittest.TestCase):
    """The command people actually run: exit codes and report files."""

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.server = start_demo(cls.port)

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "sidcheck", *args], capture_output=True, text=True,
                              encoding="utf-8", timeout=180)

    def test_fail_under_and_html(self):
        import tempfile
        html_file = os.path.join(tempfile.mkdtemp(), "r.html")
        base = f"http://127.0.0.1:{self.port}"
        bad = self.run_cli(f"{base}/overlay/", "--pages", "3", "--fail-under", "80", "--html", html_file)
        self.assertEqual(bad.returncode, 1, bad.stderr)
        with open(html_file, encoding="utf-8") as fh:
            self.assertIn("75/100", fh.read())
        good = self.run_cli(f"{base}/works/", "--pages", "3", "--fail-under", "80")
        self.assertEqual(good.returncode, 0, good.stderr)

    def test_site_that_wont_load(self):
        r = self.run_cli(f"http://127.0.0.1:{free_port()}/", "--pages", "2")
        self.assertEqual(r.returncode, 2)
        self.assertIn("couldn't load", r.stdout)
        self.assertNotIn("score", r.stdout.lower())

    def test_bad_arguments(self):
        self.assertEqual(self.run_cli("example.com", "--pages", "0").returncode, 2)


class Names(unittest.TestCase):
    def test_long_addresses_get_their_own_files(self):
        from sidcheck.study import slug
        a = "https://example.com/" + "x" * 100 + "/a"
        b = "https://example.com/" + "x" * 100 + "/b"
        self.assertNotEqual(slug(a), slug(b))


if __name__ == "__main__":
    unittest.main()
