"""Regression coverage for v0.24 bounded BRep/holder/FreeCAD draft features."""
from __future__ import annotations
import ast, base64, hashlib, io, json, tempfile, threading, unittest, zipfile
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from industrial_twin.cam_solid_v024 import compare, _volume
from industrial_twin.cam_verify3d_v023 import load_step_single_solid
from industrial_twin.cam_clearance_v024 import screen
from industrial_twin.cam_freecad_bridge_v024 import export_bridge, validate_receipt
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

ROOT=Path(__file__).resolve().parents[1]
PART=(ROOT/'assets/cad/step/demonstration_pocket_plate.step').read_bytes()
CAD={'format':'step','content_b64':base64.b64encode(PART).decode()}
JOB={'stock_mm':[180,120,20],'safe_z_mm':12,
     'operations':[{'type':'drill','tool_id':4,'points_mm':[[20,20]],'depth_mm':5}]}
BASE={'cad':CAD,'job':JOB,'operator_review_confirmed':True,
      'cad_sha256':hashlib.sha256(PART).hexdigest()}
PROFILE={'4':{'holder_diameter_mm':34,'holder_length_mm':35,'stickout_mm':15}}

class SolidComparisons(unittest.TestCase):
    def test_actual_occ_boolean_is_not_voxel(self):
        r=compare(BASE)
        self.assertTrue(r['brep_boolean_complete'])
        self.assertEqual(r['stock_volume_mm3'],432000.)
        self.assertGreater(r['removed_volume_mm3'],95)
        self.assertGreater(r['uncut_excess_mm3'],1000)
        self.assertGreater(r['overcut_into_target_mm3'],0)
        self.assertEqual(r['cutting_segments_evaluated'],1)
        self.assertFalse(r['machine_ready'])
        self.assertTrue(r['exact_boolean_of_idealized_tool'])
        self.assertFalse(r['exact_real_tool_or_machine_simulation'])
    def test_rejects_unreviewed_invalid_stock_and_mismatched_source(self):
        with self.assertRaisesRegex(ValueError,'review'):compare({**BASE,'operator_review_confirmed':False})
        with self.assertRaisesRegex(ValueError,'envelope'):compare({**BASE,'job':{**JOB,'stock_mm':[100,80,20]}})
        with self.assertRaisesRegex(ValueError,'fingerprint'):compare({**BASE,'cad_sha256':'0'*64})
    def test_rejects_ball_nose(self):
        j={'stock_mm':[180,120,20], 'operations':[{'type':'face','tool_id':3,'rect_mm':[30,30,30,30],'depth_mm':2}]}
        with self.assertRaisesRegex(ValueError,'ball cutters unsupported'):compare({**BASE,'job':j})
    def test_rejects_overlarge_operation(self):
        j={'stock_mm':[180,120,20], 'operations':[{'type':'pocket','tool_id':1,'rect_mm':[12,12,150,80], 'depth_mm':10,'stepdown_mm':.4,'stepover_pct':10}]}
        with self.assertRaisesRegex(ValueError,'limited to'):compare({**BASE,'job':j})

class HolderScreening(unittest.TestCase):
    def test_holder_flag_with_fixture_near_path(self):
        job={**JOB,'fixture_keepouts':[{'rect_mm':[33,17,10,10],'top_z_mm':30}]}
        r=screen({'job':job,'operator_review_confirmed':True,'tool_envelopes':PROFILE})
        self.assertEqual(r['screening_status'],'POTENTIAL_INTERFERENCE')
        self.assertGreater(r['holder_fixture_flags_count'],0)
        self.assertFalse(r['collision_free_certified'])
    def test_missing_fixtures_explicitly_unknown(self):
        r=screen({'job':JOB,'operator_review_confirmed':True,'tool_envelopes':PROFILE})
        self.assertEqual(r['screening_status'],'NO_FIXTURES_DECLARED')
        self.assertFalse(r['machine_ready'])
    def test_step_holder_vs_part_flags_short_stickout(self):
        r=screen({'job':JOB,'cad':CAD,'cad_sha256':BASE['cad_sha256'],
                  'operator_review_confirmed':True,'tool_envelopes':{'4':{
                  'holder_diameter_mm':34,'holder_length_mm':35,'stickout_mm':2}}})
        self.assertGreater(r['holder_part_flags_count'],0)
        self.assertEqual(r['screening_status'],'POTENTIAL_INTERFERENCE')
        self.assertTrue(r['cad_target_fingerprint_validated'])
    def test_step_holder_check_clear_with_long_stickout(self):
        r=screen({'job':JOB,'cad':CAD,'operator_review_confirmed':True,'tool_envelopes':PROFILE})
        self.assertEqual(r['holder_part_flags_count'],0)
        self.assertEqual(r['holder_part_check_status'],'SAMPLED_HOLDER_SOLID_SWEEPS')
    def test_missing_profile_fails_closed(self):
        with self.assertRaisesRegex(ValueError,'profiles'):screen({'job':JOB,'operator_review_confirmed':True})
        with self.assertRaisesRegex(ValueError,'Missing explicit'):screen({'job':JOB,'operator_review_confirmed':True,'tool_envelopes':{'2':PROFILE['4']}})
    def test_holder_profile_changes_result(self):
        job={**JOB,'fixture_keepouts':[{'rect_mm':[33,17,10,10],'top_z_mm':30}]}
        profile={'4':{'holder_diameter_mm':7,'holder_length_mm':20,'stickout_mm':40}}
        r=screen({'job':job,'operator_review_confirmed':True,'tool_envelopes':profile})
        self.assertEqual(r['holder_fixture_flags_count'],0)

