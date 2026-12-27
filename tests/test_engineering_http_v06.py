import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from urllib.request import urlopen,Request
from urllib.error import HTTPError
import unittest

from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class EngineeringHTTPV06(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
        cls.web=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.url='http://127.0.0.1:'+str(cls.web.server_port)
        cls.thread=threading.Thread(target=cls.web.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.web.shutdown();cls.web.server_close();cls.rt.close();cls.temp.cleanup()
    def _get(self,path):
        with urlopen(self.url+path,timeout=5) as f:return f.status,f.read(),f.headers.get('Content-Type')
    def test_engineering_static(self):
        code,payload,content=self._get('/engineering')
        self.assertEqual(code,200)
        self.assertIn(b'Engineering Laboratory',payload)
    def test_js_static(self):
        code,payload,content=self._get('/engineering.js')
        self.assertEqual(code,200)
        self.assertIn(b'run engineering study',payload.lower())
    def test_css_static(self):
        code,payload,content=self._get('/engineering.css')
        self.assertEqual(code,200)
        self.assertIn(b'.kpis',payload)
    def test_summary(self):
        _,payload,_=self._get('/api/v1/engineering/summary')
        j=json.loads(payload);self.assertEqual(j['origin'],'SIMULATED')
        self.assertIn('staffing',j)
    def test_discrete(self):
        _,payload,_=self._get('/api/v1/engineering/discrete?hours=1&batch_kg=100')
        j=json.loads(payload);self.assertAlmostEqual(j['mass_balance_residual_kg'],0,places=5)
    def test_staff(self):
        _,payload,_=self._get('/api/v1/engineering/staffing?demand=1.2')
        self.assertIn(b'workers_required_on_process',payload)
    def test_thermal(self):
        _,payload,_=self._get('/api/v1/engineering/thermal?stage=fryer')
        self.assertGreater(len(json.loads(payload)['samples']),50)
    def test_thermal_bad(self):
        with self.assertRaises(HTTPError) as ctx:self._get('/api/v1/engineering/thermal?stage=INVALID')
        self.assertEqual(ctx.exception.code,400)
    def test_fleet(self):
        _,payload,_=self._get('/api/v1/engineering/fleet')
        self.assertEqual(len(json.loads(payload)['plans']),2)
    def test_catalog(self):
        _,payload,_=self._get('/api/v1/engineering/catalog')
        self.assertIn('cobot',json.loads(payload)['equipment'])

class ImportAndExport(unittest.TestCase):
    def _tool(self,name):
        path=Path(__file__).resolve().parents[1]/'tools'/(name+'.py')
        spec=importlib.util.spec_from_file_location(name,path)
        obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
        return obj
    def test_glb_valid(self):
        tool=self._tool('install_authorized_asset')
        path=Path(__file__).resolve().parents[1]/'godot_factory/assets/models/cnc.glb'
        self.assertGreater(tool.parse_glb(path)['meshes'],3)
    def test_glb_rejects_invalid(self):
        tool=self._tool('install_authorized_asset')
        with TemporaryDirectory() as t:
            f=Path(t)/'bad.glb';f.write_bytes(b'garbage')
            with self.assertRaises(ValueError):tool.parse_glb(f)
    def test_license_provenance(self):
        tool=self._tool('install_authorized_asset')
        with TemporaryDirectory() as t:
            tool.DEST=Path(t)/'assets'
            path=Path(__file__).resolve().parents[1]/'godot_factory/assets/models/cnc.glb'
            result=tool.install(path,'licensed_cnc_test','MIT (original demo)',
               'ForgeTwin synthetic asset library','Source authored for this package; no third-party geometry')
            self.assertTrue(Path(result['path']).exists())
            with self.assertRaises(FileExistsError):tool.install(path,'licensed_cnc_test',
                'MIT (original demo)','ForgeTwin synthetic asset library','Permission explicitly documented')
    def test_exported_godot_profile(self):
        tool=self._tool('export_to_godot')
        with TemporaryDirectory() as t:
            d=tool.export(Path(t)/'plant.sqlite3',Path(t)/'profile.json')
            self.assertEqual(len(d['stages']),18)
            self.assertEqual(len(d['fleet_paths_world']),2)
            self.assertTrue((Path(t)/'profile.json').exists())

if __name__=='__main__':unittest.main()
