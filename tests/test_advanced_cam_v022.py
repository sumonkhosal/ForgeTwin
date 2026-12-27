"""v0.22 restricted, conservatively validated CAD + CAM + grid regression checks."""
from __future__ import annotations
import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError

from industrial_twin.cam_cad_v022 import analyze
from industrial_twin.cam_stock_v022 import simulate
from industrial_twin.smart_cam_v020 import plan_and_preview
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

ROOT=Path(__file__).resolve().parents[1]
CAD={'format':'step','content_b64':base64.b64encode((ROOT/'assets/cad/step/demonstration_pocket_plate.step').read_bytes()).decode()}

class CADTopologyRecognition(unittest.TestCase):
 def test_synthetic_topology_candidates(self):
  r=analyze(CAD)
  self.assertEqual(r['status'],'REVIEW_REQUIRED')
  self.assertTrue(r['topology_valid'])
  self.assertEqual(r['solids'],1)
  self.assertEqual(r['dimensions_mm'],[180,120,20])
  pocket=[f for f in r['features'] if f['type']=='top_rectangular_pocket_candidate']
  self.assertEqual(len(pocket),1)
  self.assertEqual(pocket[0]['rect_mm'],[50,39,62,38])
  self.assertEqual(pocket[0]['depth_mm'],6)
  self.assertEqual(sum(f['type']=='through_z_hole_candidate' for f in r['features']),3)
  self.assertEqual(sum(f['type']=='blind_z_hole_candidate' for f in r['features']),1)
  self.assertFalse(r['machine_ready'])
 def test_old_plate_works_with_new_inspector(self):
  data=ROOT/'assets/cad/step/sample_plate_two_holes.step'
  r=analyze({'format':'step','content_b64':base64.b64encode(data.read_bytes()).decode()})
  self.assertEqual(len(r['features']),2)
  self.assertEqual(r['dimensions_mm'],[100,70,15])
 def test_stl_rejected_for_exact_topology(self):
  with self.assertRaisesRegex(ValueError,'requires STEP'):
   analyze({'format':'stl','content_b64':CAD['content_b64']})
 def test_bogus_step_rejected(self):
  with self.assertRaises(ValueError):analyze({'format':'step','content_b64':base64.b64encode(b'garbage'*20).decode()})
 def test_app_still_requires_operator_review(self):
  r=analyze(CAD);self.assertTrue(r['review_required'])
  job={'stock_mm':r['dimensions_mm'],'cad_source':True,'features':[{'type':'pocket','rect_mm':r['features'][0]['rect_mm'],'depth_mm':6,'pattern':'offset'}]}
  with self.assertRaisesRegex(ValueError,'explicit user confirmation'):plan_and_preview(job)
  job['operator_review_confirmed']=True
  out=plan_and_preview(job)
  self.assertFalse(out['machine_ready'])
  self.assertTrue(out['nc_preflight']['syntax_subset_passed'])