class FreeCADBridge(unittest.TestCase):
    def bridge(self):
        r=export_bridge(BASE)
        z=zipfile.ZipFile(io.BytesIO(base64.b64decode(r['content_b64'])))
        return r,z
    def test_export_contains_macro_setup_and_integrity(self):
        r,z=self.bridge()
        self.assertIn('create_cam_job_in_freecad.FCMacro',z.namelist())
        setup=json.loads(z.read('setup.json'))
        self.assertEqual(setup['setup_fingerprint'],r['setup_fingerprint'])
        self.assertFalse(setup['freecad_job_created'])
        self.assertEqual(z.read('model.step'),PART)
        macro=z.read('create_cam_job_in_freecad.FCMacro').decode()
        ast.parse(macro)
        self.assertIn('PathJob.Create',macro)
        self.assertIn('freecad_runtime_receipt.json',macro)
        self.assertNotIn('Path.Post',macro)
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            sha,path=line.split('  ')
            self.assertEqual(hashlib.sha256(z.read(path)).hexdigest(),sha)
    def test_receipt_is_consistent_but_not_authenticated(self):
        r,z=self.bridge()
        receipt={'schema_version':'forgetwin-freecad-receipt-v024',
                 'source_sha256':BASE['cad_sha256'],'setup_fingerprint':r['setup_fingerprint'],
                 'import_success':True,'job_created':True,'freecad_version':'1.1',
                 'imported_bounds_mm':load_step_single_solid(PART)[1],
                 'imported_volume_mm3':_volume(load_step_single_solid(PART)[0])}
        check=validate_receipt({**BASE,'receipt':receipt})
        self.assertTrue(check['receipt_consistent'])
        self.assertFalse(check['receipt_is_authenticated'])
        self.assertFalse(check['machine_ready'])
        check=validate_receipt({**BASE,'receipt':{**receipt,'setup_fingerprint':'0'*64}})
        self.assertFalse(check['receipt_consistent'])
        check=validate_receipt({**BASE,'receipt':{**receipt,'job_created':False}})
        self.assertFalse(check['receipt_consistent'])
        check=validate_receipt({**BASE,'receipt':{**receipt,'imported_volume_mm3':1}})
        self.assertFalse(check['receipt_consistent'])
        self.assertFalse(check['reported_cad_volume_match'])
        check=validate_receipt({**BASE,'receipt':{**receipt,'imported_bounds_mm':[0,0,0,1,1,1]}})
        self.assertFalse(check['receipt_consistent'])

    def test_bridge_requires_review(self):
        with self.assertRaisesRegex(ValueError,'review'):export_bridge({**BASE,'operator_review_confirmed':False})

class NewHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False)
        cls.srv=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
        cls.url='http://127.0.0.1:'+str(cls.srv.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown();cls.srv.server_close();cls.thread.join(timeout=3);cls.rt.close();cls.tmp.cleanup()
    def post(self,route,body):
        request=Request(self.url+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST')
        with urlopen(request,timeout=45) as response:return json.load(response)
    def test_solid_and_clearance_routes(self):
        r=self.post('/api/v1/cam/verify-solid',BASE)
        self.assertTrue(r['brep_boolean_complete'])
        r=self.post('/api/v1/cam/check-clearance',{'job':JOB,'operator_review_confirmed':True,'tool_envelopes':PROFILE})
        self.assertEqual(r['screening_status'],'NO_FIXTURES_DECLARED')
    def test_bridge_and_receipt_routes(self):
        r=self.post('/api/v1/cam/freecad-job-draft',BASE)
        receipt={'schema_version':'forgetwin-freecad-receipt-v024',
            'source_sha256':BASE['cad_sha256'],'setup_fingerprint':r['setup_fingerprint'],
            'job_created':True,'import_success':True,
            'imported_bounds_mm':load_step_single_solid(PART)[1],
            'imported_volume_mm3':_volume(load_step_single_solid(PART)[0])}
        check=self.post('/api/v1/cam/freecad-receipt-check',{**BASE,'receipt':receipt})
        self.assertTrue(check['receipt_consistent'])
    def test_review_gate_route(self):
        with self.assertRaises(HTTPError) as ctx:self.post('/api/v1/cam/verify-solid',{**BASE,'operator_review_confirmed':False})
        self.assertEqual(ctx.exception.code,400)
    def test_ui_is_wired(self):
        html=(ROOT/'src/industrial_twin/static/manufacturing.html').read_text()
        js=(ROOT/'src/industrial_twin/static/manufacturing.js').read_text()
        for token in ('nxRunSolid','nxHolderDia','nxFreeCADBridge','nxFreecadReceiptFile'):
            self.assertIn('id="'+token+'"',html)
        for route in ('verify-solid','check-clearance','freecad-job-draft','freecad-receipt-check'):
            self.assertIn('/api/v1/cam/'+route,js)

if __name__=='__main__':unittest.main()
