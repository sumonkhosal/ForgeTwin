"""v0.29 conservative, discrete, non-certified robot proxy-screen regression tests."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.robot_studio_v028 import demo,validate_station,StationLibrary
from industrial_twin.robot_safety_v029 import (
    DEFAULT,validate_scene,segment_aabb_distance,segment_segment_distance,
    check_configuration,analyse_program,reach_cloud,target_clearance)
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

BOX={'name':'Contact fixture','min_m':[-.69,-.67,.51],'max_m':[-.56,-.53,.64]}

class GeometryDistanceTests(unittest.TestCase):
    def test_segment_crosses_thin_box_exact(self):
        self.assertEqual(segment_aabb_distance([0,0,0],[1,0,0],[.2329,-.001,-.001],[.2331,.001,.001]),0.)
    def test_segment_aabb_parallel_gap(self):
        self.assertAlmostEqual(segment_aabb_distance([0,0,0],[1,0,0],[.4,.8,-.1],[.5,2,.1]),.8)
    def test_aabb_corner_distance(self):
        self.assertAlmostEqual(segment_aabb_distance([0,0,0],[0,0,0],[1,1,1],[2,2,2]),math.sqrt(3))
    def test_aabb_end_reaches_boundary(self):
        self.assertAlmostEqual(segment_aabb_distance([0,0,0],[1,0,0],[1,.4,0],[2,.6,.1]),.4)
    def test_segment_segment_crossing(self):
        self.assertAlmostEqual(segment_segment_distance([0,0,0],[1,0,0],[.5,-1,0],[.5,1,0]),0.)
    def test_segment_segment_skew(self):
        self.assertAlmostEqual(segment_segment_distance([0,0,0],[1,0,0],[.5,-1,.35],[.5,1,.35]),.35)
    def test_segment_segment_degenerate(self):
        self.assertAlmostEqual(segment_segment_distance([0,0,0],[0,0,0],[1,0,0],[1,0,0]),1.)
    def test_segment_segment_parallel(self):
        self.assertAlmostEqual(segment_segment_distance([0,0,0],[2,0,0],[1,1,0],[4,1,0]),1.)

class SceneTests(unittest.TestCase):
    def test_default_scene_no_obstacles(self):
        scene=validate_scene({});self.assertEqual(scene['obstacles'],[]);self.assertTrue(scene['self_collision'])
    def test_fixture_overlap_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'obstacles':[{'min_m':[0,0,0],'max_m':[0,1,1]}]})
    def test_fixture_nan_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'obstacles':[{'min_m':[0,float('nan'),0],'max_m':[1,1,1]}]})
    def test_oversized_scene_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'obstacles':[BOX]*17})
    def test_false_boolean_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'self_collision':'yes'})
    def test_invalid_radius_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'link_radius_m':-.03})
    def test_invalid_margin_rejected(self):
        with self.assertRaises(ValueError):validate_scene({'safety_margin_m':float('inf')})
    def test_legacy_station_unmodified(self):
        self.assertNotIn('collision_scene',validate_station(demo()))
    def test_scene_station_validation_and_persistence(self):
        d=demo();d['collision_scene']={'obstacles':[BOX],'self_collision':False}
        with tempfile.TemporaryDirectory() as tmp:
            lib=StationLibrary(str(Path(tmp)/'db.sqlite3'))
            saved=lib.save({'name':'Station with fixtures','station':d})
            back=lib.get(saved['id'])
            self.assertEqual(back['station']['collision_scene']['obstacles'][0]['name'],'Contact fixture')
            self.assertFalse(back['station']['collision_scene']['self_collision'])

class ScreeningTests(unittest.TestCase):
    def test_6d_target_check_with_known_fixture(self):
        d=demo();d['collision_scene']={'obstacles':[BOX]}
        result=target_clearance({'station':d,'target_pose':d['instructions'][1]['target_pose']})
        self.assertTrue(result['ik']['reachable'])
        self.assertIsNotNone(result['clearance'])
        self.assertIn(result['status'],('CONTACT','MARGIN','CLEAR_PROXY'))
        self.assertFalse(result['hardware_output'])
    def test_6d_target_check_unreachable(self):
        d=demo()
        result=target_clearance({'station':d,'target_pose':{'translation_m':[4,4,4],'rpy_deg':[0,0,0]}})
        self.assertEqual(result['status'],'IK_INCOMPLETE')
        self.assertIsNone(result['clearance'])
    def test_no_fixture_still_unverified(self):
        result=analyse_program({'station':demo()})
        self.assertEqual(result['status'],'CLEAR_PROXY')
        self.assertFalse(result['hardware_output'])
        self.assertIn('not continuous',result['evidence_warning'])
        self.assertGreater(result['checked_poses'],0)
        self.assertGreater(result['minimum_clearance_mm'],0)
    def test_fixture_reports_contact(self):
        d=demo();d['collision_scene']={'obstacles':[BOX]}
        result=analyse_program({'station':d})
        self.assertEqual(result['status'],'CONTACT')
        self.assertLess(result['minimum_clearance_mm'],0)
        self.assertGreater(result['sampled_contact_poses'],0)
        self.assertTrue(any('Contact fixture'==p['target'] for event in result['events'] for p in event['pairs']))
    def test_margin_only_status(self):
        # Deliberately impose a huge warning margin around a fixture outside the robot.
        d=demo();d['collision_scene']={'obstacles':[{'name':'Near fixture','min_m':[-.89,-.65,.5],'max_m':[-.82,-.58,.64]}], 'safety_margin_m':.15}
        r=analyse_program({'station':d})
        self.assertIn(r['status'],('MARGIN','CONTACT'))
    def test_fine_step_not_fewer_samples(self):
        d=demo();d['collision_scene']={'max_step_rad':.015}
        a=analyse_program({'station':d});d['collision_scene']['max_step_rad']=.12
        b=analyse_program({'station':d})
        self.assertGreaterEqual(a['checked_poses'],b['checked_poses'])
    def test_incomplete_program_cannot_claim_clear(self):
        d=demo();d['instructions'][1]['target_pose']={'translation_m':[4,4,4],'rpy_deg':[0,0,0]}
        a=analyse_program({'station':d})
        self.assertEqual(a['status'],'INCOMPLETE')
        self.assertTrue(a['preview_errors'])
    def test_robot_base_frame_moves_obstacle_intersection(self):
        d=demo();d['collision_scene']={'obstacles':[BOX]}
        self.assertEqual(analyse_program({'station':d})['status'],'CONTACT')
        d['base_frame']['translation_m']=[1.,1.,1.]
        r=analyse_program({'station':d})
        self.assertEqual(r['sampled_contact_poses'],0)
    def test_floor_z_is_checked(self):
        d=demo();d['collision_scene']={'floor_z_m':.1,'self_collision':False}
        a=analyse_program({'station':d})
        self.assertEqual(a['status'],'CONTACT')
        self.assertTrue(any(e['pairs'][0]['target']=='Floor' for e in a['events']))
    def test_configuration_returns_pair_evidence(self):
        d=demo();r=check_configuration(d['start_joints_rad'],d['model'],d['base_frame'],d['tool_frame'],{'obstacles':[BOX]})
        self.assertIn(r['state'],('CLEAR_PROXY','MARGIN','CONTACT'))
        self.assertIn('minimum_clearance_mm',r)
    def test_unrequested_hardware_actions_absent(self):
        result=analyse_program({'station':demo()})
        self.assertNotIn('controller_command',result)
        self.assertNotIn('validated_machine_program',result)
    def test_reach_cloud_deterministic(self):
        request={'station':demo(),'samples':88}
        a=reach_cloud(request);b=reach_cloud(request)
        self.assertEqual(a,b)
        self.assertEqual(len(a['points']),88)
        self.assertFalse(a['hardware_output'])
    def test_reach_cloud_not_certified(self):
        r=reach_cloud({'station':demo(),'samples':32})
        self.assertIn('not',r['evidence_warning'].lower())
        self.assertEqual(r['samples'],r['proxy_clear_samples']+r['proxy_flagged_samples'])
        self.assertLessEqual(r['sampled_envelope_m']['min'][0],r['sampled_envelope_m']['max'][0])
    def test_reach_cloud_input_bounds(self):
        with self.assertRaises(ValueError):reach_cloud({'station':demo(),'samples':3000})

class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.runtime=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
        cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
        cls.url='http://127.0.0.1:'+str(cls.srv.server_port)
    @classmethod
    def tearDownClass(cls):cls.srv.shutdown();cls.srv.server_close();cls.runtime.close();cls.tmp.cleanup()
    def request(self,path,payload=None):
        data=None if payload is None else json.dumps(payload).encode()
        req=Request(self.url+path,data=data,headers={'Content-Type':'application/json'} if data else {})
        with urlopen(req,timeout=15) as r:return r.status,r.read()
    def test_robot_studio_page_and_assets(self):
        for path in ('/robot-studio','/robot_studio_v029.js','/robot_studio_v029.css'):
            status,body=self.request(path);self.assertEqual(status,200);self.assertGreater(len(body),5000)
        _,body=self.request('/robot-studio')
        self.assertIn(b'Check clearance',body)
    def test_collision_endpoint(self):
        d=demo();d['collision_scene']={'obstacles':[BOX]}
        status,body=self.request('/api/v1/robot-studio/collision',{'station':d})
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['status'],'CONTACT')
    def test_target_clearance_endpoint(self):
        d=demo();status,body=self.request('/api/v1/robot-studio/target-clearance',
                          {'station':d,'target_pose':d['instructions'][1]['target_pose']})
        self.assertEqual(status,200);self.assertTrue(json.loads(body)['ik']['reachable'])
    def test_cloud_endpoint(self):
        status,body=self.request('/api/v1/robot-studio/reach-cloud',{'station':demo(),'samples':40})
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['samples'],40)
    def test_bad_scene_400(self):
        with self.assertRaises(HTTPError) as response:
            self.request('/api/v1/robot-studio/collision',{'station':{**demo(),'collision_scene':{'link_radius_m':float('nan')}}})
        self.assertEqual(response.exception.code,400)
    def test_no_hardware_routes(self):
        with self.assertRaises(HTTPError) as response:self.request('/api/v1/robot-studio/execute',{'station':demo()})
        self.assertIn(response.exception.code,(400,404))
