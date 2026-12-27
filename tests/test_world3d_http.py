import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class WorldHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'world.db'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.server_thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.server_thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.server_thread.join(timeout=3)
        cls.runtime.close();cls.tmp.cleanup()
    def req(self,path,body=None):
        data=json.dumps(body).encode() if body is not None else None
        r=Request(self.base+path,data=data,headers={'Content-Type':'application/json'} if data else {},method='POST' if data else 'GET')
        with urlopen(r,timeout=4) as res:return res.status,res.read()
    def test_static_3d_workspace(self):
        for path,token in [('/world3d',b'glscene'),('/world3d.js',b'WebGL'),('/world3d.css',b'.viewport')]:
            status,body=self.req(path)
            self.assertEqual(status,200);self.assertIn(token,body)
    def test_get_default_world(self):
        _,content=self.req('/api/v1/world3d')
        d=json.loads(content)
        self.assertEqual(len(d['assets']),10)
        self.assertEqual(d['hall']['width_m'],24)
    def test_route_and_ik_endpoints(self):
        _,content=self.req('/api/v1/world3d/route?from=dock&to=packout')
        self.assertTrue(json.loads(content)['waypoints'])
        _,content=self.req('/api/v1/world3d/robot/solve',{'target':[1.25,.95,-.25]})
        self.assertLess(json.loads(content)['selected']['position_error_m'],1e-4)
    def test_unsaved_route_validation(self):
        _,content=self.req('/api/v1/world3d')
        assets=json.loads(content)['assets']
        _,content=self.req('/api/v1/world3d/route',{'assets':assets,'from':'dock','to':'packout'})
        self.assertTrue(json.loads(content)['waypoints'])
    def test_invalid_route_input(self):
        with self.assertRaises(HTTPError) as err:self.req('/api/v1/world3d/route',{'from':'dock','to':'unsafe_motor_output'})
        self.assertEqual(err.exception.code,400)
    def test_revision_checks_and_save(self):
        _,content=self.req('/api/v1/world3d')
        current=json.loads(content);assets=current['assets']
        assets[0]['x']=3.4
        _,content=self.req('/api/v1/world3d/save',{'assets':assets,'expected_revision':current['revision']})
        updated=json.loads(content)
        self.assertEqual(updated['revision'],current['revision']+1)
        with self.assertRaises(HTTPError) as err:self.req('/api/v1/world3d/save',{'assets':assets,'expected_revision':current['revision']})
        self.assertEqual(err.exception.code,400)
    def test_camera_privacy_http(self):
        _,body=self.req('/api/v1/world3d');scene=json.loads(body)
        cam=next(a for a in scene['assets'] if a['type']=='camera')
        cam['params']['privacy_mode']=False
        with self.assertRaises(HTTPError) as err:self.req('/api/v1/world3d/save',{'assets':scene['assets'],'expected_revision':scene['revision']})
        self.assertEqual(err.exception.code,400)
    def test_cannot_start_physical_machines(self):
        with self.assertRaises(HTTPError) as err:self.req('/api/v1/world3d/robot/solve',{'target':[float('nan'),1,0]})
        self.assertEqual(err.exception.code,400)
    def test_legacy_still_available(self):
        _,body=self.req('/')
        self.assertIn(b'Production Overview',body)

if __name__=='__main__':unittest.main()
