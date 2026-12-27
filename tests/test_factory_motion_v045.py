"""v0.45 factory clock / robot-axis bridge acceptance tests (all simulated)."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.factory_motion_v045 import SCHEMA, compile_factory_motion, demo, demo_with_axis
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class FactoryMotionCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=demo();cls.result=compile_factory_motion(cls.base)
        cls.axis=demo_with_axis();cls.axis_result=compile_factory_motion(cls.axis)

    def test_single_program_replay(self):
        r=self.result
        self.assertEqual(r['schema_version'],SCHEMA)
        self.assertEqual(len(r['tracks']),1)
        self.assertEqual(r['tracks'][0]['kind'],'robot')
        self.assertGreater(len(r['tracks'][0]['samples']),2)
    def test_global_timestamps_monotonic(self):
        for track in self.axis_result['tracks']:
            times=[p['t_s'] for p in track['samples']]
            self.assertEqual(sorted(times),times)
            self.assertAlmostEqual(times[0],track['start_s'])
            self.assertAlmostEqual(times[-1],track['end_s'],places=4)
    def test_immutable_source(self):
        raw=copy.deepcopy(self.base)
        compile_factory_motion(raw)
        self.assertEqual(raw,self.base)
    def test_schedule_holds_after_program(self):
        tr=self.result['tracks'][0]
        self.assertLess(tr['end_s'],tr['task_end_s'])
        self.assertAlmostEqual(self.result['duration_s'],self.result['tasks'][0]['end_s'])
    def test_generated_tasks_when_absent(self):
        raw=copy.deepcopy(self.base)
        raw['station']['tasks']=[];raw['task_programs']={}
        r=compile_factory_motion(raw)
        self.assertEqual(r['tracks'][0]['id'],'fm_main_a')
        self.assertAlmostEqual(r['duration_s'],r['tracks'][0]['end_s'])
    def test_axis_study_includes_moving_base(self):
        r=self.axis_result
        axis=next(t for t in r['tracks'] if t['kind']=='external_axis')
        self.assertEqual(axis['start_s'],3.)
        self.assertEqual(len(axis['samples'][0]['external_axes_m']),3)
        self.assertAlmostEqual(axis['samples'][0]['base_m'][0],1.8)
        self.assertGreater(len({tuple(round(v,4) for v in x['base_m']) for x in axis['samples']}),2)
    def test_does_not_claim_approval(self):
        r=self.axis_result
        self.assertFalse(r['machine_approved'])
        self.assertFalse(r['hardware_output'])
        self.assertFalse(r['simultaneous_robot_collision_checked'])
        self.assertTrue(any('inter-robot' in w for w in r['warnings']))
    def test_source_hash_deterministic(self):
        self.assertEqual(self.result['source_sha256'],compile_factory_motion(self.base)['source_sha256'])
    def test_fixture_proxies(self):
        self.assertGreaterEqual(len(self.result['scene_proxies']),2)
    def test_reject_mismatched_task_program(self):
        raw=copy.deepcopy(self.axis);raw['task_programs']['task_a']='missing'
        with self.assertRaisesRegex(ValueError,'Unknown'):compile_factory_motion(raw)
    def test_reject_nonfinite_origin(self):
        raw=copy.deepcopy(self.base);raw['factory_origin_m']=[0,float('nan'),0]
        with self.assertRaisesRegex(ValueError,'coordinate'):compile_factory_motion(raw)
    def test_reject_unaligned_axis_model(self):
        raw=copy.deepcopy(self.axis);raw['axis_studies'][0]['study']['station']['model']='ur5e'
        with self.assertRaisesRegex(ValueError,'model differs'):compile_factory_motion(raw)
    def test_reject_axis_with_rotated_mount(self):
        raw=copy.deepcopy(self.axis);next(x for x in raw['station']['nodes'] if x['id']=='robot_2')['pose']['rpy_deg']=[0,0,20]
        with self.assertRaisesRegex(ValueError,'mounting rotation'):compile_factory_motion(raw)
    def test_reject_simultaneous_same_robot_studies(self):
        raw=copy.deepcopy(self.axis);raw['axis_studies'][0]['robot_id']='robot_1';raw['axis_studies'][0]['start_s']=0.
        with self.assertRaisesRegex(ValueError,'overlaps'):compile_factory_motion(raw)
    def test_reject_unmapped_unsafe_payload(self):
        for value in [[],False,{'station':{}},'stuff']:
            with self.subTest(value=value),self.assertRaises(ValueError):compile_factory_motion(value)
    def test_limit_external_sources(self):
        raw=copy.deepcopy(self.axis);raw['axis_studies']=raw['axis_studies']*4
        with self.assertRaisesRegex(ValueError,'three'):compile_factory_motion(raw)


class FactoryMotionHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.tmp.name)/'motion.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=4)
        cls.rt.close();cls.tmp.cleanup()
    def query(self,path,payload=None):
        content=json.dumps(payload).encode() if payload is not None else None
        req=Request(self.url+path,data=content,method='POST' if payload is not None else 'GET',headers={'Content-Type':'application/json'} if content else {})
        with urlopen(req,timeout=120) as res:return res.status,res.read(),res.headers.get('Content-Type')
    def test_demo_and_compile_http(self):
        status,data,_=self.query('/api/v1/factory-motion/demo')
        self.assertEqual(status,200)
        source=json.loads(data)
        status,data,mime=self.query('/api/v1/factory-motion/compile',source)
        self.assertEqual(status,200)
        self.assertTrue(mime.startswith('application/json'))
        result=json.loads(data)
        self.assertEqual(result['schema_version'],SCHEMA)
        self.assertEqual(len(result['tracks']),2)
    def test_invalid_http(self):
        with self.assertRaises(HTTPError) as err:self.query('/api/v1/factory-motion/compile',{'station':{'unknown':'hello'}})
        self.assertEqual(err.exception.code,400)
    def test_factory_ui_contains_controls(self):
        status,html,_=self.query('/world3d')
        self.assertEqual(status,200)
        self.assertIn(b'fmSeek',html)
        self.assertIn(b'fmLoadDemo',html)
        status,js,_=self.query('/world3d.js')
        self.assertIn(b'drawFactoryMotion',js)
        self.assertIn(b'/api/v1/factory-motion/compile',js)
        status,js,_=self.query('/robot_workcell_v044.js')
        self.assertIn(b'forgetwin-v045-motion-handoff',js)


if __name__=='__main__':unittest.main()
