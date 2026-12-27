"""v0.35 robot validation evidence, conservatism and route regression tests."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.robot_studio_v028 import demo
from industrial_twin.robot_validation_v035 import SCHEMA, validate_program
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

FIXTURE={'name':'Teaching fixture','min_m':[-.85,-.75,-.08],'max_m':[.25,.3,.6]}


class ValidationEngine(unittest.TestCase):
    def test_no_scene_is_not_machine_clearance_approval(self):
        r=validate_program({'station':demo()})
        self.assertEqual(r['status'],'REVIEW_REQUIRED')
        self.assertEqual(r['scene_completeness'],'INCOMPLETE')
        self.assertTrue(any(e['code']=='SCENE_NO_FIXTURES' for e in r['events']))
        self.assertTrue(any(e['code']=='SCENE_NO_FLOOR' for e in r['events']))
        self.assertFalse(r['controller_validated'])
        self.assertFalse(r['hardware_output'])
        self.assertFalse(r['physical_approval'])
    def test_deliberate_collision_is_blocking(self):
        st=demo();st['collision_scene']={'obstacles':[FIXTURE],'floor_z_m':-.45}
        r=validate_program({'station':st})
        self.assertEqual(r['status'],'ISSUES_FOUND')
        self.assertGreater(r['summary']['contact_samples'],0)
        self.assertLess(r['summary']['min_clearance_mm'],0)
        self.assertTrue(any(e['code']=='PROXY_CONTACT' and e['instruction_index']>=-1 for e in r['events']))
    def test_complete_scene_is_still_not_certified(self):
        st=demo();st['collision_scene']={'obstacles':[{'name':'Far fixture','min_m':[2,2,0],'max_m':[2.3,2.2,.4]}], 'floor_z_m':-.45}
        r=validate_program({'station':st})
        self.assertEqual(r['status'],'REVIEW_REQUIRED')
        self.assertEqual(r['scene_completeness'],'DECLARED_ONLY')
        self.assertEqual(r['summary']['contact_samples'],0)
        self.assertIn('Continuous collision checking between sampled poses',r['unverified'])
    def test_schema_timing_trace_consistency(self):
        r=validate_program({'station':demo()})
        self.assertEqual(r['schema_version'],SCHEMA)
        self.assertEqual(len(r['instructions']),4)
        self.assertEqual(r['summary']['instructions'],4)
        self.assertEqual(r['summary']['trajectory_samples'],len(r['trajectory']))
        self.assertAlmostEqual(r['trajectory'][-1]['t_s'],r['summary']['reference_duration_s'],places=3)
        self.assertEqual(r['summary']['previewed_instructions'],4)
    def test_instruction_event_belongs_to_instruction(self):
        st=demo();st['collision_scene']={'obstacles':[FIXTURE]}
        r=validate_program({'station':st})
        for o in r['instructions']:
            self.assertEqual(o['issue_count'],sum(x['instruction_index']==o['index'] for x in r['events']))
    def test_digest_deterministic_and_changes_with_targets(self):
        a=demo();b=demo();first=validate_program({'station':a});second=validate_program({'station':b})
        self.assertEqual(first['station_sha256'],second['station_sha256'])
        b['instructions'][2]['seconds']=.9
        changed=validate_program({'station':b})
        self.assertNotEqual(first['station_sha256'],changed['station_sha256'])
    def test_diagnostic_stride_boundaries(self):
        for bad in [False,0,-1,21,'3',1.2]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):validate_program({'station':demo(),'diagnostic_stride':bad})
        self.assertEqual(validate_program({'station':demo(),'diagnostic_stride':1})['summary']['instructions'],4)
    def test_missing_station_rejected(self):
        for bad in [None,{},[],{'station':[]},{'station':None}]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):validate_program(bad)
    def test_outside_joint_limits_rejected(self):
        st=demo();st['instructions'][0]['target_joints_rad'][0]=100
        with self.assertRaises(ValueError):validate_program({'station':st})
    def test_invalid_fixture_rejected(self):
        st=demo();st['collision_scene']={'obstacles':[{'name':'bad','min_m':[.5,.3,.2],'max_m':[.1,.4,.6]}]}
        with self.assertRaises(ValueError):validate_program({'station':st})
    def test_incomplete_motion_not_reported_as_complete(self):
        st=demo();st['instructions'][1]['target_pose']['translation_m']=[3.5,3.5,3.5]
        r=validate_program({'station':st})
        self.assertEqual(r['status'],'ISSUES_FOUND')
        self.assertFalse(r['program_complete'])
        self.assertEqual(r['instructions'][2]['status'],'NOT_EVALUATED')
        self.assertTrue(any(e['code']=='INCOMPLETE_PROGRAM' for e in r['events']))
    def test_dwell_motion_contributes_time(self):
        st=demo();a=validate_program({'station':st})['summary']['reference_duration_s'];st['instructions'][2]['seconds']+=1
        b=validate_program({'station':st})['summary']['reference_duration_s']
        self.assertAlmostEqual(b-a,1.0,places=2)
    def test_no_nan_in_json(self):
        text=json.dumps(validate_program({'station':demo()}),allow_nan=False)
        self.assertIn('physical_approval',text)
    def test_three_reference_robots(self):
        for model in ('ur5e','ur10e','ur16e'):
            with self.subTest(model=model):
                r=validate_program({'station':demo(model)})
                self.assertEqual(r['robot_model'],model)
                self.assertGreater(r['summary']['trajectory_samples'],5)
    def test_flagged_contact_preserves_timestamp(self):
        st=demo();st['collision_scene']={'obstacles':[FIXTURE]}
        r=validate_program({'station':st});contact=next(x for x in r['events'] if x['code']=='PROXY_CONTACT')
        self.assertGreaterEqual(contact['time_s'],0)
        self.assertLessEqual(contact['time_s'],r['summary']['reference_duration_s'])
        self.assertIn('pair',contact)
    def test_scene_fingerprint_sensitive_to_geometry(self):
        st=demo();st['collision_scene']={'obstacles':[FIXTURE]};h=validate_program({'station':st})['station_sha256']
        st['collision_scene']['obstacles'][0]['max_m'][0]+=.1
        self.assertNotEqual(h,validate_program({'station':st})['station_sha256'])
    def test_summary_is_simulation_only(self):
        r=validate_program({'station':demo()})
        self.assertNotIn('robot_program',r)
        self.assertNotIn('gcode',r)
        self.assertIn('not authorize robot motion',r['notice'])


class ValidationHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'store.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.runtime.close();cls.tmp.cleanup()
    def fetch(self,path,obj=None):
        raw=None if obj is None else json.dumps(obj).encode()
        req=Request(self.url+path,data=raw,headers={'Content-Type':'application/json'} if raw else {})
        with urlopen(req,timeout=15) as r:return r.status,r.read()
    def test_new_page_and_assets(self):
        for path in ['/robot-validation','/robot-studio-v035','/robot_validation_v035.js','/robot_validation_v035.css']:
            status,body=self.fetch(path)
            self.assertEqual(status,200)
            self.assertGreater(len(body),500)
        self.assertIn(b'STATION EXPLORER',self.fetch('/robot-validation')[1])
    def test_existing_robot_programming_route_preserved(self):
        status,html=self.fetch('/robot-studio')
        self.assertEqual(status,200)
        self.assertIn(b'robot_studio_v030.js',html)
        self.assertIn(b'/robot-validation',html)
    def test_validate_http(self):
        status,data=self.fetch('/api/v1/robot-studio/validate',{'station':demo()})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)['schema_version'],SCHEMA)
    def test_invalid_json_request_returns_400(self):
        with self.assertRaises(HTTPError) as e:self.fetch('/api/v1/robot-studio/validate',{'station':{}})
        self.assertEqual(e.exception.code,400)
    def test_machine_execution_still_missing(self):
        with self.assertRaises(HTTPError) as e:self.fetch('/api/v1/robot-studio/execute',{'station':demo()})
        self.assertIn(e.exception.code,(400,404))

if __name__=='__main__':unittest.main()
