"""v0.31 tests: moving-base DH proxies, bounds, timing and study-only endpoints."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.robot_external_axis_v031 import (
    demo_study, validate_axis, validate_study, study, placement_sweep, _box_gap)
from industrial_twin.robot_studio_v028 import demo, preview
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class ExternalAxisEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rail = study(demo_study('rail_x'))
        cls.gantry = study(demo_study('gantry_xyz'))

    def test_rail_samples_and_start(self):
        r=self.rail
        self.assertEqual(r['schema_version'],'forgetwin-robot-external-axis-v031-1')
        self.assertGreater(r['samples'],20)
        self.assertEqual(r['trajectory'][0]['external_axes_m'],[0.])
        self.assertEqual(r['trajectory'][-1]['external_axes_m'],[0.])
        self.assertEqual(r['status'],'CLEAR_PROXY')

    def test_xyz_three_external_axes(self):
        g=self.gantry
        self.assertEqual(g['external_axis']['kind'],'gantry_xyz')
        self.assertEqual(g['trajectory'][0]['external_axes_m'],[0.,0.,0.])
        self.assertEqual(g['trajectory'][-1]['external_axes_m'],[0.,0.,0.])
        self.assertTrue(any(s['external_axes_m'][1]>.3 for s in g['trajectory']))
        self.assertTrue(any(s['external_axes_m'][2]>.1 for s in g['trajectory']))

    def test_base_translation_matches_external_axes(self):
        for r in (self.rail,self.gantry):
            for p in r['trajectory']:
                xyz=p['external_axes_m'] if len(p['external_axes_m'])==3 else [p['external_axes_m'][0],0,0]
                for i in range(3):
                    self.assertAlmostEqual(p['base_world_m'][i],xyz[i],places=5)

    def test_tcp_translates_when_joint_state_is_fixed(self):
        req=demo_study('rail_x')
        req['stages']=[{'name':'Only X','target_axes_m':[.4],
                        'target_joints_rad':req['station']['start_joints_rad']}]
        r=study(req)
        a=r['trajectory'][0]['tcp_world_m'];b=r['trajectory'][-1]['tcp_world_m']
        self.assertAlmostEqual(b[0]-a[0],.4,places=4)
        self.assertAlmostEqual(b[1]-a[1],0,places=4)
        self.assertAlmostEqual(b[2]-a[2],0,places=4)

    def test_sequential_is_not_faster_under_stop_go_assumptions(self):
        for typ in ('rail_x','gantry_xyz'):
            req=demo_study(typ)
            sync=study(req)
            req['mode']='sequential';seq=study(req)
            self.assertGreater(seq['duration_s'],sync['duration_s'])
            self.assertAlmostEqual(seq['duration_s'],sync['comparison']['alternative_duration_s'],4)
            self.assertAlmostEqual(sync['duration_s'],seq['comparison']['alternative_duration_s'],4)
            self.assertEqual(sync['operations'][0]['samples'],sync['operations'][0]['samples'])

    def test_monotone_timestamps_and_end_operation(self):
        for r in (self.rail,self.gantry):
            self.assertTrue(all(a['t_s']<=b['t_s'] for a,b in zip(r['trajectory'],r['trajectory'][1:])))
            self.assertAlmostEqual(r['trajectory'][-1]['t_s'],r['duration_s'],3)
            self.assertEqual(len(r['operations']),3)
            self.assertAlmostEqual(sum(op['duration_s'] for op in r['operations']),r['duration_s'],3)

    def test_collision_fixture_on_carriage_route(self):
        req=demo_study('rail_x')
        req['station']['collision_scene']={'obstacles':[{'name':'Rail carriage demonstration fixture',
                'min_m':[.58,-.06,-.18],'max_m':[.70,.06,-.04]}]}
        r=study(req)
        self.assertEqual(r['status'],'CONTACT')
        self.assertGreater(r['contact_samples'],0)
        self.assertTrue(any(p['clearance']['carriage_nearest'] for p in r['trajectory']))
        self.assertLessEqual(r['minimum_clearance_mm'],0)

    def test_rail_fixture_not_along_route_is_clear(self):
        req=demo_study('rail_x')
        req['station']['collision_scene']={'obstacles':[{'name':'Remote box',
                'min_m':[2.6,1.7,.8],'max_m':[2.8,1.9,1.0]}]}
        self.assertEqual(study(req)['status'],'CLEAR_PROXY')

    def test_aabb_separation_and_penetration(self):
        self.assertAlmostEqual(_box_gap([0,0,0],[1,1,1],[2,0,0],[3,1,1]),1.)
        self.assertAlmostEqual(_box_gap([0,0,0],[1,1,1],[.5,.2,.2],[1.5,.8,.8]),-.5)

    def test_study_no_hardware_command_or_false_safety_claim(self):
        r=self.rail
        self.assertFalse(r['hardware_output']);self.assertFalse(r['controller_validated'])
        self.assertFalse(r['reference_program_executed'])
        self.assertIn('not continuous',r['evidence_warning'].lower())
        self.assertNotIn('controller_program',r)

    def test_original_station_unchanged(self):
        req=demo_study('rail_x'); original=copy.deepcopy(req)
        study(req)
        self.assertEqual(req,original)
        self.assertEqual(preview(demo())['status'],'PREVIEWED')

    def test_deterministic_study(self):
        req=demo_study('rail_x')
        self.assertEqual(study(req),study(req))

    def test_placement_sweep_seeded(self):
        req=demo_study('rail_x')
        r=placement_sweep(req)
        self.assertEqual(len(r['samples']),9)
        self.assertGreaterEqual(r['reachable_count'],1)
        self.assertEqual(r,placement_sweep(req))
        self.assertFalse(r['hardware_output'])
        self.assertTrue(all('ik_position_error_mm' in s for s in r['samples']))

    def test_xyz_placement_sweep_rejected(self):
        with self.assertRaisesRegex(ValueError,'X rails'):
            placement_sweep(demo_study('gantry_xyz'))

    def test_invalid_kind(self):
        with self.assertRaises(ValueError):validate_axis({'kind':'rotary'})

    def test_out_of_bounds_axis_start(self):
        with self.assertRaisesRegex(ValueError,'start'):
            validate_axis({'kind':'rail_x','start_m':[3.]})

    def test_nan_bounds_rejected(self):
        with self.assertRaises(ValueError):validate_axis({'velocity_m_s':[float('nan')]})

    def test_invalid_axis_ranges(self):
        for axis in ({'upper_m':[-1.]},{'upper_m':[5.]},{'upper_m':[0.01]}):
            with self.subTest(axis=axis),self.assertRaises(ValueError):validate_axis(axis)

    def test_too_many_stages(self):
        req=demo_study('rail_x');req['stages']*=3
        with self.assertRaisesRegex(ValueError,'1–8'):
            study(req)

    def test_stage_axis_limit_rejected(self):
        req=demo_study('rail_x');req['stages'][0]['target_axes_m']=[3.]
        with self.assertRaisesRegex(ValueError,'outside axis bounds'):study(req)

    def test_invalid_joint_target_rejected(self):
        req=demo_study('rail_x');req['stages'][0]['target_joints_rad']=[99]*6
        with self.assertRaises(ValueError):study(req)

    def test_invalid_sync_mode_rejected(self):
        req=demo_study('rail_x');req['mode']='teleport'
        with self.assertRaises(ValueError):study(req)

    def test_nonfinite_step_rejected(self):
        req=demo_study('rail_x');req['max_axis_step_m']=float('inf')
        with self.assertRaises(ValueError):study(req)

    def test_bad_placement_samples(self):
        req=demo_study('rail_x');req['samples']=50
        with self.assertRaises(ValueError):placement_sweep(req)

    def test_invalid_target_pose_rejected(self):
        req=demo_study('rail_x');req['target_pose_world']={'translation_m':[float('nan'),0,0],'rpy_deg':[0]*3}
        with self.assertRaises(ValueError):placement_sweep(req)


class HttpExternalAxis(unittest.TestCase):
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
    def get(self,path):
        with urlopen(self.url+path,timeout=30) as resp:return resp.status,resp.read()
    def post(self,path,data):
        raw=json.dumps(data).encode('utf-8')
        req=Request(self.url+path,data=raw,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=30) as resp:return resp.status,json.loads(resp.read())
    def test_v031_page_and_assets(self):
        status,raw=self.get('/external-axis-studio')
        self.assertEqual(status,200)
        self.assertIn(b'External Axis Simulation',raw)
        self.assertIn(b'external_axis_v031.js',raw)
        self.assertEqual(self.get('/external_axis_v031.css')[0],200)
        self.assertEqual(self.get('/external_axis_v031.js')[0],200)
        self.assertIn(b'External Axis Studio',self.get('/robot-studio')[1])
    def test_demo_api(self):
        _,r=self.get('/api/v1/robot-external-axis/demo?kind=gantry_xyz')
        self.assertEqual(json.loads(r)['external_axis']['kind'],'gantry_xyz')
    def test_movement_api(self):
        status,r=self.post('/api/v1/robot-external-axis/study',demo_study('rail_x'))
        self.assertEqual(status,200)
        self.assertGreater(r['samples'],20)
    def test_placement_api(self):
        status,r=self.post('/api/v1/robot-external-axis/placements',demo_study('rail_x'))
        self.assertEqual(status,200)
        self.assertEqual(len(r['samples']),9)
    def test_rejects_bad_requests(self):
        with self.assertRaises(HTTPError) as err:self.post('/api/v1/robot-external-axis/study',{})
        self.assertEqual(err.exception.code,400)
    def test_no_machine_command_endpoint(self):
        with self.assertRaises(HTTPError) as err:self.post('/api/v1/robot-external-axis/execute',demo_study('rail_x'))
        self.assertEqual(err.exception.code,404)

if __name__=='__main__':unittest.main()
