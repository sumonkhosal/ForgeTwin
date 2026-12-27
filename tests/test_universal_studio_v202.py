"""HTTP and packaged-reference checks for the v2.02 Studio integration."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.universal_assets import unpack

class StudioBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.runtime = Runtime(str(Path(cls.tmp.name)/'test.sqlite3'), auto_start=False)
        cls.server = TwinHTTPServer(('127.0.0.1', 0), cls.runtime, None)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(3)
        cls.runtime.close(); cls.tmp.cleanup()
    def get(self,path):
        with urlopen(self.base+path,timeout=15) as r:
            return r.read()
    def post(self,path,project):
        data=json.dumps({'project':unpack(project)}).encode()
        with urlopen(Request(self.base+path,data=data,headers={'Content-Type':'application/json'}),timeout=45) as r:
            return json.load(r)
    def test_shell_has_builder_entry_and_route(self):
        shell=self.get('/app').decode(); js=self.get('/suite.js').decode()
        self.assertIn('data-go="builder/universal"',shell)
        self.assertIn("name: 'Project Builder'",js)
        self.assertIn("'/project-builder': 'builder/universal'",js)
        self.assertIn("path:'/project-builder'",js)
        self.assertIn("k === '/project-builder'",js)
    def test_embedded_builder_keeps_original_controls(self):
        html=self.get('/project-builder?embedded=1').decode()
        for value in ('id="open"','id="new"','id="run"','id="planMode"','id="perspectiveMode"','id="jobPlay"','id="pulseforge"','/navigation_v050.js'):
            self.assertIn(value,html)
        self.assertIn('project-builder',self.get('/navigation_v050.css').decode())
    def test_pulseforge_reference_and_simulation(self):
        p=json.loads(self.get('/api/v1/universal/reference?name=pulseforge'))
        self.assertEqual(len(p['plants']),7)
        self.assertEqual(len(p['routes']),8)
        self.assertTrue(self.post('/api/v1/universal/validate',p)['valid'])
        result=self.post('/api/v1/universal/run',p)
        self.assertEqual({k:result['summary'][k] for k in ('delivered','backlog','audit_errors')},{'delivered':646,'backlog':54,'audit_errors':0})
        self.assertFalse(result['event_log_truncated'])
if __name__=='__main__': unittest.main()
