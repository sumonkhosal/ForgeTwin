"""Deterministic, explicitly non-production v0.33 operation-boundary optimizer tests."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from industrial_twin.robot_gantry_optimizer_v033 import (
    study, demo, relocation_demo, _optimize, _transport, _validate, _groups, _feasible,
)
from industrial_twin.robot_manufacturing_v032 import _validated_request, _samples
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class OptimizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.req=demo()
        cls.out=study(cls.req)

    def test_demo_schema_and_non_executable(self):
        r=self.out
        self.assertEqual(r['schema_version'],'forgetwin-robot-gantry-optimization-v033-1')
        self.assertTrue(r['simulation_only'])
        self.assertFalse(r['hardware_output'])
        self.assertFalse(r['machine_safety_approved'])
        self.assertFalse(r['controller_program_generated'])
        self.assertEqual(r['comparison_status'],'NO_ENVIRONMENT_FIXTURES')
        self.assertIn('not a geometrically verified retract',r['warnings'][3].lower())

    def test_operations_keep_cam_source_boundaries(self):
        cfg=_validated_request(self.req)
        samples=_samples(cfg['cam'],cfg['step'])
        grouped=_groups(samples)
        self.assertEqual(sum(len(g['samples']) for g in grouped),len(samples))
        self.assertEqual([g['operation'] for g in grouped],[o['operation'] for o in self.out['operations']])
        self.assertEqual(self.out['target_count'],len(samples))

    def test_all_default_candidates_are_no_environment(self):
        for row in self.out['operations']:
            self.assertTrue(all(c['status']=='NO_FIXTURES_MODELED' for c in row['candidates']))
        self.assertIsNotNone(self.out['optimized_schedule'])
        self.assertEqual(self.out['optimized_schedule']['indices'],[0,0])

    def test_static_and_dynamic_same_semantics_when_no_move(self):
        opt=self.out['optimized_schedule'];stat=self.out['best_static_schedule']
        self.assertAlmostEqual(opt['estimated_total_s'],stat['estimated_total_s'],places=2)
        self.assertEqual(opt['axis_travel_m'],0.)
        self.assertEqual(self.out['modeled_time_difference_vs_static_s'],0.)

    def test_time_events_reconcile_and_monotonic_playback(self):
        r=self.out
        self.assertAlmostEqual(r['events'][-1]['end_s'],r['optimized_schedule']['estimated_total_s'],delta=.01)
        self.assertEqual(len(r['events']),r['operation_count'])
        self.assertTrue(all(a['t_s']<=b['t_s']+1e-5 for a,b in zip(r['playback'],r['playback'][1:])))
        self.assertTrue(any(p['kind']=='Park' for p in r['playback']))
        self.assertTrue(any(p['kind']=='Process' for p in r['playback']))
        self.assertTrue(all(len(p['link_points_world_m'])>=7 for p in r['playback']))

    def test_deepcopy_input_does_not_mutate(self):
        inp=copy.deepcopy(self.req)
        result=study(inp)
        self.assertEqual(inp,self.req)
        self.assertEqual(result,self.out)

    def test_reject_unreviewed_cam(self):
        r=copy.deepcopy(self.req);r['review_confirmed']=False
        with self.assertRaisesRegex(ValueError,'Confirm'):study(r)

    def test_cad_requires_separate_review_and_hash(self):
        r=copy.deepcopy(self.req);r['cad_source']=True
        with self.assertRaises(ValueError):study(r)
        r['cad_review_confirmed']=True
        with self.assertRaises(ValueError):study(r)

    def test_candidate_duplicate_and_range_limits(self):
        for values in ([[0.],[0.]],[[9.]],[],[[0.]]*9):
            with self.subTest(values=values),self.assertRaises(ValueError):
                r=copy.deepcopy(self.req);r['candidate_positions_m']=values;study(r)

    def test_wrong_candidate_shape_and_kind(self):
        r=copy.deepcopy(self.req);r['candidate_positions_m']=[[0.,0.,0.]]
        with self.assertRaises(ValueError):study(r)
        r=copy.deepcopy(self.req);r['external_axis']['kind']='turntable'
        with self.assertRaises(ValueError):study(r)

    def test_objective_rejected_and_timing_is_sensitive_to_speed(self):
        r=copy.deepcopy(self.req);r['objective']='min_cost'
        with self.assertRaises(ValueError):study(r)
        slower=copy.deepcopy(self.req);slower['cutting_feed_scale']=.5
        s=study(slower)
        self.assertGreater(s['optimized_schedule']['estimated_total_s'],self.out['optimized_schedule']['estimated_total_s'])

    def test_simple_xyz_gantry(self):
        r=copy.deepcopy(self.req)
        r['external_axis']={'kind':'gantry_xyz','lower_m':[-.1,-.2,-.1],
                            'upper_m':[.8,.2,.3],'start_m':[0.,0.,0.]}
        r['candidate_positions_m']=[[0.,0.,0.],[.2,0.,.1]]
        result=study(r)
        self.assertEqual(result['external_axis']['kind'],'gantry_xyz')
        self.assertEqual(result['operation_count'],2)
        self.assertEqual(len(result['operations'][0]['candidates']),2)
        self.assertFalse(result['hardware_output'])

    def test_unreachable_target_disqualifies(self):
        r=copy.deepcopy(self.req);r['workpiece_frame']['translation_m']=[3.,3.,3.]
        out=study(r)
        self.assertIsNone(out['optimized_schedule'])
        self.assertIsNone(out['best_static_schedule'])
        self.assertEqual(out['comparison_status'],'NO_ELIGIBLE_SAMPLED_SCHEDULE')
        self.assertTrue(all(c['status']=='INCOMPLETE_IK' for op in out['operations'] for c in op['candidates']))

    def test_remote_fixture_does_not_create_certificate(self):
        r=copy.deepcopy(self.req)
        r['collision_scene']['obstacles']=[{'name':'Far box','min_m':[2,1,1],'max_m':[2.2,1.2,1.2]}]
        out=study(r)
        self.assertTrue(out['environment_fixtures_declared'])
        self.assertEqual(out['comparison_status'],'MODELLED_WITH_FIXTURES_UNVERIFIED')
        self.assertFalse(out['machine_safety_approved'])

    def test_blocked_transport_is_not_selected(self):
        cfg,axis,_,_,step,_=_validate(self.req)
        cfg['scene']['obstacles']=[{'name':'Rail carriage blocker',
            'min_m':[.08,-.15,-.18], 'max_m':[.13,.15,-.04]}]
        tr=_transport(cfg,axis,[0.],[.2],.02)
        self.assertGreater(tr['contacts'],0)
        self.assertLessEqual(tr['minimum_clearance_mm'],0.)

    def test_no_false_reposition_when_no_cost_advantage(self):
        self.assertEqual([e['placement_m'] for e in self.out['events']],[[0.],[0.]])

    def test_dp_selects_switch_when_required(self):
        # A fully controlled optimization unit test: a valid low-time path switches
        # positions because the second operation cannot be completed at A.
        def stage(t,ok=True):return {'status':'SAMPLED_CLEAR_PROXY' if ok else 'INCOMPLETE_IK','time_s':t,'tool_id':1}
        loc=[[stage(4),stage(7)], [stage(0,False),stage(3)]]
        def travel(value):return {'time_s':value,'axis_travel_m':value/10,'contacts':0,'margins':0}
        edges={(0,None,0):travel(0),(0,None,1):travel(4),
               (1,0,0):travel(0),(1,0,1):travel(2),
               (1,1,0):travel(2),(1,1,1):travel(0)}
        cfg={'tool_change':0.}
        chosen=_optimize(loc,edges,[[0],[.4]],cfg,'min_time')
        self.assertEqual(chosen['indices'],[0,1])
        self.assertAlmostEqual(chosen['estimated_total_s'],9.)

    def test_dp_rejects_colliding_edge_and_margin(self):
        st={'status':'SAMPLED_CLEAR_PROXY','time_s':1,'tool_id':1}
        loc=[[st,st],[st,st]]
        tr=lambda cost,contact=0,margin=0:{'time_s':cost,'axis_travel_m':cost/10,'contacts':contact,'margins':margin}
        edges={(0,None,0):tr(0),(0,None,1):tr(10),
               (1,0,0):tr(0,contact=1),(1,0,1):tr(0,margin=1),
               (1,1,0):tr(10),(1,1,1):tr(0)}
        chosen=_optimize(loc,edges,[[0],[.4]],{'tool_change':0},'min_time')
        self.assertEqual(chosen['indices'],[1,1])

    def test_min_axis_travel_objective_preferred_if_time_higher(self):
        st=lambda t:{'status':'SAMPLED_CLEAR_PROXY','time_s':t,'tool_id':1}
        loc=[[st(1),st(6)],[st(7),st(1)]]
        tr=lambda a,d:{'time_s':a,'axis_travel_m':d,'contacts':0,'margins':0}
        edges={(0,None,0):tr(0,0),(0,None,1):tr(4,.4),
               (1,0,0):tr(0,0),(1,0,1):tr(1,.4),
               (1,1,0):tr(1,.4),(1,1,1):tr(0,0)}
        time_=_optimize(loc,edges,[[0],[.4]],{'tool_change':0},'min_time')
        distance=_optimize(loc,edges,[[0],[.4]],{'tool_change':0},'min_axis_travel')
        self.assertEqual(time_['indices'],[0,1])
        self.assertEqual(distance['indices'],[0,0])

    def test_fixture_relocation_demo_evidence(self):
        req=relocation_demo()
        output=study(req)
        self.assertEqual(output['comparison_status'],'MODELLED_WITH_FIXTURES_UNVERIFIED')
        self.assertEqual(output['operations'][1]['candidates'][0]['status'],'CONTACT_PROXY')
        self.assertEqual(output['optimized_schedule']['indices'],[0,1])
        self.assertGreater(output['optimized_schedule']['axis_travel_m'],0.)
        self.assertLess(output['optimized_schedule']['estimated_total_s'],
                        output['best_static_schedule']['estimated_total_s'])
        self.assertFalse(output['machine_safety_approved'])

    def test_source_program_without_operations_is_rejected(self):
        r=copy.deepcopy(self.req);r['cam_job']['operations']=[]
        with self.assertRaises(ValueError):study(r)


class EndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'test.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.addr=f'http://127.0.0.1:{cls.server.server_address[1]}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3);cls.runtime.close();cls.tmp.cleanup()

    def http(self,path,data=None):
        body=None if data is None else json.dumps(data).encode('utf-8')
        req=Request(self.addr+path,data=body,headers={'Content-Type':'application/json'} if body else {})
        return urlopen(req,timeout=25)

    def test_demo_get(self):
        with self.http('/api/v1/gantry-optimizer/demo') as response:
            data=json.load(response)
        self.assertIn('cam_job',data)
        self.assertEqual(data['external_axis']['kind'],'rail_x')

    def test_relocation_demo_endpoint(self):
        with self.http('/api/v1/gantry-optimizer/relocation-demo') as response:
            payload=json.load(response)
        self.assertEqual(payload['cam_job']['stock_mm'][0],450)
        self.assertEqual(len(payload['collision_scene']['obstacles']),1)

    def test_study_post(self):
        with self.http('/api/v1/gantry-optimizer/study',demo()) as response:
            data=json.load(response)
        self.assertEqual(data['schema_version'],'forgetwin-robot-gantry-optimization-v033-1')
        self.assertFalse(data['hardware_output'])

    def test_reject_unreviewed_http(self):
        r=demo();r['review_confirmed']=False
        with self.assertRaises(HTTPError) as c:self.http('/api/v1/gantry-optimizer/study',r)
        self.assertEqual(c.exception.code,400)

    def test_page_and_assets(self):
        for url,mime in [('/gantry-optimizer','text/html'),('/gantry_optimizer_v033.css','text/css'),('/gantry_optimizer_v033.js','text/javascript')]:
            with self.subTest(url=url):
                with self.http(url) as response:
                    self.assertIn(mime,response.headers['Content-Type'])
                    self.assertGreater(len(response.read()),1000)

if __name__=='__main__':unittest.main()
