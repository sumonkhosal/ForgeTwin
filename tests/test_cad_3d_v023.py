"""3D target sampling, restricted surfacing and manual FreeCAD handoff regression."""
from __future__ import annotations
import base64
import hashlib
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from industrial_twin.cam_verify3d_v023 import verify
from industrial_twin.cam_surface_v023 import surface_preview
from industrial_twin.cam_freecad_v023 import export_handoff
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

ROOT=Path(__file__).resolve().parents[1]
def source(name):
    raw=(ROOT/name).read_bytes()
    return raw,{'format':'step','content_b64':base64.b64encode(raw).decode()}
PLATE,CAD=source('assets/cad/step/demonstration_pocket_plate.step')
SLOPE,SL_CAD=source('assets/cad/step/demo_shallow_slope.step')
JOB={'stock_mm':[180,120,20],'safe_z_mm':12,
     'operations':[{'type':'pocket','rect_mm':[50,39,62,38], 'tool_id':2,
                    'depth_mm':6,'stepdown_mm':2,'pattern':'raster'}]}

class CAD3DVerification(unittest.TestCase):
    def test_3d_target_comparison_real_cad_solid(self):
        r=verify({'cad':CAD,'job':JOB,'operator_review_confirmed':True,'pitch_mm':4})
        self.assertTrue(r['comparison_complete'])
        self.assertGreater(r['voxels_in_target'],0)
        self.assertGreater(r['voxels_removed'],0)
        self.assertGreater(r['estimated_remaining_excess_mm3'],0)
        self.assertEqual(r['grid'],[45,30,5])
        self.assertFalse(r['is_exact_boolean'])
        self.assertFalse(r['machine_ready'])
    def test_no_cut_outside_target_suggests_excess(self):
        bare={'stock_mm':[180,120,20],'operations':[{'type':'drill','tool_id':4,'points_mm':[[25,25]],'depth_mm':3}]}
        r=verify({'cad':CAD,'job':bare,'operator_review_confirmed':True,'pitch_mm':5})
        self.assertGreater(r['estimated_remaining_excess_mm3'],2000)
    def test_review_required(self):
        with self.assertRaisesRegex(ValueError,'operator review'):
            verify({'cad':CAD,'job':JOB})
    def test_sha_binding(self):
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            verify({'cad':CAD,'job':JOB,'operator_review_confirmed':True,'cad_sha256':'0'*64})
    def test_stock_alignment_required(self):
        wrong={'stock_mm':[120,100,20],'operations':[{'type':'drill','tool_id':4,'points_mm':[[15,15]],'depth_mm':4}]}
        with self.assertRaisesRegex(ValueError,'envelope must match'):
            verify({'cad':CAD,'job':wrong,'operator_review_confirmed':True})
    def test_bounded_voxel_grid(self):
        with self.assertRaisesRegex(ValueError,'36,000 voxels'):
            verify({'cad':CAD,'job':JOB,'operator_review_confirmed':True,'pitch_mm':1.5})
    def test_rejects_client_supplied_toolpath(self):
        with self.assertRaises(ValueError):
            verify({'cad':CAD,'job':{'toolpath':[{'mode':'G1','tool':2}]},'operator_review_confirmed':True})

class Gentle3DSurface(unittest.TestCase):
    def test_real_sloping_surface_3axis(self):
        r=surface_preview({'cad':SL_CAD,'rect_mm':[12,12,75,52],'spacing_mm':4,'operator_review_confirmed':True})
        self.assertTrue(r['surface_study_3d'])
        self.assertEqual(r['surface_samples'],[20,14])
        self.assertGreater(len(r['toolpath']),250)
        self.assertGreater(r['surface_height_range_below_top_mm'][1]-r['surface_height_range_below_top_mm'][0],2)
        self.assertIn('T3 M6',r['gcode'])
        self.assertFalse(r['machine_ready'])
    def test_surface_target_3d_compare(self):
        r=verify({'cad':SL_CAD,'surface_request':{'rect_mm':[12,12,75,52], 'spacing_mm':5},
                  'operator_review_confirmed':True,'pitch_mm':5})
        self.assertTrue(r['comparison_complete'])
        self.assertFalse(r['geometry_verified_to_tolerance'])
    def test_steep_wall_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'steep change'):
            surface_preview({'cad':CAD,'rect_mm':[45,35,72,45],'spacing_mm':4,'operator_review_confirmed':True})
    def test_surface_outside_stock_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'exceeds STEP'):
            surface_preview({'cad':SL_CAD,'rect_mm':[60,30,50,40], 'operator_review_confirmed':True})
    def test_no_surface_review_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'explicit'):
            surface_preview({'cad':SL_CAD,'rect_mm':[12,12,75,52]})

