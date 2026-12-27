"""Tests for the ForgeTwin Unified Single-Window Studio shell (/app)."""
import re
import tempfile
import threading
import unittest
from importlib import resources
from pathlib import Path
from urllib.request import urlopen

from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class UnifiedSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rt = Runtime(str(Path(cls.tmp.name) / "suite.sqlite3"), auto_start=False)
        cls.server = TwinHTTPServer(("127.0.0.1", 0), cls.rt, None)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(3)
        cls.rt.close()
        cls.tmp.cleanup()

    def get(self, path):
        with urlopen(self.base + path, timeout=5) as r:
            return r.status, dict(r.headers.items()), r.read()

    def test_suite_routes_and_headers(self):
        for route, mime, needle in [
            ("/app", "text/html", b"ForgeTwin Studio"),
            ("/studio", "text/html", b"ft-shell"),
            ("/suite.css", "text/css", b".ft-topbar"),
            ("/suite.js", "text/javascript", b"ForgeTwinUnifiedSuite"),
        ]:
            with self.subTest(route=route):
                status, headers, data = self.get(route)
                self.assertEqual(status, 200)
                self.assertIn(mime, headers.get("Content-Type", ""))
                self.assertIn(needle, data)
                self.assertEqual(headers.get("X-Frame-Options"), "SAMEORIGIN")
                self.assertIn("frame-ancestors 'self'", headers.get("Content-Security-Policy", ""))

    def test_all_suite_module_paths_serve_embedded_support(self):
        js = resources.files("industrial_twin").joinpath("static", "suite.js").read_text(encoding="utf-8")
        paths = sorted(set(re.findall(r"path:\s*'(/[^']*)'", js)))
        self.assertGreaterEqual(len(paths), 15)
        for p in paths:
            with self.subTest(path=p):
                status, headers, data = self.get(p)
                self.assertEqual(status, 200)
                self.assertIn("text/html", headers.get("Content-Type", ""))
                self.assertIn(b"/navigation_v050.js", data)
                self.assertIn(b"/navigation_v050.css", data)

    def test_embedded_mode_hooks_present(self):
        nav_js = resources.files("industrial_twin").joinpath("static", "navigation_v050.js").read_text(encoding="utf-8")
        nav_css = resources.files("industrial_twin").joinpath("static", "navigation_v050.css").read_text(encoding="utf-8")
        self.assertIn("ft-embedded", nav_js)
        self.assertIn("ft-navigate", nav_js)
        self.assertIn("ft-switch-tab", nav_js)
        self.assertIn("html.ft-embedded", nav_css)

    def test_no_external_urls_in_suite_assets(self):
        base = resources.files("industrial_twin").joinpath("static")
        for fn in ("suite.html", "suite.css", "suite.js", "navigation_v050.js", "navigation_v050.css"):
            txt = base.joinpath(fn).read_text(encoding="utf-8")
            self.assertNotIn("http://", txt)
            self.assertNotIn("https://", txt)


if __name__ == "__main__":
    unittest.main()
