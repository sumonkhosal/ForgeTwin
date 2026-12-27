import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError

from industrial_twin.cam_v013 import run_cam, SAMPLE_CAM, MACHINE
from industrial_twin.gantry_v013 import calculate_gantry, SAMPLE, CONFIG
from industrial_twin.analytics_v013 import workflow, sample_telemetry, parse_csv_text, BENCHMARK_DEFINITIONS
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.world3d import validate_asset

ROOT=Path(__file__).resolve().parents[1]

class CAMTests(unittest.TestCase):
 def test_default_job(self):
  r=run_cam(SAMPLE_CAM)
  self.assertGreater(len(r['toolpath']),5)
  self.assertIn('M30',r['gcode'])
  self.assertIn('G21',r['gcode'])
  self.assertFalse(r['validated_for_machine'])
 def test_repeatable(self): self.assertEqual(run_cam(SAMPLE_CAM),run_cam(SAMPLE_CAM))
 def test_tool_change(self): self.assertEqual(run_cam(SAMPLE_CAM)['tool_changes'],1)
 def test_different_feed_affects_time(self):
  import copy
  a=copy.deepcopy(SAMPLE_CAM);b=copy.deepcopy(SAMPLE_CAM)
  a['operations'][0]['feed_mm_min']=90
  b['operations'][0]['feed_mm_min']=450
  self.assertGreater(run_cam(a)['estimated_cycle_s'],run_cam(b)['estimated_cycle_s'])
 def test_drill_order_optimization(self):
  import copy
  a=copy.deepcopy(SAMPLE_CAM);b=copy.deepcopy(SAMPLE_CAM)
  a['operations'][0]['optimize_order']=True
  b['operations'][0]['optimize_order']=False
  self.assertLessEqual(run_cam(a)['estimated_cycle_s'],run_cam(b)['estimated_cycle_s']+1e-5)
 def test_no_unverified_control_codes(self):
  gc=run_cam(SAMPLE_CAM)['gcode'];self.assertNotIn('M7\n',gc);self.assertNotIn('M8\n',gc)
 def test_stock_oversize(self):
  with self.assertRaises(ValueError):run_cam({'stock_mm':[900,130,20],'operations':SAMPLE_CAM['operations']})
 def test_invalid_tool(self):
  with self.assertRaises(ValueError):run_cam({'operations':[{'type':'drill','tool_id':2,'points_mm':[[30,30]]}]})
 def test_oversized_toolpath(self):
  with self.assertRaises(ValueError):run_cam({'operations':[{'type':'contour','tool_id':2,'rect_mm':[0,0,80,60]}]})
 def test_nan_feed(self):
  with self.assertRaises(ValueError):run_cam({'operations':[{'type':'drill','tool_id':4,'points_mm':[[30,30]],'feed_mm_min':float('nan')}]})
 def test_tool_travel_bounds(self):
  r=run_cam(SAMPLE_CAM)
  for m in r['toolpath']:
   x,y,z=m['to_mm'];self.assertGreaterEqual(x,0);self.assertLessEqual(x,MACHINE['x_travel_mm'])
   self.assertGreaterEqual(y,0);self.assertLessEqual(y,MACHINE['y_travel_mm'])
   self.assertGreaterEqual(z,-MACHINE['z_travel_mm'])
 def test_rapid_clearance(self):
  for m in run_cam(SAMPLE_CAM)['toolpath']:
   if m['mode']=='G0' and m['to_mm'][:2]!=m['from_mm'][:2]:
    self.assertGreaterEqual(m['from_mm'][2],12)
    self.assertGreaterEqual(m['to_mm'][2],12)

