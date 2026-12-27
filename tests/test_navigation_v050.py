"""The v0.50 navigator must preserve every prior module and expose a single safe project hub."""
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from importlib import resources

class NavigationTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  cls.rt=Runtime(str(Path(cls.tmp.name)/'navigation.sqlite3'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
  cls.thread.start()
  cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.thread.join(3)
  cls.rt.close();cls.tmp.cleanup()
 def get(self,path):
  with urlopen(self.base+path,timeout=5) as r:
   return r.status,r.headers.get('Content-Type'),r.read()
 def test_hub_and_navigation_assets(self):
  for route,needle in [('/home',b'PROJECT HUB'),('/navigation_v050.js',b'ForgeTwinNavigation'),('/navigation_v050.css',b'.ft50-rail'),('/home_v050.js',b'forgeTwinHomeInit'),('/home_v050.css',b'.hub-hero')]:
   with self.subTest(route=route):
    status,_,data=self.get(route);self.assertEqual(status,200);self.assertIn(needle,data)
  status,mime,data=self.get('/home_automotive.png')
  self.assertEqual(status,200);self.assertIn('image/png',mime);self.assertTrue(data.startswith(b'\x89PNG'))
 def test_all_workspaces_have_shared_navigator(self):
  for path in ['/','/workbench','/automotive','/fries','/world3d','/robot-workcell','/robot-validation','/gantry-optimizer','/external-axis-studio','/robot-manufacturing','/manufacturing','/analytics-studio','/engineering','/production-studio','/motion-studio','/heavy-robots','/oem-cobots']:
   with self.subTest(path=path):
    status,_,data=self.get(path)
    self.assertEqual(status,200)
    self.assertIn(b'/navigation_v050.js',data)
    self.assertIn(b'/navigation_v050.css',data)
    self.assertNotIn(b'/industrial-shell.js',data)
 def test_old_routes_still_work(self):
  for path in ['/api/v1/health','/api/v1/automotive','/api/v1/fries']:
   with self.subTest(path=path):
    status,mime,data=self.get(path);self.assertEqual(status,200);self.assertIn('application/json',mime);self.assertGreater(len(data),30)
 def test_source_does_not_request_external_dependencies(self):
  base=resources.files('industrial_twin').joinpath('static')
  for file in ('navigation_v050.js','home_v050.js','home_v050.html'):
   content=base.joinpath(file).read_text()
   self.assertNotIn('https://',content)
   self.assertNotIn('http://',content)

if __name__=='__main__':unittest.main()
