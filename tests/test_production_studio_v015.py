"""Regression tests for ForgeTwin v0.15 robot, factory and CAD setup."""
import base64
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.cad_assist_v015 import inspect, preview_suggestion
from industrial_twin.cobot_paths import frames, DEFAULT_FINISH
from industrial_twin.easy_robot_v015 import CATALOG, plan_easy
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.world3d import validate_asset

ROOT=Path(__file__).resolve().parents[1]
PART=(ROOT/'assets/cad/step/sample_plate_two_holes.step').read_bytes()
CAD={'format':'step','content_b64':base64.b64encode(PART).decode('ascii')}

class RobotSetupTests(unittest.TestCase):
 def test_all_models_have_payload_and_reach(self):
  self.assertGreaterEqual(len(CATALOG),5)
  for item in CATALOG.values():
   self.assertGreater(item['payload_kg'],0)
   self.assertGreater(item['reach_m'],.5)
 def test_heavy_route(self):
  r=plan_easy({'model':'kr120_ref','target_m':[1.,.1,1.2]})
  self.assertEqual(r['status'],'READY')
  self.assertTrue(any(x['feasible'] for x in r['candidates']))
  self.assertFalse(r['validated_for_hardware'])
 def test_heavy_repeatable(self):
  v={'model':'kr120_ref','target_m':[1.2,.2,1.3]}
  self.assertEqual(plan_easy(v),plan_easy(v))
 def test_access_gate_interlock(self):
  r=plan_easy({'model':'kr120_ref','gate_closed':False})
  self.assertEqual(r['status'],'INTERLOCKED')
 def test_payload_limit(self):
  r=plan_easy({'model':'kr120_ref','load_kg':121})
  self.assertEqual(r['status'],'REJECTED')
 def test_fence_boundary(self):
  r=plan_easy({'model':'kr120_ref','target_m':[4.,0.,1.]})
  self.assertEqual(r['status'],'REJECTED')
 def test_obstacle_blocks_arm(self):
  box={'min_m':[-4.,-4.,.2],'max_m':[4.,4.,3.]}
  r=plan_easy({'model':'kr120_ref','obstacles':[box]})
  self.assertEqual(r['status'],'NO_PATH')
 def test_ur10e_path_markers(self):
  t=frames(DEFAULT_FINISH)['tcp_m'];r=plan_easy({'model':'ur10e','target_m':t})
  self.assertEqual(r['status'],'READY')
  self.assertEqual(r['markers'][1]['name'],'ROBOT BASE (B)')
  self.assertTrue(any(c.get('link_frames_world') for c in r['candidates'] if c['feasible']))
 def test_translated_base_coords(self):
  t=frames(DEFAULT_FINISH)['tcp_m'];base=[1.4,-.6,.5]
  r=plan_easy({'model':'ur10e','base_m':base,'target_m':[a+b for a,b in zip(t,base)]})
  self.assertEqual(r['status'],'READY')
  self.assertEqual(r['base_world_m'],base)
 def test_bad_obstacle_rejected(self):
  with self.assertRaises(ValueError):plan_easy({'obstacles':[{'min_m':[1,1,2],'max_m':[0,2,3]}]})
 def test_bad_nan_rejected(self):
  with self.assertRaises(ValueError):plan_easy({'base_m':[0,float('nan'),0]})

class CADAuditTests(unittest.TestCase):
 def test_step_holes_detected(self):
  r=inspect(CAD);self.assertTrue(r['ready_for_cam']);self.assertEqual(len(r['features']),2)
  self.assertEqual(r['dimensions_mm'],[100.0,70.0,15.0])
  self.assertEqual(r['operations'][0]['tool_id'],5)
 def test_preview_requires_review(self):
  r=inspect(CAD)
  with self.assertRaises(ValueError):preview_suggestion({'job':r['suggested_job']})
 def test_preview_is_unverified(self):
  r=inspect(CAD)
  p=preview_suggestion({'operator_review_confirmed':True,'job':r['suggested_job']})
  self.assertFalse(p['machine_ready']);self.assertIn('M30',p['gcode'])
 def test_invalid_format(self):
  with self.assertRaises(ValueError):inspect({'format':'exe','content_b64':CAD['content_b64']})
 def test_corrupt_binary(self):
  with self.assertRaises(ValueError):inspect({'format':'stl','content_b64':base64.b64encode(b'hello world'*7).decode()})
 def test_over_limit(self):
  with self.assertRaises(ValueError):inspect({'format':'step','content_b64':'A'*3_600_000})
 def test_step_empty(self):
  with self.assertRaises(ValueError):inspect({'format':'step','content_b64':base64.b64encode(b'not a CAD file'*5).decode()})