class GantryTests(unittest.TestCase):
 def test_sample_feasible(self):
  r=calculate_gantry(SAMPLE);self.assertTrue(r['best_strategy']);self.assertFalse(r['validated_for_real_machine'])
 def test_direct_blocked(self):
  r=calculate_gantry(SAMPLE)
  self.assertFalse(next(c for c in r['candidates'] if c['strategy']=='direct')['feasible'])
 def test_route_endpoints(self):
  r=calculate_gantry(SAMPLE)
  for c in r['candidates']:
   self.assertEqual(c['waypoints_m'][0],SAMPLE['start_m'])
   self.assertEqual(c['waypoints_m'][-1],SAMPLE['target_m'])
 def test_repeatable(self):self.assertEqual(calculate_gantry(SAMPLE),calculate_gantry(SAMPLE))
 def test_bad_travel(self):
  with self.assertRaises(ValueError):calculate_gantry({'start_m':[-1,0,0]})
 def test_bad_box(self):
  with self.assertRaises(ValueError):calculate_gantry({'obstacles':[{'min_m':[1,2,0],'max_m':[.5,2.3,1]}]})
 def test_no_feasible_hall_block(self):
  r=calculate_gantry({'start_m':[.8,.8,.6],'target_m':[6.5,3.2,.6],'obstacles':[{'name':'Full','min_m':[0,0,0],'max_m':[8,4.5,2.8]}]})
  self.assertIsNone(r['best_strategy'])
 def test_gantry_world_validation(self):
  a={'id':'gantry-test','type':'gantry','name':'Overhead XYZ','x':0,'z':0,'yaw':0,'params':{'travel_x_m':8,'travel_y_m':4.5,'travel_z_m':2.8,'speed_mps':.7}}
  self.assertEqual(validate_asset(a)['type'],'gantry')
 def test_step_glb(self):
  import cadquery as cq
  import trimesh
  step=ROOT/'assets/cad/step/overhead_xyz_gantry_reference.step';glb=ROOT/'assets/cad/glb/overhead_xyz_gantry_reference.glb'
  self.assertGreater(step.stat().st_size,20000);self.assertGreater(glb.stat().st_size,10000)
  solids=cq.importers.importStep(str(step)).solids().vals();self.assertGreaterEqual(len(solids),25)
  scene=trimesh.load(glb,force='scene');self.assertGreaterEqual(len(scene.geometry),25)
 def test_godot_catalog(self):
  items=json.loads((ROOT/'godot_factory/data/gantry_additions_v013.json').read_text())['assets']
  self.assertEqual(items[0]['id'],'overhead_xyz_gantry_v013')
  self.assertTrue((ROOT/'godot_factory/assets/models/overhead_xyz_gantry_reference.glb').exists())

class AnalyticsTests(unittest.TestCase):
 def test_synthetic_workflow(self):
  r=workflow();self.assertEqual(r['row_count'],240);self.assertGreater(r['model']['test_r2'],0.3)
 def test_repeatability(self):self.assertEqual(workflow(),workflow())
 def test_user_benchmark_provenance(self):
  r=workflow(targets={'oee_pct':77});self.assertEqual(r['benchmarks'][0]['reference_type'],'USER_SUPPLIED_TARGET_NOT_INDUSTRY_AVERAGE')
 def test_published_study(self):
  self.assertTrue(any(x['source_type']=='PUBLISHED_STUDY_NOT_UNIVERSAL_BENCHMARK' and x['number']==65.0 for x in BENCHMARK_DEFINITIONS))
 def test_no_target_leakage(self):
  with self.assertRaises(ValueError):workflow(features=['cycle_time_s'])
 def test_bad_target(self):
  with self.assertRaises(ValueError):workflow(target='does_not_exist')
 def test_empty_data(self):
  with self.assertRaises(ValueError):workflow([])
 def test_bad_benchmark(self):
  with self.assertRaises(ValueError):workflow(targets={'does_not_exist':55})
 def test_csv_parsing(self):
  lines=['cycle_time_s,belt_speed_mps,motor_current_a,temperature_c']
  lines+=['45,0.6,3.4,40' for i in range(48)]
  rows=parse_csv_text('\n'.join(lines));self.assertEqual(len(rows),48)
 def test_csv_reject_short(self):
  with self.assertRaises(ValueError):parse_csv_text('x,y\n1,2')
 def test_csv_reject_ragged(self):
  with self.assertRaises(ValueError):parse_csv_text('x,y\n'+ '1,2\n'*50+'2,4,6')
 def test_features_custom(self):
  r=workflow(features=['motor_current_a','temperature_c']);self.assertEqual(len(r['model']['features']),2)

