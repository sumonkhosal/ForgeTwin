"""Release acceptance: common theme delivery and original workspace contracts."""
import re
import tempfile
import threading
import unittest
from importlib.resources import files
from pathlib import Path
from urllib.request import urlopen

from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class IndustrialThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.static = files('industrial_twin').joinpath('static')
        cls.tmp = tempfile.TemporaryDirectory()
        cls.runtime = Runtime(str(Path(cls.tmp.name)/'theme.sqlite3'), auto_start=False)
        cls.server = TwinHTTPServer(('127.0.0.1', 0), cls.runtime, None)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = 'http://127.0.0.1:'+str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(3)
        cls.runtime.close(); cls.tmp.cleanup()

    def get(self, path):
        with urlopen(self.base+path, timeout=10) as r:
            return r.headers, r.read().decode()

    def test_design_tokens_delivered(self):
        headers, theme = self.get('/industrial_theme_v066.css')
        self.assertIn('text/css', headers['Content-Type'])
        for key, value in {'canvas':'#E9EDF1','panel':'#F5F6F8','elevated':'#FFFFFF','line':'#BCC5CF','text':'#202B36','muted':'#526171','accent':'#2563B8','ok':'#087B52','warn':'#A65B08','danger':'#B42328','cyan':'#007D92','orange':'#B94E0C'}.items():
            with self.subTest(token=key): self.assertRegex(theme, rf'--ft-{key}\s*:\s*{value}\b')
        self.assertIn('tabular-nums',theme)

    def test_all_pages_use_theme_and_interaction(self):
        pages=[f for f in self.static.iterdir() if f.name.endswith('.html')]
        self.assertGreaterEqual(len(pages),25)
        for p in pages:
            with self.subTest(page=p.name):
                h=p.read_text(encoding='utf8')
                self.assertIn('/industrial_theme_v066.css',h)
                self.assertIn('/industrial_interaction_v066.js',h)
                self.assertEqual(h.count('/industrial_theme_v066.css'),1)
                self.assertNotRegex(h,r'(?i)name="color-scheme"\s+content="dark"')

    def test_routes_deliver_common_theme(self):
        _, script=self.get('/suite.js')
        paths=set(re.findall(r"path:\s*'(/[^']*)'",script))|{'/app','/multiplant','/home'}
        for path in paths:
            with self.subTest(path=path):
                headers,html=self.get(path)
                self.assertIn('/industrial_theme_v066.css',html)
                self.assertIn('/industrial_interaction_v066.js',html)
                self.assertIn('no-store',headers['Cache-Control'])

    def test_no_unresolved_shared_tokens(self):
        theme=self.static.joinpath('industrial_theme_v066.css').read_text()
        defined=set(re.findall(r'(--ft-[\w-]+)\s*:',theme))
        for p in self.static.iterdir():
            if p.name.endswith('.css'):
                with self.subTest(stylesheet=p.name):
                    used=set(re.findall(r'var\((--ft-[\w-]+)',p.read_text()))
                    self.assertFalse(used-defined,used-defined)

    def test_network_route_and_clock_scope(self):
        _, shell=self.get('/suite.js'); _, network=self.get('/multiplant_v065.js'); _, html=self.get('/multiplant')
        self.assertIn('network/classic1600',shell)
        self.assertIn("networkCommand('toggle')",shell)
        self.assertIn("networkCommand('step')",shell)
        self.assertIn("event.source!==warmFrames.get(networkPath())?.iframe?.contentWindow",shell)
        self.assertIn('e.source!==window.parent',network)
        self.assertIn('ft-network-clock',network)
        for id_ in ('eventDock','eventTable','inspect3D','play','clock','seed','cycleFactor','routeFactor','addOutage','quality_fail_pct'):
            self.assertEqual(html.count('id="'+id_+'"'),1)
        self.assertIn('selected time',html)

    def test_shared_controls_are_local_only(self):
        headers,js=self.get('/industrial_interaction_v066.js')
        self.assertIn('text/javascript',headers['Content-Type'])
        self.assertIn('MutationObserver',js)
        self.assertIn('ft-numeric',js)
        self.assertNotIn('fetch(',js)
        self.assertNotIn('WebSocket',js)

if __name__=='__main__': unittest.main()
