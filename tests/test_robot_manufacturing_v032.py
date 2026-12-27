"""ForgeTwin v0.32 robot/CAM integration tests; no hardware connections."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.robot_manufacturing_v032 import demo, study, _samples, MAX_IK_SAMPLES
from industrial_twin.cam_v013 import run_cam
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class StudyEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.req=demo();cls.out=study(cls.req)

    def test_reference_from_actual_cam_engine(self):
        cam=run_cam(self.req['cam_job'])
        self.assertEqual(self.out['toolpath_segments'],len(cam['toolpath']))
        self.assertEqual(self.out['cam_estimated_cycle_s'],cam['estimated_cycle_s'])
        self.assertGreater(self.out['target_samples'],self.out['toolpath_segments'])
        self.assertTrue(self.out['source_cam_job_sha256'])

    def test_static_rail_variants_all_solved(self):
        self.assertEqual(len(self.out['placements']),3)
        self.assertEqual([p['rail_offset_m'] for p in self.out['placements']],[0,.1,-.1])
        for p in self.out['placements']:
            self.assertTrue(p['completed'])
            self.assertEqual(p['ik_targets_required'],p['ik_targets_solved'])
            self.assertEqual(p['status'],'NO_FIXTURES_MODELED')
            self.assertGreater(p['estimated_total_s'],0)
        self.assertIsNone(self.out['fastest_noncontact_proxy_offset_m'])

    def test_local_to_world_conversion(self):
        p=self.out['placements'][0]['trajectory'][1]
        w=self.req['workpiece_frame']['translation_m']
        for i in range(3):
            self.assertAlmostEqual(p['requested_world_m'][i],w[i]+p['cam_local_mm'][i]/1000.,places=5)
            self.assertAlmostEqual(p['tcp_world_m'][i],p['requested_world_m'][i],delta=.002)

    def test_chronological_samples_and_operation_identity(self):
        for p in self.out['placements']:
            rows=p['trajectory']
            self.assertTrue(all(a['time_s']<=b['time_s'] for a,b in zip(rows,rows[1:])))
            self.assertEqual(set(x['operation'] for x in rows),{1,2})
            self.assertEqual(set(x['tool_id'] for x in rows),{2,4})
            self.assertEqual(p['tool_changes'],1)
            self.assertAlmostEqual(p['tool_change_s'],14)

    def test_no_execution_or_postprocessor_claims(self):
        self.assertFalse(self.out['hardware_output'])
        self.assertFalse(self.out['robot_program_generated'])
        self.assertFalse(self.out['safety_approved'])
        self.assertTrue(self.out['simulation_only'])
        self.assertFalse(self.out['cad_source_hash_verified'])
        self.assertNotIn('gcode',json.dumps(self.out['placements']).lower())
        self.assertIn('no positive result',self.out['comparison_note'].lower())

    def test_deterministic_and_does_not_mutate_input(self):
        initial=copy.deepcopy(self.req)
        self.assertEqual(study(self.req),self.out)
        self.assertEqual(self.req,initial)

    def test_review_is_mandatory(self):
        req=copy.deepcopy(self.req);req['review_confirmed']=False
        with self.assertRaisesRegex(ValueError,'Confirm'):study(req)

    def test_cad_requires_review_and_fingerprint(self):
        req=copy.deepcopy(self.req);req['cad_source']=True
        with self.assertRaisesRegex(ValueError,'CAD geometry'):study(req)
        req['cad_review_confirmed']=True
        with self.assertRaisesRegex(ValueError,'fingerprint'):study(req)
        req['cad_sha256']='a'*64
        self.assertEqual(study(req)['source_cad_sha256'],'a'*64)

    def test_invalid_cam_job_rejected(self):
        req=copy.deepcopy(self.req);req['cam_job']['operations'][0]['tool_id']=999
        with self.assertRaises(ValueError):study(req)
        req['cam_job']['operations'][0]['tool_id']=4
        req['cam_job']['operations'][0]['points_mm'][0]=[-10,30]
        with self.assertRaises(ValueError):study(req)

    def test_invalid_placements(self):
        for places in ([],[0]*6,[0,.0],[float('nan')],[1.1],['bad']):
            req=copy.deepcopy(self.req);req['rail_positions_m']=places
            with self.subTest(places=places),self.assertRaises(ValueError):study(req)

    def test_invalid_tool_orientation_and_feed(self):
        for field,value in [('tcp_orientation_rpy_deg',[0,float('nan'),0]),
                            ('cutting_feed_scale',0),('sample_step_mm',9),
                            ('robot_rapid_mm_min',math.inf),('joint_speed_rad_s',99),
                            ('tool_change_s',-1)]:
            req=copy.deepcopy(self.req);req[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):study(req)

    def test_sample_preserves_all_motion_boundaries(self):
        cam=run_cam(self.req['cam_job'])
        smp=_samples(cam,60)
        boundary=[s for s in smp if s['boundary']]
        self.assertEqual(len(boundary),len(cam['toolpath']))
        self.assertEqual([s['cam_segment'] for s in boundary],list(range(1,len(boundary)+1)))
        for p,m in zip(boundary,cam['toolpath']):
            self.assertEqual(p['xyz_mm'],m['to_mm'])

    def test_limit_rejects_instead_of_decimating_corners(self):
        cam=run_cam(self.req['cam_job'])
        cam['toolpath']*=30
        with self.assertRaisesRegex(ValueError,'>250'):_samples(cam,10)

    def test_fixture_contact_detected(self):
        req=copy.deepcopy(self.req)
        x,y,z=req['workpiece_frame']['translation_m']
        req['collision_scene']['obstacles']=[{'name':'Teaching fixture','min_m':[x+.03,y+.018,z-.017],
                                             'max_m':[x+.08,y+.045,z+.06]}]
        result=study(req)
        for p in result['placements']:
            self.assertEqual(p['status'],'CONTACT_PROXY')
            self.assertGreater(p['contact_proxy_samples'],0)
            self.assertLessEqual(p['minimum_proxy_clearance_mm'],0)
        self.assertIsNone(result['fastest_noncontact_proxy_offset_m'])

    def test_remote_fixture_is_sampled_proxy_clear_only(self):
        req=copy.deepcopy(self.req)
        req['collision_scene']['obstacles']=[{'name':'Remote fixture','min_m':[2,1,1],
                                             'max_m':[2.2,1.2,1.2]}]
        r=study(req)
        self.assertTrue(all(p['status']=='SAMPLED_CLEAR_PROXY' for p in r['placements']))
        self.assertIsNotNone(r['fastest_noncontact_proxy_offset_m'])
        self.assertFalse(r['safety_approved'])

    def test_speed_scale_affects_time_not_geometry(self):
        req=copy.deepcopy(self.req);req['cutting_feed_scale']=.5
        slower=study(req)
        self.assertGreater(slower['placements'][0]['estimated_total_s'],self.out['placements'][0]['estimated_total_s'])
        original=self.out['placements'][0]['trajectory']
        changed=slower['placements'][0]['trajectory']
        self.assertEqual([x['tcp_world_m'] for x in original],[x['tcp_world_m'] for x in changed])

    def test_missing_ik_never_completes(self):
        req=copy.deepcopy(self.req)
        req['workpiece_frame']['translation_m']=[4,4,4]
        r=study(req)
        self.assertTrue(all(p['status']=='INCOMPLETE_IK' for p in r['placements']))
        self.assertTrue(all(p['estimated_total_s'] is None for p in r['placements']))


class StudyHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'test.sqlite3'),auto_start=False)
        cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.srv.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();cls.srv.server_close();cls.runtime.close();cls.tmp.cleanup()
    def ask(self,path,payload=None):
        raw=None if payload is None else json.dumps(payload).encode()
        req=Request(self.url+path,data=raw,headers={'Content-Type':'application/json'} if raw else {})
        with urlopen(req,timeout=30) as r:return r.status,r.read()
    def test_routed_page_and_scripts(self):
        for path in ('/robot-manufacturing','/robot_manufacturing_v032.js','/robot_manufacturing_v032.css'):
            self.assertEqual(self.ask(path)[0],200)
        self.assertIn(b'CAM Studio',self.ask('/robot-manufacturing')[1])
        self.assertIn(b'nxToRobot',self.ask('/manufacturing')[1])
        self.assertIn(b'CAM',self.ask('/robot-studio')[1])
    def test_demo_endpoint(self):
        status,raw=self.ask('/api/v1/robot-manufacturing/demo')
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['robot']['model'],'ur10e')
    def test_post_study_endpoint(self):
        status,raw=self.ask('/api/v1/robot-manufacturing/study',demo())
        self.assertEqual(status,200)
        self.assertEqual(json.loads(raw)['schema_version'],'forgetwin-cam-robot-study-v032-1')
    def test_bad_input_is_400(self):
        with self.assertRaises(HTTPError) as error:self.ask('/api/v1/robot-manufacturing/study',{})
        self.assertEqual(error.exception.code,400)
    def test_no_hardware_route(self):
        with self.assertRaises(HTTPError) as error:self.ask('/api/v1/robot-manufacturing/execute',demo())
        self.assertEqual(error.exception.code,404)

if __name__=='__main__':unittest.main()
