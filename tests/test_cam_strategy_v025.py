"""v0.25 strategy lab tests. All outputs are simulation-only."""
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.cam_strategy_v025 import compare_strategies, preview_variant
from industrial_twin.cam_v013 import run_cam
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

BASE = {
    'stock_mm': [180, 120, 20], 'safe_z_mm': 12,
    'features': [
        {'type':'pocket','x_mm':42,'y_mm':28,'width_mm':70,'height_mm':50,'depth_mm':6},
        {'type':'hole','x_mm':146,'y_mm':74,'diameter_mm':5,'depth_mm':8},
    ],
}

class StrategyEngine(unittest.TestCase):
    def test_each_pattern_in_engine_and_safe_horizontal_rapids(self):
        for pattern in ('raster','raster_y','offset','oneway_x'):
            with self.subTest(pattern=pattern):
                job={'stock_mm':[180,120,20],'safe_z_mm':12,'operations':[
                    {'type':'pocket','tool_id':1,'rect_mm':[42,28,70,50],
                     'depth_mm':6,'stepdown_mm':2,'stepover_pct':45,'pattern':pattern}]}
                result=run_cam(job)
                self.assertGreater(result['estimated_cycle_s'],0)
                for motion in result['toolpath']:
                    if motion['mode']=='G0' and motion['from_mm'][:2]!=motion['to_mm'][:2]:
                        self.assertGreaterEqual(motion['from_mm'][2],12-1e-7)
                        self.assertGreaterEqual(motion['to_mm'][2],12-1e-7)
    def test_invalid_pattern_rejected(self):
        with self.assertRaisesRegex(ValueError,'Pocket pattern'):
            run_cam({'operations':[{'type':'pocket','pattern':'random','rect_mm':[20,20,45,30]}]})
    def test_matrix_computed_and_deterministic(self):
        first=compare_strategies(BASE);second=compare_strategies(BASE)
        self.assertEqual(first,second)
        self.assertEqual(first['schema_version'],'forgetwin-cam-strategy-025')
        self.assertEqual(len(first['candidates']),17)
        self.assertFalse(first['machine_ready'])
        self.assertTrue(first['requires_operator_review'])
        self.assertEqual(len({x['id'] for x in first['candidates']}),17)
        self.assertEqual(first['fastest_illustrative_cycle_s'],min(x['cycle_s'] for x in first['candidates'] if x['available']))
    def test_different_tool_feed_and_pattern_change_timing(self):
        rows={r['id']:r for r in compare_strategies(BASE)['candidates']}
        self.assertNotEqual(rows['raster_t1_reference']['cycle_s'],rows['raster_t2_reference']['cycle_s'])
        self.assertGreater(rows['raster_t2_slower_assumption']['cycle_s'],rows['raster_t2_reference']['cycle_s'])
        self.assertNotEqual(rows['raster_t2_reference']['cycle_s'],rows['offset_t2_reference']['cycle_s'])
    def test_breakdown_reconciles(self):
        report=compare_strategies(BASE)
        for row in report['candidates']:
            if not row['available']:continue
            parts=row['timing_s']
            self.assertAlmostEqual(parts['total_recomputed_s'],row['cycle_s'],delta=.015)
            self.assertGreaterEqual(parts['rapid_s'],0)
            self.assertGreaterEqual(parts['cutting_s'],0)
    def test_preview_matches_comparison_and_nonmachine(self):
        report=compare_strategies(BASE)
        for candidate in ('raster_y_t2_reference','oneway_x_t1_slower_assumption','original'):
            preview=preview_variant({'request':BASE,'variant_id':candidate})
            expected=next(r for r in report['candidates'] if r['id']==candidate)
            self.assertAlmostEqual(preview['estimated_cycle_s'],expected['cycle_s'],delta=.005)
            self.assertFalse(preview['machine_ready'])
            self.assertFalse(preview['validated_for_machine'])
            self.assertTrue(preview['nc_preflight']['syntax_subset_passed'])
            self.assertEqual(preview['strategy_study']['variant_id'],candidate)
    def test_original_payload_unmodified(self):
        snapshot=json.dumps(BASE,sort_keys=True)
        compare_strategies(BASE)
        preview_variant({'request':BASE,'variant_id':'offset_t1_reference'})
        self.assertEqual(json.dumps(BASE,sort_keys=True),snapshot)
    def test_fixture_rejection_not_misranked(self):
        j={**BASE,'fixture_keepouts':[{'rect_mm':[45,30,12,8],'top_z_mm':8}]}
        with self.assertRaisesRegex(ValueError,'keepout'):compare_strategies(j)
    def test_cad_review_gate_preserved(self):
        j={**BASE,'cad_source':True}
        with self.assertRaisesRegex(ValueError,'confirmation'):compare_strategies(j)
        j['operator_review_confirmed']=True
        self.assertTrue(compare_strategies(j)['candidates'][0]['available'])
    def test_no_pocket_and_drill_only(self):
        j={'features':[{'type':'hole','x_mm':50,'y_mm':50,'diameter_mm':5}]}
        r=compare_strategies(j)
        self.assertEqual([x['id'] for x in r['candidates']],['original'])
    def test_invalid_selection_rejected(self):
        with self.assertRaisesRegex(ValueError,'Invalid strategy'):preview_variant({'request':BASE,'variant_id':'exec;rm -rf'})
    def test_smaller_pocket_exposes_unavailable_large_cutter(self):
        j={'features':[{'type':'pocket','x_mm':40,'y_mm':40,'width_mm':9,'height_mm':45}]}
        report=compare_strategies(j)
        self.assertTrue(any(not r['available'] and '_t2_' in r['id'] for r in report['candidates']))
        self.assertTrue(any(r['available'] and '_t1_' in r['id'] for r in report['candidates']))

class StrategyAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=5)
        cls.rt.close();cls.temp.cleanup()
    @classmethod
    def post(cls,route,body):
        req=Request(cls.base+route,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=25) as res:return json.load(res)
    def test_compare_endpoint(self):
        r=self.post('/api/v1/cam/compare-strategies',BASE)
        self.assertEqual(len(r['candidates']),17)
    def test_preview_endpoint(self):
        r=self.post('/api/v1/cam/strategy-preview',{'request':BASE,'variant_id':'raster_y_t1_reference'})
        self.assertIn('G21 G17',r['gcode'])
        self.assertFalse(r['machine_ready'])
    def test_review_gate_http(self):
        with self.assertRaises(HTTPError) as cm:self.post('/api/v1/cam/compare-strategies',{**BASE,'cad_source':True})
        self.assertEqual(cm.exception.code,400)
    def test_interface_elements(self):
        with urlopen(self.base+'/manufacturing') as response:html=response.read().decode()
        for token in ['nxDockStrategy','nxRunStrategyCompare','nxCompareStrategies','raster_y','oneway_x']:
            self.assertIn(token,html)
        with urlopen(self.base+'/manufacturing.js') as response:js=response.read().decode()
        self.assertIn('/api/v1/cam/compare-strategies',js)

if __name__=='__main__':unittest.main()