class FreeCADHandoff(unittest.TestCase):
    def test_handoff_has_exact_step_and_valid_checksums(self):
        r=export_handoff({'cad':CAD,'job':JOB,'operator_review_confirmed':True,
                          'cad_sha256':hashlib.sha256(PLATE).hexdigest()})
        self.assertFalse(r['postprocess_supported'])
        self.assertFalse(r['machine_ready'])
        with zipfile.ZipFile(io.BytesIO(base64.b64decode(r['content_b64']))) as z:
            names=z.namelist()
            self.assertEqual(set(names),{'model.step','setup.json','open_in_freecad.FCMacro','README_FIRST.txt','SHA256SUMS.txt'})
            self.assertEqual(z.read('model.step'),PLATE)
            self.assertFalse(json.loads(z.read('setup.json'))['freecad_job_created'])
            self.assertIn('manually',z.read('README_FIRST.txt').decode())
            self.assertNotIn('Path.Post',z.read('open_in_freecad.FCMacro').decode())
            for line in z.read('SHA256SUMS.txt').decode().splitlines():
                h,filename=line.split('  ')
                self.assertEqual(h,hashlib.sha256(z.read(filename)).hexdigest())
    def test_freecad_requires_review_and_matching_stock(self):
        with self.assertRaisesRegex(ValueError,'review'):
            export_handoff({'cad':CAD,'job':JOB})
        mismatch={'stock_mm':[100,80,12],'operations':[{'type':'drill','tool_id':4,'points_mm':[[20,20]],'depth_mm':5}]}
        with self.assertRaisesRegex(ValueError,'stock disagree'):
            export_handoff({'cad':CAD,'job':mismatch,'operator_review_confirmed':True})

class CAMV023HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
        cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thr=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thr.start()
        cls.base=f'http://127.0.0.1:{cls.srv.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();cls.srv.server_close();cls.thr.join(timeout=2);cls.rt.close();cls.tmp.cleanup()
    @classmethod
    def req(cls,path,body=None):
        data=json.dumps(body).encode() if body is not None else None
        rq=Request(cls.base+path,data=data,headers={'Content-Type':'application/json'} if data else {},method='POST' if data else 'GET')
        with urlopen(rq,timeout=45) as resp:return json.load(resp)
    def test_surface_demo_and_preview(self):
        demo=self.req('/api/v1/cam/surface-demo')
        self.assertEqual(base64.b64decode(demo['content_b64']),SLOPE)
        r=self.req('/api/v1/cam/surface-study',{'cad':demo,'rect_mm':[12,12,75,52],
                                                  'operator_review_confirmed':True})
        self.assertTrue(r['surface_study_3d'])
    def test_3d_verify_and_handoff_routes(self):
        r=self.req('/api/v1/cam/verify-3d',{'cad':CAD,'job':JOB,'operator_review_confirmed':True,'pitch_mm':5})
        self.assertTrue(r['comparison_complete'])
        r=self.req('/api/v1/cam/freecad-handoff',{'cad':CAD,'job':JOB,'operator_review_confirmed':True})
        self.assertEqual(r['filename'],'ForgeTwin_FreeCAD_Review_Handoff.zip')
    def test_cannot_post_without_review(self):
        with self.assertRaises(HTTPError) as err:
            self.req('/api/v1/cam/verify-3d',{'cad':CAD,'job':JOB})
        self.assertEqual(err.exception.code,400)
    def test_ui_contract(self):
        ui=(ROOT/'src/industrial_twin/static/manufacturing.html').read_text()
        js=(ROOT/'src/industrial_twin/static/manufacturing.js').read_text()
        for item in ('id="nxVoxelCanvas"','id="nxSurfaceBuild"','id="nxFreeCAD"','id="nxRunVerify3D"'):
            self.assertIn(item,ui)
        for ep in ('/api/v1/cam/verify-3d','/api/v1/cam/surface-study','/api/v1/cam/freecad-handoff'):
            self.assertIn(ep,js)

if __name__=='__main__':unittest.main()
