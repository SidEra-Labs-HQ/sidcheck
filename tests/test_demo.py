"""Scan each version of the demo clinic and check SidCheck reports the right problem, and nothing on the good one.

Run:  python -m unittest discover tests
"""
import os
import socket
import subprocess
import sys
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


class DemoSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.server = subprocess.Popen([sys.executable, os.path.join(HERE, "demo_site.py"), str(cls.port)])
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", cls.port), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        cls.results = {v: scan(f"http://127.0.0.1:{cls.port}/{v}/", max_pages=6)
                       for v in ("works", "divbutton", "unlabeled", "overlay", "login")}

    @classmethod
    def tearDownClass(cls):
        cls.server.terminate()
        cls.server.wait()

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


if __name__ == "__main__":
    unittest.main()