class IntegrationHTTP(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.temp.name)/'factory.sqlite3'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None);cls.t=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.t.start();cls.base='http://127.0.0.1:'+str(cls.server.server_port)
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.t.join(timeout=4);cls.rt.close();cls.temp.cleanup()
 def ask(self,url,payload=None):
  b=json.dumps(payload).encode() if payload is not None else None
  req=Request(self.base+url,data=b,headers={'Content-Type':'application/json'} if b else {},method='POST' if b else 'GET')
  with urlopen(req,timeout=20) as r:return r.status,r.read()
 def test_page(self):self.assertIn(b'CAM Job Editor',self.ask('/manufacturing')[1])
 def test_script(self):self.assertIn(b'runCAM',self.ask('/manufacturing.js')[1])
 def test_gantry_mesh(self):
  status,b=self.ask('/cad_models/overhead_xyz_gantry_reference.glb');self.assertEqual(status,200);self.assertEqual(b[:4],b'glTF')
 def test_cam_api(self):self.assertGreater(json.loads(self.ask('/api/v1/cam/generate',SAMPLE_CAM)[1])['estimated_cycle_s'],0)
 def test_bad_cam(self):
  with self.assertRaises(HTTPError) as ex:self.ask('/api/v1/cam/generate',{'operations':[]})
  self.assertEqual(ex.exception.code,400)
 def test_gantry_api(self):self.assertTrue(json.loads(self.ask('/api/v1/gantry/plan',SAMPLE)[1])['best_strategy'])
 def test_analytics_api(self):self.assertGreater(json.loads(self.ask('/api/v1/analytics/workflow',{'target':'cycle_time_s','features':['belt_speed_mps','motor_current_a','temperature_c'],'targets':{}})[1])['row_count'],40)
 def test_analytics_sim_adapter(self):
  self.rt.action('advance',130)
  r=json.loads(self.ask('/api/v1/analytics/source/run')[1]);self.assertEqual(r['origin'],'SIMULATED_RUN');self.assertGreater(len(r['rows']),40)
 def test_previous_still_there(self):
  for path in ['/','/world3d','/robotpaths','/fries','/engineering']:
   self.assertEqual(self.ask(path)[0],200)

if __name__=='__main__':unittest.main()

class NCPreflightTests(unittest.TestCase):
 def test_generated_passes_shallow_check(self):
  from industrial_twin.nc_preflight_v013 import preflight
  r=run_cam(SAMPLE_CAM);chk=preflight(r['gcode'],r['safe_z_mm'])
  self.assertTrue(chk['syntax_subset_passed']);self.assertFalse(chk['controller_validated'])
 def test_unsupported_arc_fails_closed(self):
  from industrial_twin.nc_preflight_v013 import preflight
  self.assertFalse(preflight('G21 G90 G17\nG2 X20 Y20 I4 J4\nM30')['syntax_subset_passed'])
 def test_horizontal_rapid_below_safe_fails(self):
  from industrial_twin.nc_preflight_v013 import preflight
  self.assertFalse(preflight('G21 G90\nG0 Z9\nG1 Z-2 F200\nG0 X10\nM30',9)['syntax_subset_passed'])
 def test_missing_end_fails(self):
  from industrial_twin.nc_preflight_v013 import preflight
  self.assertFalse(preflight('G21 G0 Z10')['syntax_subset_passed'])
 def test_preflight_http(self):
  from industrial_twin.nc_preflight_v013 import preflight
  self.assertGreater(preflight(run_cam(SAMPLE_CAM)['gcode'])['movement_count'],10)