class MillingAndGrid(unittest.TestCase):
 def pocket(self,pattern):return {'stock_mm':[100,80,12],'operations':[{'type':'pocket','tool_id':2,'rect_mm':[20,20,60,40], 'depth_mm':5,'stepdown_mm':2,'stepover_pct':45,'pattern':pattern}]}
 def test_two_real_patterns_produce_distinct_paths(self):
  a=simulate({'job':self.pocket('raster'),'resolution_mm':2})
  b=simulate({'job':self.pocket('offset'),'resolution_mm':2})
  self.assertGreater(a['estimated_removed_volume_mm3'],0)
  self.assertGreater(b['estimated_removed_volume_mm3'],0)
  # Both strategies can clear the same pixels, while their toolpath strategy differs.
  from industrial_twin.cam_v013 import run_cam
  self.assertNotEqual(run_cam(self.pocket('raster'))['toolpath'],run_cam(self.pocket('offset'))['toolpath'])
 def test_zero_cutting_volume_without_depth_below_stock_top(self):
  out=simulate({'job':self.pocket('raster'),'resolution_mm':2})
  self.assertTrue(out['estimated_removed_pct']<100)
  self.assertEqual(out['max_grid_depth_mm'],5)
  self.assertFalse(out['is_cad_boolean'])
 def test_invalid_strategy_fails_closed(self):
  bad=self.pocket('unexpected')
  with self.assertRaisesRegex(ValueError,'pattern'):simulate({'job':bad})
 def test_invalid_large_grid_fails(self):
  with self.assertRaisesRegex(ValueError,'24,000'):
   job=self.pocket('offset');job['stock_mm']=[180,120,12]
   simulate({'job':job,'resolution_mm':.75})
 def test_rapid_moves_do_not_remove_stock(self):
  out=simulate({'job':{'stock_mm':[100,80,12], 'operations':[{'type':'drill','tool_id':4,'points_mm':[[30,30]],'depth_mm':6}]}, 'resolution_mm':1})
  self.assertGreater(out['estimated_removed_volume_mm3'],70)
  self.assertLess(out['estimated_removed_volume_mm3'],200)
  self.assertEqual(out['max_grid_depth_mm'],6)
 def test_smart_plan_preserves_offset_choice(self):
  r=plan_and_preview({'stock_mm':[100,80,12], 'features':[{'type':'pocket','rect_mm':[20,20,50,38],'depth_mm':5,'pattern':'offset'}]})
  self.assertEqual(r['suggested_job']['operations'][0]['pattern'],'offset')
 def test_invalid_pattern_on_hole_rejected(self):
  with self.assertRaisesRegex(ValueError,'pocket pattern'):
   plan_and_preview({'features':[{'type':'hole','x_mm':30,'y_mm':30,'depth_mm':6,'diameter_mm':5,'pattern':'offset'}]})
 def test_static_ui_contract(self):
  h=(ROOT/'src/industrial_twin/static/manufacturing.html').read_text()
  js=(ROOT/'src/industrial_twin/static/manufacturing.js').read_text()
  for key in ('id="nxStockCanvas"','id="smartPocketCAD"','id="nxOpPattern"','id="camPocketPattern"','id="nxRunStock"'):
   self.assertIn(key,h)
  self.assertIn('/api/v1/cam/cad-analyze',js)
  self.assertIn('/api/v1/cam/stock-preview',js)
  self.assertIn('operator_review_confirmed',js)

class CAMHTTP(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
  cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
  cls.base=f'http://127.0.0.1:{cls.srv.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.srv.shutdown();cls.srv.server_close();cls.thread.join(timeout=2);cls.rt.close();cls.tmp.cleanup()
 def req(self,path,body=None):
  data=json.dumps(body).encode() if body is not None else None
  req=Request(self.base+path,data=data,headers={'Content-Type':'application/json'} if data else {},method='POST' if data else 'GET')
  with urlopen(req,timeout=30) as f:return json.load(f)
 def test_demo_step_is_analyzable_via_api(self):
  demo=self.req('/api/v1/cam/demo-step')
  r=self.req('/api/v1/cam/cad-analyze',demo)
  self.assertEqual(r['supported_count'],5)
  self.assertEqual(sum(f['type']=='top_rectangular_pocket_candidate' for f in r['features']),1)
 def test_stock_preview_endpoint_is_bounded(self):
  result=self.req('/api/v1/cam/stock-preview',{'job':{'stock_mm':[100,80,12],'operations':[{'type':'drill','tool_id':4,'points_mm':[[30,30]],'depth_mm':6}]},'resolution_mm':2})
  self.assertFalse(result['machine_ready'])
  self.assertEqual(result['width_cells'],50)
 def test_cannot_inject_raw_toolpath_as_job(self):
  with self.assertRaises(HTTPError) as ex:self.req('/api/v1/cam/stock-preview',{'job':{'toolpath':[{'mode':'G1'}]}})
  self.assertEqual(ex.exception.code,400)

if __name__=='__main__':unittest.main()
