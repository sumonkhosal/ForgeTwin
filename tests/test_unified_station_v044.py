"""v0.36–0.44 conservative feature acceptance tests, no hardware access."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from industrial_twin.unified_station_v044 import (
    SCHEMA,default_station,validate_station,world_poses,scene_boxes,
    evaluate,schedule_tasks,calibrate_translation,draft_export,process_catalog)
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class UnifiedCore(unittest.TestCase):
    def setUp(self):self.st=default_station()
    def test_default_valid(self):
        x=validate_station(self.st)
        self.assertEqual(x['schema_version'],SCHEMA)
        self.assertEqual(len(x['nodes']),7)
        self.assertFalse(x['hardware_enabled'])
    def test_duplicate_node(self):
        self.st['nodes'].append(copy.deepcopy(self.st['nodes'][0]))
        with self.assertRaisesRegex(ValueError,'Duplicate'):validate_station(self.st)
    def test_missing_parent(self):
        self.st['nodes'][2]['parent']='ghost'
        with self.assertRaisesRegex(ValueError,'Missing parent'):validate_station(self.st)
    def test_cycle(self):
        self.st['nodes'][0]['parent']='fixture_1'
        with self.assertRaisesRegex(ValueError,'Cyclic'):validate_station(self.st)
    def test_bad_pose_nan(self):
        self.st['nodes'][2]['pose']['translation_m'][0]=float('nan')
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_negative_dimension(self):
        self.st['nodes'][2]['size_m'][0]=-1
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_missing_robot_reference(self):
        self.st['programs'][0]['robot_id']='none'
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_unsupported_robot(self):
        self.st['nodes'][1]['model']='fictionalbot'
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_world_nested_translation(self):
        st=validate_station(self.st);x=world_poses(st)
        self.assertAlmostEqual(x['tool_1']['translation_m'][0],0)
        self.assertAlmostEqual(x['work_1']['translation_m'][0],0.)
    def test_rotated_fixture_broadphase(self):
        self.st['nodes'][2]['pose']['rpy_deg']=[0,0,45]
        st=validate_station(self.st);box=scene_boxes(st,world_poses(st))[0]
        self.assertGreater(box['max_m'][0]-box['min_m'][0],.35)
    def test_scene_includes_explicit_obstacles_only(self):
        st=validate_station(self.st);boxes=scene_boxes(st,world_poses(st))
        self.assertEqual({b['name'] for b in boxes},{'Fixture block','Worktable'})
    def test_malformed_step(self):
        self.st['programs'][0]['steps'][0]['type']='ExecutePLC'
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_unvalidated_manifest_rejected(self):
        self.st['model_registry']=[{'id':'cad1','name':'Test','sha256':'BAD','links':['l']*6}]
        with self.assertRaises(ValueError):validate_station(self.st)
    def test_valid_manifest_review_only(self):
        self.st['model_registry']=[{'id':'cad1','name':'Synthetic','sha256':'a'*64,'links':[f'link{i}' for i in range(6)],'reviewed':True}]
        self.st['nodes'][1]['source_manifest_id']='cad1'
        result=validate_station(self.st)
        self.assertFalse(result['model_registry'][0]['oem_calibrated'])
    def test_synthetic_envelope_bridge(self):
        sample=json.loads((Path(__file__).parents[1]/'src/industrial_twin/static/synthetic_model_manifest_v044.json').read_text())
        self.st['model_registry']=[sample];self.st['nodes'][1]['source_manifest_id']=sample['id']
        record=validate_station(self.st)
        self.assertEqual(record['model_registry'][0]['envelope_profile']['model'],'ur10e')
        self.assertEqual(evaluate(self.st,include_trajectory=False)['program_results'][0]['report']['collision_geometry'],'SOURCE_BOUNDED_PROXY')
    def test_envelope_requires_review(self):
        sample=json.loads((Path(__file__).parents[1]/'src/industrial_twin/static/synthetic_model_manifest_v044.json').read_text())
        sample['reviewed']=False;self.st['model_registry']=[sample]
        with self.assertRaisesRegex(ValueError,'review'):validate_station(self.st)
    def test_process_catalog_no_hardware(self):
        self.assertEqual(len(process_catalog()['processes']),5)
        self.assertFalse(process_catalog()['hardware_output'])
    def test_hardware_flags_forced_off(self):
        self.st['hardware_enabled']=True;self.st['authoritative_machine_data']=True
        r=validate_station(self.st)
        self.assertFalse(r['hardware_enabled']);self.assertFalse(r['authoritative_machine_data'])
    def test_neutral_draft_not_executable(self):
        r=draft_export(self.st)
        self.assertFalse(r['machine_executable']);self.assertIn('NOT executable',r['text'])
    def test_translation_fit(self):
        samples=[{'nominal_m':[i,.2*i,0.],'observed_m':[i+.01,.2*i-.02,.03]} for i in range(4)]
        r=calibrate_translation({'pairs':samples})
        self.assertAlmostEqual(r['rms_mm'],0,places=5)
        self.assertAlmostEqual(r['translation_m'][2],.03,places=7)
        self.assertFalse(r['rotation_estimated'])
    def test_translation_no_rotation_claim(self):
        samples=[{'nominal_m':[1,0,0],'observed_m':[0,1,0]},
                 {'nominal_m':[0,1,0],'observed_m':[-1,0,0]},
                 {'nominal_m':[-1,0,0],'observed_m':[0,-1,0]}]
        r=calibrate_translation({'pairs':samples})
        self.assertGreater(r['rms_mm'],500)
        self.assertFalse(r['verified_machine_calibration'])
    def test_translation_requires_three(self):
        with self.assertRaises(ValueError):calibrate_translation({'pairs':[{}]})
    def test_schedule_serial_same_robot(self):
        self.st['tasks'].append({'id':'task_b','name':'Second','robot_id':'robot_1','duration_s':4,'resource':'','depends_on':[]})
        sched=schedule_tasks(self.st)
        self.assertEqual(sched['makespan_s'],16)
    def test_schedule_dependencies(self):
        self.st['tasks'].append({'id':'task_b','name':'Second','robot_id':'robot_1','duration_s':4,'resource':'', 'depends_on':['task_a']})
        r=schedule_tasks(self.st)
        self.assertEqual(r['tasks'][1]['start_s'],12)
    def test_schedule_parallel_two_robots(self):
        self.st['nodes'].append({'id':'robot_2','name':'Second robot','type':'robot','parent':'cell','pose':{'translation_m':[1.5,0,0],'rpy_deg':[0,0,0]},'model':'ur10e'})
        self.st['tasks'].append({'id':'task_b','name':'Other','robot_id':'robot_2','duration_s':8,'resource':'resource_b','depends_on':[]})
        sched=schedule_tasks(self.st)
        self.assertEqual(sched['makespan_s'],12)
        self.assertFalse(sched['simultaneous_motion_collisions_checked'])
    def test_schedule_shared_resource(self):
        self.st['nodes'].append({'id':'robot_2','name':'Second robot','type':'robot','parent':'cell','pose':{'translation_m':[1.5,0,0],'rpy_deg':[0,0,0]},'model':'ur10e'})
        self.st['tasks'].append({'id':'task_b','name':'Other','robot_id':'robot_2','duration_s':8,'resource':'workpiece','depends_on':[]})
        self.assertEqual(schedule_tasks(self.st)['makespan_s'],20)
    def test_schedule_cycle(self):
        self.st['tasks'][0]['depends_on']=['task_b']
        self.st['tasks'].append({'id':'task_b','name':'Second','robot_id':'robot_1','duration_s':4,'resource':'', 'depends_on':['task_a']})
        with self.assertRaisesRegex(ValueError,'cycle'):schedule_tasks(self.st)
    def test_schedule_unknown_dependency(self):
        self.st['tasks'][0]['depends_on']=['missing']
        with self.assertRaises(ValueError):schedule_tasks(self.st)
    def test_program_max_limit(self):
        self.st['programs'][0]['steps']*=9
        with self.assertRaises(ValueError):validate_station(self.st)

class UnifiedSimulation(unittest.TestCase):
    def setUp(self):self.st=default_station()
    def test_report_no_hardware(self):
        r=evaluate(self.st,include_trajectory=False)
        self.assertFalse(r['hardware_output']);self.assertFalse(r['machine_approved'])
        self.assertIn('Scene obstacles use enclosing AABBs, not exact mesh collision',r['limitations'])
    def test_compiled_step_map(self):
        self.st['programs'][0]['steps'].insert(1,{'type':'SetSpeed','name':'Slow','percent':50})
        r=evaluate(self.st,include_trajectory=False)['program_results'][0]
        self.assertEqual(r['compiled_step_indices'][1],2)
        self.assertTrue(any(a['code']=='SPEED_OVERRIDE' for a in r['advisories']))
    def test_unsupported_movec_blocking(self):
        self.st['programs'][0]['steps'].append({'type':'MoveC','name':'Arc', 'target_pose':{'translation_m':[-.5,-.4,.5],'rpy_deg':[0,0,0]}})
        r=evaluate(self.st,include_trajectory=False)['program_results'][0]
        self.assertEqual(r['status'],'INCOMPLETE')
        self.assertEqual(r['unsupported'][0]['code'],'UNSIMULATED_INSTRUCTION')
    def test_no_trajectory_option(self):
        r=evaluate(self.st,include_trajectory=False)['program_results'][0]['report']
        self.assertNotIn('trajectory',r)
    def test_digest_stable(self):
        a=evaluate(self.st,include_trajectory=False)['station_sha256']
        b=evaluate(self.st,include_trajectory=False)['station_sha256']
        self.assertEqual(a,b)
        self.st['nodes'][2]['size_m'][0]+=.1
        self.assertNotEqual(a,evaluate(self.st,include_trajectory=False)['station_sha256'])

class UnifiedHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.tmp.name)/'s.sqlite'),auto_start=False);cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url='http://127.0.0.1:'+str(cls.server.server_address[1])
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=2);cls.rt.close();cls.tmp.cleanup()
    def get(self,path):
        with urlopen(self.url+path,timeout=10) as x:return x.status,x.read()
    def post(self,path,obj):
        r=Request(self.url+path,data=json.dumps(obj).encode(),headers={'Content-Type':'application/json'},method='POST')
        with urlopen(r,timeout=15) as x:return x.status,json.load(x)
    def test_html_and_js(self):
        for path in ('/robot-workcell','/robot_workcell_v044.js','/robot_workcell_v044.css'):
            code,data=self.get(path);self.assertEqual(code,200);self.assertGreater(len(data),1000)
    def test_demo_and_capabilities(self):
        code,data=self.get('/api/v1/unified-station/demo');self.assertEqual(code,200)
        self.assertEqual(json.loads(data)['schema_version'],SCHEMA)
        code,data=self.get('/api/v1/unified-station/capabilities');self.assertEqual(code,200)
        self.assertEqual(len(json.loads(data)['milestones']),9)
    def test_model_demo_http(self):
        code,data=self.get('/api/v1/unified-station/model-demo')
        self.assertEqual(code,200)
        self.assertTrue(json.loads(data)['envelope_profile']['alignment_reviewed'])
    def test_post_schedule(self):
        code,r=self.post('/api/v1/unified-station/schedule',{'station':default_station()})
        self.assertEqual(code,200);self.assertEqual(r['makespan_s'],12)
    def test_post_calibration(self):
        p={'pairs':[{'nominal_m':[i,0,0],'observed_m':[i,.01,0]} for i in range(3)]}
        code,r=self.post('/api/v1/unified-station/calibrate',p);self.assertEqual(code,200);self.assertAlmostEqual(r['rms_mm'],0)
    def test_post_draft(self):
        code,r=self.post('/api/v1/unified-station/draft',{'station':default_station()});self.assertEqual(code,200);self.assertFalse(r['machine_executable'])
    def test_post_evaluate(self):
        code,r=self.post('/api/v1/unified-station/evaluate',{'station':default_station(),'include_trajectory':False})
        self.assertEqual(code,200);self.assertFalse(r['machine_approved'])
    def test_reject_malformed_station(self):
        with self.assertRaises(HTTPError) as c:self.post('/api/v1/unified-station/check',{'station':{'nodes':[]}})
        self.assertEqual(c.exception.code,400)

if __name__=='__main__':unittest.main()
