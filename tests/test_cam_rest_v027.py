"""v0.27 planar, bounded, NON-machine-ready corner cleanup coverage checks."""
from __future__ import annotations
import copy, json, tempfile, threading, unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from industrial_twin.cam_v013 import run_cam
from industrial_twin.cam_rest_v027 import build_corner_rest
from industrial_twin.cam_process_v026 import preview_process, compare_processes
from industrial_twin.smart_cam_v020 import plan_and_preview
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

STOCK=[180,120,20]
RECT=[38,25,90,62]
ROUGH={'type':'pocket','tool_id':2,'rect_mm':RECT,'depth_mm':6,'stepdown_mm':2,'pattern':'raster','stepover_pct':45}
REQUEST={'stock_mm':STOCK,'safe_z_mm':12,'features':[{'type':'pocket','rect_mm':RECT,'depth_mm':6}],}

class RestrictedRestModel(unittest.TestCase):
    def test_bounded_rest_has_positive_modeled_reduction_and_leftover(self):
        rest,e=build_corner_rest(ROUGH,stock_mm=STOCK)
        self.assertEqual(rest['type'],'rest_pocket')
        self.assertEqual((e['rough_tool_id'],e['detail_tool_id']),(2,1))
        self.assertGreater(e['modeled_leftover_before_mm3'],e['modeled_leftover_after_mm3'])
        self.assertGreater(e['modeled_leftover_after_mm3'],0)
        self.assertGreater(e['modeled_unreachable_with_detail_tool_mm3'],0)
        self.assertFalse(e['machine_ready'])
        self.assertFalse(e['physical_stock_verified'])
        self.assertAlmostEqual(e['modeled_leftover_before_mm3']-e['modeled_leftover_after_mm3'],e['modeled_residual_reduction_mm3'],delta=.0003)

    def test_only_short_diagonal_strokes_and_matching_depth_slices(self):
        op,e=build_corner_rest(ROUGH,stock_mm=STOCK)
        self.assertEqual(len(e['depth_slices']),3)
        self.assertEqual(e['cleanup_strokes'],len(op['paths']))
        self.assertLessEqual(len(op['paths']),12)
        self.assertEqual(sorted(set(p['depth_mm'] for p in op['paths'])),[2,4,6])
        for p in op['paths']:
            a,b=p['points_mm']
            self.assertLessEqual(sum((u-v)**2 for u,v in zip(a,b)),8.0001)
            self.assertIn(a[0],[RECT[0]+5, RECT[0]+RECT[2]-5])
            self.assertIn(b[0],[RECT[0]+3, RECT[0]+RECT[2]-3])

    def test_generates_preflight_passed_reference_path(self):
        req={**REQUEST,'pocket_stages':'rough_rest'}
        r=plan_and_preview(req)
        self.assertEqual([p['type'] for p in r['suggested_job']['operations']],['pocket','rest_pocket'])
        self.assertTrue(r['nc_preflight']['syntax_subset_passed'])
        self.assertEqual(len(r['rest_evidence']),1)
        self.assertFalse(r['machine_ready'])
        self.assertTrue(any('stock' in a.lower() for a in r['assumptions']))
        for m in r['toolpath']:
            if m['mode']=='G0' and m['from_mm'][:2]!=m['to_mm'][:2]:
                self.assertGreaterEqual(m['to_mm'][2],r['safe_z_mm']-1e-8)
                self.assertGreaterEqual(m['from_mm'][2],r['safe_z_mm']-1e-8)

    def test_process_alternative_avoids_full_area_second_sweep(self):
        full=preview_process({'request':REQUEST,'candidate_id':'two_tool_detail'})
        rest=preview_process({'request':REQUEST,'candidate_id':'corner_rest'})
        self.assertEqual(rest['suggested_job']['operations'][1]['type'],'rest_pocket')
        self.assertLess(rest['estimated_cycle_s'],full['estimated_cycle_s'])
        self.assertLess(len(rest['toolpath']),len(full['toolpath']))
        self.assertFalse(rest['process_study']['detail_operation_is_rest_machining'])
        self.assertTrue(rest['process_study']['restricted_stock_scored_corner_cleanup'])
        self.assertEqual(full['rest_evidence'],[])

    def test_slow_assumption_changes_time_not_geometry(self):
        a=preview_process({'request':REQUEST,'candidate_id':'corner_rest'})
        b=preview_process({'request':REQUEST,'candidate_id':'corner_rest_slow'})
        self.assertGreater(b['process_study']['timing']['modeled_total_s'],a['process_study']['timing']['modeled_total_s'])
        self.assertEqual(a['rest_evidence'],b['rest_evidence'])

    def test_comparison_has_seven_explicitly_labeled_candidates(self):
        r=compare_processes({'request':REQUEST})
        self.assertEqual(len(r['candidates']),7)
        rest=next(x for x in r['candidates'] if x['id']=='corner_rest')
        self.assertTrue(rest['available'])
        self.assertEqual(len(rest['rest_evidence']),1)
        self.assertFalse(r['machine_ready'])
        self.assertTrue(any('do NOT implement general rest milling' in v for v in r['warnings']))

    def test_original_pipeline_and_request_unchanged(self):
        req=copy.deepcopy(REQUEST)
        baseline=plan_and_preview(req)
        candidate=preview_process({'request':req,'candidate_id':'original'})
        self.assertEqual(req,REQUEST)
        self.assertEqual(baseline['gcode'],candidate['gcode'])
        self.assertEqual(baseline['toolpath'],candidate['toolpath'])

    def test_geometry_scoring_deterministic(self):
        one=build_corner_rest(ROUGH,stock_mm=STOCK)
        two=build_corner_rest(ROUGH,stock_mm=STOCK)
        self.assertEqual(one,two)

    def test_unfit_geometry_marked_unavailable(self):
        req={'features':[{'type':'pocket','rect_mm':[28,24,9,40],'depth_mm':3}]}
        response=compare_processes({'request':req})
        for name in ('corner_rest','corner_rest_slow'):
            entry=next(x for x in response['candidates'] if x['id']==name)
            self.assertFalse(entry['available'])
            self.assertIn('Ø10',entry['reason'])

    def test_invalid_rough_tool_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Ø10'):
            build_corner_rest({**ROUGH,'tool_id':1},stock_mm=STOCK)

    def test_fixtures_and_operator_cad_review_still_gate(self):
        with self.assertRaisesRegex(ValueError,'confirmation'):
            plan_and_preview({**REQUEST,'cad_source':True,'pocket_stages':'rough_rest'})
        with self.assertRaisesRegex(ValueError,'keepout'):
            plan_and_preview({**REQUEST,'pocket_stages':'rough_rest','fixture_keepouts':[{'rect_mm':[45,28,8,8],'top_z_mm':5}]})

    def test_injected_rest_tool_and_invalid_stroke_rejected(self):
        op,_=build_corner_rest(ROUGH,stock_mm=STOCK)
        with self.assertRaisesRegex(ValueError,'Ø6'):
            run_cam({'stock_mm':STOCK,'operations':[ROUGH,{**op,'tool_id':2}]})
        malicious=copy.deepcopy(op)
        malicious['paths'][0]['points_mm'][1]=[155,110]
        with self.assertRaisesRegex(ValueError,'short corner diagonal'):
            run_cam({'stock_mm':STOCK,'operations':[ROUGH,malicious]})

    def test_repeat_and_unbounded_paths_rejected(self):
        op,_=build_corner_rest(ROUGH,stock_mm=STOCK)
        with self.assertRaisesRegex(ValueError,'Repeated'):
            run_cam({'stock_mm':STOCK,'operations':[ROUGH,{**op,'paths':[op['paths'][0]]*2}]})
        with self.assertRaisesRegex(ValueError,'1..320'):
            run_cam({'stock_mm':STOCK,'operations':[ROUGH,{**op,'paths':op['paths']*35}]})

    def test_two_pockets_each_get_traced_evidence(self):
        req={**REQUEST,'pocket_stages':'rough_rest','features':REQUEST['features']+[
            {'type':'pocket','rect_mm':[55,90,45,20],'depth_mm':2}]}
        response=plan_and_preview(req)
        self.assertEqual(len(response['rest_evidence']),2)
        self.assertEqual(sum(o['type']=='rest_pocket' for o in response['suggested_job']['operations']),2)
        self.assertEqual({row['feature'] for row in response['rest_evidence']},{1,2})

    def test_stock_grid_accepts_generated_rest_operation(self):
        from industrial_twin.cam_stock_v022 import simulate
        response=plan_and_preview({**REQUEST,'pocket_stages':'rough_rest'})
        grid=simulate({'job':response['suggested_job'],'resolution_mm':3})
        self.assertGreater(grid['estimated_removed_volume_mm3'],0)
        self.assertFalse(grid['machine_ready'])

class RestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=5)
        cls.runtime.close();cls.temp.cleanup()
    def post(self,path,data):
        req=Request(self.url+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=20) as res:return json.load(res)
    def test_rest_process_preview_live_http(self):
        result=self.post('/api/v1/cam/process-preview',{'request':REQUEST,'candidate_id':'corner_rest'})
        self.assertEqual(result['suggested_job']['operations'][1]['type'],'rest_pocket')
        self.assertTrue(result['rest_evidence'])
        self.assertFalse(result['machine_ready'])
    def test_comparison_live_http_lists_rest(self):
        r=self.post('/api/v1/cam/compare-processes',{'request':REQUEST})
        self.assertEqual(len(r['candidates']),7)
        self.assertIn('corner_rest',[x['id'] for x in r['candidates']])
    def test_ui_rest_panel_is_present(self):
        with urlopen(self.url+'/manufacturing',timeout=5) as res:html=res.read().decode()
        with urlopen(self.url+'/manufacturing.js',timeout=5) as res:js=res.read().decode()
        self.assertIn('nxRestEvidence',html)
        self.assertIn('modeled_leftover_after_mm3',js)

if __name__=='__main__':unittest.main()