class FactoryModelTests(unittest.TestCase):
 def make_asset(self,t,p):return {'id':'study-'+t,'type':t,'name':'Test cell','x':0,'z':0,'yaw':0,'params':p}
 def test_press_brake_and_drill_placeable(self):
  a=self.make_asset('press_brake',{'width':4,'depth':2.1,'height':2.55,'stroke_mm':250})
  b=self.make_asset('column_drill',{'spindle_rpm':1200,'stroke_mm':140,'table_height_m':.9})
  self.assertEqual(validate_asset(a)['type'],'press_brake');self.assertEqual(validate_asset(b)['type'],'column_drill')
 def test_guarded_cell_placeable(self):
  a=self.make_asset('robot_heavy',{'reach_m':2.701,'payload_kg':120,'cage_size_m':6.5,'gate_state':0})
  self.assertEqual(validate_asset(a)['type'],'robot_heavy')
 def test_invalid_gate_state(self):
  a=self.make_asset('robot_heavy',{'reach_m':2.7,'payload_kg':120,'cage_size_m':6.5,'gate_state':.5})
  with self.assertRaises(ValueError):validate_asset(a)
 def test_cad_models_exist(self):
  for name in ['press_brake_reference.glb','column_drill_reference.glb','heavy_robot_fenced_reference.glb']:
   path=ROOT/'assets/cad/glb'/name
   self.assertEqual(path.read_bytes()[:4],b'glTF')
 def test_godot_heavy_catalog(self):
  a=json.loads((ROOT/'godot_factory/data/heavy_robot_additions_v015.json').read_text())
  self.assertEqual(len(a['assets']),1)
  self.assertEqual(a['assets'][0]['id'],'heavy_robot_fenced_reference')

class ProductionHTTP(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.worker=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.worker.start()
  cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.worker.join(timeout=3);cls.rt.close();cls.tmp.cleanup()
 def req(self,url,data=None):
  raw=json.dumps(data).encode() if data is not None else None
  request=Request(self.base+url,data=raw,headers={'Content-Type':'application/json'} if raw else {},method='POST' if raw else 'GET')
  with urlopen(request,timeout=30) as r:return r.status,r.read()
 def test_new_page_and_scripts(self):
  for path in ['/production-studio','/production_studio.js','/production_studio.css']:
   with self.subTest(path=path): self.assertEqual(self.req(path)[0],200)
 def test_machine_cad_downloads(self):
  for name in ['press_brake_reference.glb','column_drill_reference.glb','heavy_robot_fenced_reference.glb']:
   self.assertEqual(self.req('/cad_models/'+name)[1][:4],b'glTF')
 def test_example_model(self):
  j=json.loads(self.req('/api/v1/production-studio/example-plate')[1]);self.assertTrue(j['content_b64'])
 def test_robot_plan(self):
  j=json.loads(self.req('/api/v1/production-studio/robot-plan',{'model':'kr120_ref','target_m':[1,.1,1.2]})[1])
  self.assertEqual(j['status'],'READY')
 def test_step_auto_cam(self):
  j=json.loads(self.req('/api/v1/production-studio/cad-inspect',CAD)[1]);self.assertEqual(len(j['features']),2)
  p=json.loads(self.req('/api/v1/production-studio/cam-preview',{'job':j['suggested_job'],'operator_review_confirmed':True})[1]);self.assertIn('M30',p['gcode'])
 def test_bad_preview_rejected(self):
  with self.assertRaises(HTTPError) as err:self.req('/api/v1/production-studio/cam-preview',{'operator_review_confirmed':False,'job':{}})
  self.assertEqual(err.exception.code,400)
 def test_old_pages(self):
  for p in ['/','/workbench','/robotpaths','/manufacturing','/analytics-studio','/fries','/world3d']:
   with self.subTest(page=p):self.assertEqual(self.req(p)[0],200)

if __name__=='__main__':unittest.main()
