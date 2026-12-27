"""Smart CAM v0.20 regression: simulation and fail-closed boundaries."""
import json
import threading
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from industrial_twin.cam_v013 import run_cam
from industrial_twin.smart_cam_v020 import plan_and_preview
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

SAMPLE = {'stock_mm':[180,120,20], 'safe_z_mm':12, 'features':[
    {'type':'hole','x_mm':35,'y_mm':35,'diameter_mm':5,'depth_mm':8},
    {'type':'pocket','x_mm':55,'y_mm':30,'width_mm':45,'height_mm':50,'depth_mm':5},
    {'type':'hole','x_mm':140,'y_mm':80,'diameter_mm':5,'depth_mm':8},
    {'type':'face','x_mm':15,'y_mm':15,'width_mm':145,'height_mm':85,'depth_mm':.5},
    {'type':'contour','x_mm':22,'y_mm':20,'width_mm':135,'height_mm':88,'depth_mm':4},
]}

class SmartPlannerTests(unittest.TestCase):
 def test_stages_and_drill_merging(self):
  r=plan_and_preview(SAMPLE)
  self.assertEqual([p['kind'] for p in r['process_plan']],['face','pocket','drill','contour'])
  self.assertEqual(r['process_plan'][2]['source_features'],[1,3])
  self.assertEqual(len(r['suggested_job']['operations'][2]['points_mm']),2)
  self.assertEqual(r['schema_version'],'forgetwin-smart-cam-020')
 def test_pocket_is_multipass_and_safe_horizontal_rapids(self):
  r=plan_and_preview(SAMPLE)
  self.assertTrue(any(p['kind']=='pocket' for p in r['process_plan']))
  self.assertTrue(any(abs(m['to_mm'][2]+5)<1e-8 for m in r['toolpath']))
  for m in r['toolpath']:
   if m['mode']=='G0' and m['to_mm'][:2]!=m['from_mm'][:2]:
    self.assertGreaterEqual(m['from_mm'][2],12)
    self.assertGreaterEqual(m['to_mm'][2],12)
 def test_repeatable_and_unverified(self):
  a=plan_and_preview(SAMPLE);b=plan_and_preview(SAMPLE)
  self.assertEqual(a,b)
  self.assertFalse(a['validated_for_machine']);self.assertFalse(a['machine_ready'])
  self.assertFalse(a['nc_preflight']['controller_validated'])
  self.assertTrue(a['nc_preflight']['syntax_subset_passed'])
  self.assertIn('M30',a['gcode'])
 def test_best_route_not_slower_than_phase_baseline(self):
  a=plan_and_preview(SAMPLE)
  self.assertLessEqual(a['estimated_cycle_s'],a['baseline_cycle_s'])
  self.assertGreaterEqual(a['time_saving_s'],0)
 def test_standard_preserves_phase(self):
  j=dict(SAMPLE);j['strategy']='standard';r=plan_and_preview(j)
  self.assertEqual(r['selected_strategy'],'stage-constrained feature ordering')
 def test_review_required_for_cad(self):
  j=dict(SAMPLE);j['cad_source']=True
  with self.assertRaisesRegex(ValueError,'confirmation'):plan_and_preview(j)
  j['operator_review_confirmed']=True
  self.assertTrue(plan_and_preview(j)['cad_source'])
 def test_unsupported_bore_refused(self):
  j={'features':[{'type':'hole','diameter_mm':6,'x_mm':40,'y_mm':40}]}
  with self.assertRaisesRegex(ValueError,'no matching drill'):plan_and_preview(j)
 def test_pocket_too_narrow_refused(self):
  j={'features':[{'type':'pocket','rect_mm':[20,20,4,30]}]}
  with self.assertRaisesRegex(ValueError,'narrower'):plan_and_preview(j)
 def test_contour_near_edge_refused(self):
  j={'features':[{'type':'contour','rect_mm':[1,1,60,50]}]}
  with self.assertRaisesRegex(ValueError,'margin'):plan_and_preview(j)
 def test_fixture_away_from_path(self):
  j=dict(SAMPLE);j['fixture_keepouts']=[{'rect_mm':[168,105,7,7],'top_z_mm':8}]
  self.assertEqual(len(plan_and_preview(j)['fixture_keepouts']),1)
 def test_fixture_blocked(self):
  j=dict(SAMPLE);j['fixture_keepouts']=[{'rect_mm':[31,31,8,8],'top_z_mm':8}]
  with self.assertRaisesRegex(ValueError,'keepout'):plan_and_preview(j)
 def test_invalid_numeric_nan(self):
  j=dict(SAMPLE);j['safe_z_mm']=float('nan')
  with self.assertRaises(ValueError):plan_and_preview(j)
 def test_no_arbitrary_code_injection(self):
  j={'features':[{'type':'hole','diameter_mm':5,'x_mm':35,'y_mm':35,'depth_mm':4,'gcode':'M98 P123'}]}
  r=plan_and_preview(j)
  self.assertNotIn('M98',r['gcode'])

class SmartCAMHTTP(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
  cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=4);cls.rt.close();cls.temp.cleanup()
 def test_endpoint(self):
  body=json.dumps(SAMPLE).encode();req=Request(self.base+'/api/v1/cam/smart-plan',data=body,headers={'Content-Type':'application/json'})
  with urlopen(req,timeout=15) as res:
   r=json.load(res)
  self.assertGreater(r['estimated_cycle_s'],0)
  self.assertFalse(r['machine_ready'])
 def test_html_builder(self):
  with urlopen(self.base+'/manufacturing') as res:html=res.read().decode()
  for token in ['runSmartCAM','camFeatureList','smartInspectCAD','SMART CAM / v0.20']:
   self.assertIn(token,html)
 def test_rejected_request(self):
  body=json.dumps({'features':[]}).encode();req=Request(self.base+'/api/v1/cam/smart-plan',data=body,headers={'Content-Type':'application/json'})
  with self.assertRaises(HTTPError) as ctx:urlopen(req,timeout=15)
  self.assertEqual(ctx.exception.code,400)

if __name__=='__main__':unittest.main()
