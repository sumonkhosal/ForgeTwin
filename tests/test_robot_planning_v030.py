"""v0.30 path planning must stay deterministic, conservative, simulation-only."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.robot_studio_v028 import demo, preview
from industrial_twin.robot_safety_v029 import analyse_program
from industrial_twin.robot_planning_v030 import (
    _axis_profile, _singular_values_6, _route_screen, analyse_diagnostics,
    singularity_indicator, plan_movej, commit_movej)
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

BLOCKING_FIXTURE = {'name':'Thin fixture on joint sweep',
                    'min_m':[-.656,-.514,.570],'max_m':[-.645,-.503,.580]}
ENDPOINT_FIXTURE = {'name':'Fixture on target',
                    'min_m':[-.69,-.67,.51],'max_m':[-.56,-.53,.64]}

def blocked_station():
    st=demo()
    st['collision_scene']={'obstacles':[copy.deepcopy(BLOCKING_FIXTURE)]}
    return st

class SingularitiesAndTiming(unittest.TestCase):
    def test_identity_singular_values(self):
        matrix=[[float(i==j) for j in range(6)] for i in range(6)]
        self.assertEqual(_singular_values_6(matrix), [1.]*6)
    def test_rank_deficient_matrix_singular_values(self):
        matrix=[[float(i==j) for j in range(6)] for i in range(6)]
        matrix[5]=[0.]*6
        v=_singular_values_6(matrix)
        self.assertAlmostEqual(v[-1],0.)
        self.assertAlmostEqual(v[0],1.)
    def test_wrist_singularity_sampled_flag(self):
        q=[.2,-1.1,1.,-.35,0.,.5]
        r=singularity_indicator(q,'ur10e')
        self.assertEqual(r['flag'],'NEAR_SINGULAR_PROXY')
        self.assertLess(r['smallest_scaled_singular_value'],.004)
    def test_diagnostics_deterministic(self):
        st=demo()
        a=analyse_diagnostics({'station':st,'stride':2})
        self.assertEqual(a,analyse_diagnostics({'station':st,'stride':2}))
        self.assertEqual(a['status'],'PREVIEWED')
        self.assertEqual(a['time_comparison']['original_preview_s'],preview(st)['duration_s'])
        self.assertFalse(a['hardware_output'])
        self.assertGreater(a['sampled_jacobians'],5)
        self.assertEqual(len(a['operations']),4)
    def test_diagnostic_bounds(self):
        with self.assertRaises(ValueError):analyse_diagnostics({'station':demo(),'stride':0})
        with self.assertRaises(ValueError):analyse_diagnostics({'station':demo(),'stride':float('nan')})
    def test_missing_input_rejected(self):
        with self.assertRaises(ValueError):analyse_diagnostics({})
    def test_profile_triangular(self):
        r=_axis_profile(.1,.8,1.5)
        self.assertEqual(r['type'],'TRIANGULAR')
        self.assertAlmostEqual(r['duration_s'],2*math.sqrt(.1/1.5))
    def test_profile_trapezoidal(self):
        r=_axis_profile(1.5,.8,1.5)
        self.assertEqual(r['type'],'TRAPEZOIDAL')
        self.assertGreater(r['cruise_s'],0)
        self.assertGreater(r['duration_s'],r['accel_s']*2)
    def test_preview_incomplete_diagnostics_not_clear(self):
        st=demo();st['instructions'][1]['target_pose']['translation_m']=[4,4,4]
        d=analyse_diagnostics({'station':st})
        self.assertEqual(d['status'],'INCOMPLETE')
        self.assertTrue(d['preview_errors'])

class MoveJPlanning(unittest.TestCase):
    def test_demo_has_blocked_direct_but_clear_endpoints(self):
        st=blocked_station()
        r=plan_movej({'station':st,'instruction_index':0,'iterations':80,'tries':1})
        self.assertEqual(r['direct_proxy_status'],'CONTACT')
        self.assertEqual(r['start_proxy_status'],'CLEAR_PROXY')
        self.assertEqual(r['goal_proxy_status'],'CLEAR_PROXY')
        self.assertEqual(r['status'],'CANDIDATES')
        self.assertTrue(r['candidate_routes'])
    def test_deterministic_detour_reduces_modeled_contact(self):
        st=blocked_station()
        request={'station':st,'instruction_index':0,'iterations':80,'tries':1,'seed':17}
        r=plan_movej(request)
        self.assertEqual(r,plan_movej(request))
        candidate=r['candidate_routes'][0]
        self.assertEqual(candidate['status'],'PROXY_CLEAR_SAMPLED')
        self.assertGreaterEqual(len(candidate['waypoints_joints_rad']),3)
        self.assertGreater(candidate['minimum_clearance_mm'],9)
        self.assertEqual(candidate['additional_instructions'],len(candidate['waypoints_joints_rad'])-2)
    def test_commit_detour_is_previewable(self):
        st=blocked_station(); original=copy.deepcopy(st)
        r=plan_movej({'station':st,'instruction_index':0,'iterations':80,'tries':1})
        result=commit_movej({'station':st,'instruction_index':0,
                             'waypoints_joints_rad':r['candidate_routes'][0]['waypoints_joints_rad']})
        self.assertEqual(result['status'],'PREVIEWED')
        self.assertGreater(result['added_operations'],0)
        self.assertEqual(st,original) # must not mutate current station
        collision=analyse_program({'station':result['station']})
        self.assertTrue(all(ev['instruction_index']>1 for ev in collision['events']))
        # Remaining program may still intersect fixture, especially its return MoveJ.
        self.assertEqual(collision['status'],'CONTACT')
    def test_original_program_contained_fixture_overlap(self):
        self.assertEqual(analyse_program({'station':blocked_station()})['status'],'CONTACT')
    def test_endpoint_blocked_returns_no_routes(self):
        st=demo();st['collision_scene']={'obstacles':[ENDPOINT_FIXTURE]}
        r=plan_movej({'station':st,'instruction_index':0,'iterations':80,'tries':1})
        self.assertEqual(r['status'],'ENDPOINT_BLOCKED')
        self.assertEqual(r['candidate_routes'],[])
    def test_clear_direct_no_unnecessary_detour(self):
        r=plan_movej({'station':demo(),'instruction_index':0,'iterations':30,'tries':2})
        self.assertEqual(r['candidate_routes'][0]['strategy'],'DIRECT_MOVEJ')
        self.assertEqual(len(r['candidate_routes']),1)
        self.assertEqual(r['candidate_routes'][0]['additional_instructions'],0)
    def test_unsupported_movel_rejected(self):
        with self.assertRaisesRegex(ValueError,'MoveJ'):
            plan_movej({'station':demo(),'instruction_index':1,'iterations':30})
    def test_pose_based_joint_target_rejected(self):
        st=demo();st['instructions'][0].pop('target_joints_rad')
        st['instructions'][0]['target_pose']=st['instructions'][1]['target_pose']
        with self.assertRaisesRegex(ValueError,'explicit'):
            plan_movej({'station':st,'instruction_index':0})
    def test_planner_requires_explicit_instruction_index(self):
        with self.assertRaises(ValueError):plan_movej({'station':demo()})
        with self.assertRaises(ValueError):plan_movej({'station':demo(),'instruction_index':True})
        with self.assertRaises(ValueError):plan_movej({'station':demo(),'instruction_index':-1})
    def test_search_limits_rejected(self):
        with self.assertRaises(ValueError):plan_movej({'station':demo(),'instruction_index':0,'iterations':999999})
        with self.assertRaises(ValueError):plan_movej({'station':demo(),'instruction_index':0,'tries':100})
    def test_unchecked_route_cannot_commit(self):
        st=blocked_station();start=st['start_joints_rad'];end=st['instructions'][0]['target_joints_rad']
        with self.assertRaisesRegex(ValueError,'Rejected route'):
            commit_movej({'station':st,'instruction_index':0,'waypoints_joints_rad':[start,end]})
    def test_changed_endpoint_cannot_commit(self):
        st=blocked_station();end=st['instructions'][0]['target_joints_rad']
        with self.assertRaisesRegex(ValueError,'endpoints'):
            commit_movej({'station':st,'instruction_index':0,'waypoints_joints_rad':[[0]*6,end]})
    def test_invalid_samples_rejected(self):
        st=demo()
        with self.assertRaises(ValueError):commit_movej({'station':st,'instruction_index':0,
                                                           'waypoints_joints_rad':[[0]*6,[float('nan')]*6]})
    def test_no_controller_claims(self):
        p=plan_movej({'station':blocked_station(),'instruction_index':0,'iterations':80,'tries':1})
        self.assertFalse(p['hardware_output']);self.assertIn('no continuous',p['evidence_warning'])
        self.assertNotIn('controller_program',p)

class HttpPlanning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
        cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.srv.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();cls.srv.server_close();cls.runtime.close();cls.tmp.cleanup()
    def request(self,path,data=None):
        raw=None if data is None else json.dumps(data).encode('utf-8')
        request=Request(self.url+path,data=raw,headers={'Content-Type':'application/json'} if raw else {})
        with urlopen(request,timeout=30) as resp:
            return resp.status,resp.read()
    def test_page_routed_to_v030(self):
        status,body=self.request('/robot-studio')
        self.assertEqual(status,200)
        self.assertIn(b'Find MoveJ alternatives',body)
        self.assertIn(b'robot_studio_v030.js',body)
        for p in ('/robot_studio_v030.js','/robot_studio_v030.css','/robot-studio-v029'):
            self.assertEqual(self.request(p)[0],200)
    def test_diagnostics_endpoint(self):
        code,raw=self.request('/api/v1/robot-studio/diagnostics',{'station':demo()})
        self.assertEqual(code,200)
        self.assertIn('independent_axis_stops_s',json.loads(raw)['time_comparison'])
    def test_plan_and_commit_endpoints(self):
        st=blocked_station()
        status,data=self.request('/api/v1/robot-studio/plan-movej',{'station':st,'instruction_index':0,'iterations':80,'tries':1})
        self.assertEqual(status,200)
        result=json.loads(data)
        route=result['candidate_routes'][0]
        status,data=self.request('/api/v1/robot-studio/commit-movej',{'station':st,'instruction_index':0,
                                      'waypoints_joints_rad':route['waypoints_joints_rad']})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)['status'],'PREVIEWED')
    def test_bad_request_returns_400(self):
        with self.assertRaises(HTTPError) as error:
            self.request('/api/v1/robot-studio/plan-movej',{'station':demo(),'instruction_index':1})
        self.assertEqual(error.exception.code,400)
    def test_no_machine_execution_route(self):
        with self.assertRaises(HTTPError) as error:
            self.request('/api/v1/robot-studio/execute',{'station':demo()})
        self.assertIn(error.exception.code,(400,404))

if __name__=='__main__':unittest.main()
