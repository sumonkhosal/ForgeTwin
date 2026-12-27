import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'http.db'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.port=cls.server.server_port
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3)
        cls.rt.close();cls.temp.cleanup()

    def req(self,path,method='GET',body=None,headers=None):
        url=f'http://127.0.0.1:{self.port}'+path
        data=json.dumps(body).encode() if body is not None else None
        h={'Content-Type':'application/json'} if data is not None else {}
        h.update(headers or {})
        request=Request(url,method=method,data=data,headers=h)
        with urlopen(request,timeout=5) as response:
            return response.status,response.headers.get('Content-Type'),response.read()

    def test_health(self):
        status,_,body=self.req('/api/v1/health')
        self.assertEqual(status,200);self.assertTrue(json.loads(body)['healthy'])
    def test_static(self):
        for path in ('/','/app.js','/app.css'):
            status,_,body=self.req(path)
            self.assertEqual(status,200);self.assertGreater(len(body),100)
    def test_state(self):
        _,_,body=self.req('/api/v1/state')
        state=json.loads(body)
        self.assertEqual(state['origin'],'SIMULATED')
    def test_step_and_replay(self):
        _,_,body=self.req('/api/v1/simulation/action','POST',{'action':'advance','steps':24})
        new=json.loads(body)
        self.assertGreaterEqual(new['virtual_time_s'],24)
        _,_,replay=self.req('/api/v1/replay?at_s=12')
        self.assertEqual(json.loads(replay)['state']['virtual_time_s'],12)
    def test_commission_tests(self):
        _,_,body=self.req('/api/v1/commissioning/tests')
        self.assertTrue(json.loads(body)['passed'])
    def test_hybrid(self):
        _,_,body=self.req('/api/v1/hybrid/compare?steps=180')
        self.assertGreater(json.loads(body)['model']['delivered'],0)
    def test_csv(self):
        _,typ,body=self.req('/api/v1/events.csv')
        self.assertIn('text/csv',typ);self.assertIn(b'event_type',body)
    def test_unknown_command_rejected(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/api/v1/simulation/action','POST',{'action':'physical_motor_start'})
        self.assertEqual(e.exception.code,400)
    def test_invalid_fault_rejected(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/api/v1/simulation/fault','POST',{'fault':'plc_emergency_stop','enabled':True})
        self.assertEqual(e.exception.code,400)
    def test_foreign_origin_denied(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/api/v1/simulation/action','POST',{'action':'reset'},headers={'Origin':'https://attacker.example'})
        self.assertEqual(e.exception.code,403)
    def test_host_header_denied(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/api/v1/health',headers={'Host':'evil.example'})
        self.assertEqual(e.exception.code,403)
    def test_not_found(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/unsupported')
        self.assertEqual(e.exception.code,404)
    def test_runs_listing(self):
        _,_,body=self.req('/api/v1/runs')
        self.assertTrue(json.loads(body)['runs'])
    def test_planner_route(self):
        _,_,body=self.req('/api/v1/planner/route?start=dock&end=output_buffer')
        self.assertEqual(json.loads(body)['length_m'],5.0)
    def test_token_protected_api(self):
        # Separate server using bearer token; static UI remains public, API is restricted.
        server=TwinHTTPServer(('127.0.0.1',0),self.rt,'x'*30)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f'http://127.0.0.1:{server.server_port}/api/v1/state'
        try:
            with self.assertRaises(HTTPError) as e:urlopen(url,timeout=5)
            self.assertEqual(e.exception.code,401)
            req=Request(url,headers={'Authorization':'Bearer '+'x'*30})
            with urlopen(req,timeout=5) as response:self.assertEqual(response.status,200)
        finally:
            server.shutdown();server.server_close();thread.join(timeout=3)

if __name__=='__main__':unittest.main()
