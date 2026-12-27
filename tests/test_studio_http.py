"""End-to-end JSON/HTTP integration tests for the Studio endpoints."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class StudioHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'http.db'),auto_start=False)
        cls.rt.action('advance', steps=95)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.base='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.rt.close()
        cls.temp.cleanup()
    def req(self,path,body=None):
        method='POST' if body is not None else 'GET'
        payload=json.dumps(body).encode() if body is not None else None
        request=Request(self.base+path,method=method,data=payload,headers={'Content-Type':'application/json'})
        with urlopen(request,timeout=8) as response:
            return json.loads(response.read()) if path != '/studio.js' else response.read()
    def test_scenario_catalog(self):
        self.assertEqual(len(self.req('/api/v1/scenarios')['presets']),5)
    def test_scenario_study(self):
        self.assertEqual(len(self.req('/api/v1/scenarios/study?horizon_s=120')['results']),5)
    def test_trends(self):
        result=self.req('/api/v1/analytics/trends?max_points=45')
        self.assertIn('points',result)
        self.assertEqual(result['origin'],'SIMULATED')
    def test_events_summary(self):
        self.assertIn('counts',self.req('/api/v1/analytics/events'))
    def test_part_trace(self):
        self.assertIn('part_id',self.req('/api/v1/trace/part?part_id=W00001'))
    def test_bad_part_rejected(self):
        with self.assertRaises(HTTPError) as caught:
            self.req('/api/v1/trace/part?part_id=INVALID')
        self.assertEqual(caught.exception.code,400)
    def test_report(self):
        report=self.req('/api/v1/report/run')
        self.assertTrue(report['inventory_conserved'])
        self.assertFalse(report['physical_evidence'])
    def test_invalid_scenario_does_not_reset(self):
        old=self.req('/api/v1/state')['run_id']
        with self.assertRaises(HTTPError):
            self.req('/api/v1/scenarios/apply',{'preset':'balanced','overrides':{'cnc_process_s':False}})
        self.assertEqual(old,self.req('/api/v1/state')['run_id'])
    def test_apply_scenario_creates_new_run(self):
        old=self.req('/api/v1/state')['run_id']
        new=self.req('/api/v1/scenarios/apply',{'preset':'limited_buffers'})
        self.assertNotEqual(old,new['run_id'])
        self.assertEqual(new['scenario']['input_capacity'],1)
    def test_speed_control(self):
        new=self.req('/api/v1/simulation/speed',{'interval_s':0.15})
        self.assertAlmostEqual(new['tick_interval'],0.15)
    def test_invalid_speed_rejected(self):
        with self.assertRaises(HTTPError) as e:
            self.req('/api/v1/simulation/speed',{'interval_s':-1})
        self.assertEqual(e.exception.code,400)
    def test_studio_js_available(self):
        self.assertGreater(len(self.req('/studio.js')),200)

if __name__=='__main__': unittest.main()
