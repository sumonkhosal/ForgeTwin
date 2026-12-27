"""v0.26 transparent multi-tool CAM sequencing and timing studies; no CNC permit."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.cam_process_v026 import compare_processes, preview_process, _segment_s
from industrial_twin.smart_cam_v020 import plan_and_preview
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

SAMPLE = {
    'stock_mm':[180,120,20], 'safe_z_mm':12,
    'features':[
        {'type':'pocket','x_mm':42,'y_mm':28,'width_mm':70,'height_mm':50,'depth_mm':6},
        {'type':'hole','x_mm':146,'y_mm':74,'diameter_mm':5,'depth_mm':8},
    ]
}

def report(**kwargs):
    return compare_processes({'request':SAMPLE,'assumptions':kwargs})

def selected(which='two_tool_detail', **kwargs):
    return preview_process({'request':SAMPLE,'candidate_id':which,'assumptions':kwargs})

class CAMProcessTest(unittest.TestCase):
    def test_seven_candidates_and_non_machine(self):
        r=report()
        self.assertEqual(len(r['candidates']),7)
        self.assertEqual(len({x['id'] for x in r['candidates']}),7)
        self.assertTrue(all(x['available'] for x in r['candidates']))
        self.assertFalse(r['machine_ready'])
        self.assertTrue(r['requires_operator_review'])

    def test_two_tool_gives_two_distinct_pocket_passes_and_drill(self):
        r=selected()
        ops=r['suggested_job']['operations']
        self.assertEqual([(o['type'],o['tool_id']) for o in ops], [('pocket',2),('pocket',1),('drill',4)])
        self.assertFalse(r['process_study']['detail_operation_is_rest_machining'])
        self.assertTrue(r['nc_preflight']['syntax_subset_passed'])
        self.assertFalse(r['machine_ready'])

    def test_current_plan_unchanged(self):
        b=plan_and_preview(SAMPLE)
        a=selected('original')
        self.assertEqual(b['gcode'],a['gcode'])
        self.assertEqual(b['estimated_cycle_s'],a['estimated_cycle_s'])

    def test_profile_comparison_rebuilds_paths(self):
        a=selected('single_small')
        b=selected('single_big')
        self.assertNotEqual(a['gcode'],b['gcode'])
        self.assertNotEqual(a['estimated_cycle_s'],b['estimated_cycle_s'])
        self.assertGreater(selected('two_tool_detail_slow')['estimated_cycle_s'],selected('two_tool_detail')['estimated_cycle_s'])

    def test_acceleration_penalty_positive_and_nominal_not_a_machine_timing(self):
        r=selected('original',timing_mode='stop_go',accel_mm_s2=700)
        t=r['process_study']['timing']
        self.assertGreater(t['stop_go_s'],t['ideal_distance_s'])
        self.assertAlmostEqual(t['stop_go_s'],t['modeled_total_s'],delta=.001)
        self.assertGreater(t['acceleration_penalty_s'],0)

    def test_higher_acceleration_less_stop_go_time(self):
        slow=selected('original',timing_mode='stop_go',accel_mm_s2=150)['process_study']['timing']['modeled_total_s']
        fast=selected('original',timing_mode='stop_go',accel_mm_s2=8000)['process_study']['timing']['modeled_total_s']
        self.assertGreater(slow,fast)

    def test_toolchange_overhead_exact(self):
        a=selected('two_tool_detail',tool_change_s=8)['process_study']['timing']
        b=selected('two_tool_detail',tool_change_s=20)['process_study']['timing']
        self.assertEqual(a['tool_changes'],2)
        self.assertAlmostEqual(b['modeled_total_s']-a['modeled_total_s'],24,delta=.01)

    def test_spindle_overhead_and_misc_exact(self):
        a=selected('original')['process_study']['timing']
        b=selected('original',spindle_start_s=3,misc_s=17)['process_study']['timing']
        self.assertAlmostEqual(b['modeled_total_s']-a['modeled_total_s'],len(a['operations'])*3+7,delta=.01)

    def test_timing_sums_to_operation_rows_plus_misc(self):
        for mode in ('ideal_distance','stop_go'):
            t=selected('two_tool_detail',timing_mode=mode)['process_study']['timing']
            self.assertAlmostEqual(sum(o['duration_s'] for o in t['operations'])+t['assumptions']['misc_s'],t['modeled_total_s'],delta=.01)
            for row in t['operations']:
                self.assertGreater(row['distance_mm'],0)
                self.assertGreater(row['motion_count'],0)

    def test_default_ideal_model_equals_existing_engine(self):
        t=selected('original')['process_study']['timing']
        self.assertAlmostEqual(t['modeled_total_s'],t['nominal_legacy_s'],delta=.02)

    def test_deterministic_and_input_unchanged(self):
        original=copy.deepcopy(SAMPLE)
        self.assertEqual(report(),report())
        selected('two_tool_detail_slow')
        self.assertEqual(SAMPLE,original)

    def test_small_pocket_does_not_accept_big_cutter(self):
        req={'features':[{'type':'pocket','x_mm':30,'y_mm':30,'width_mm':9,'height_mm':42,'depth_mm':3}]}
        r=compare_processes({'request':req})
        rows={x['id']:x for x in r['candidates']}
        self.assertTrue(rows['single_small']['available'])
        self.assertFalse(rows['single_big']['available'])
        self.assertFalse(rows['two_tool_detail']['available'])
        self.assertIn('Ø10',rows['two_tool_detail']['reason'])

    def test_drill_only_no_false_multitool(self):
        r=compare_processes({'request':{'features':[{'type':'hole','x_mm':35,'y_mm':35,'diameter_mm':5}]}})
        self.assertEqual([x['id'] for x in r['candidates']],['original'])

    def test_invalid_assumption_and_variant_rejected(self):
        for assumptions in ({'timing_mode':'magical'},{'tool_change_s':-1},{'accel_mm_s2':0},{'misc_s':9999},{'unknown':4}):
            with self.subTest(assumptions=assumptions), self.assertRaises(ValueError):
                compare_processes({'request':SAMPLE,'assumptions':assumptions})
        with self.assertRaisesRegex(ValueError,'Unknown process'):
            selected('not-listed')

    def test_cad_review_and_fixture_gates(self):
        with self.assertRaisesRegex(ValueError,'confirmation'):
            compare_processes({'request':{**SAMPLE,'cad_source':True}})
        # Stock-related exclusions still run in each scenario, including the second tool.
        with self.assertRaisesRegex(ValueError,'keepout'):
            compare_processes({'request':{**SAMPLE,'fixture_keepouts':[{'rect_mm':[45,32,10,10],'top_z_mm':8}]}})

    def test_safe_z_horizontal_rapids_for_both_stages(self):
        r=selected('two_tool_detail')
        for move in r['toolpath']:
            if move['mode']=='G0' and move['from_mm'][:2]!=move['to_mm'][:2]:
                self.assertGreaterEqual(move['from_mm'][2],SAMPLE['safe_z_mm']-1e-8)
                self.assertGreaterEqual(move['to_mm'][2],SAMPLE['safe_z_mm']-1e-8)

    def test_stop_go_math_conservatively_above_ideal(self):
        for distance in (.05,.5,5,100):
            ideal=distance/(1200/60)
            self.assertGreaterEqual(_segment_s(distance,1200,1000)+1e-10,ideal)

class ProcessAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=5)
        cls.rt.close();cls.temp.cleanup()

    @classmethod
    def post(cls,path,data):
        req=Request(cls.url+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=30) as res:return json.load(res)

    def test_live_http_compare_and_preview(self):
        r=self.post('/api/v1/cam/compare-processes',{'request':SAMPLE})
        self.assertEqual(len(r['candidates']),7)
        p=self.post('/api/v1/cam/process-preview',{'request':SAMPLE,'candidate_id':'two_tool_detail'})
        self.assertEqual(len(p['process_plan']),3)
        self.assertFalse(p['machine_ready'])

    def test_bad_payload_http400(self):
        with self.assertRaises(HTTPError) as caught:
            self.post('/api/v1/cam/process-preview',{'request':SAMPLE,'candidate_id':'xx'})
        self.assertEqual(caught.exception.code,400)

    def test_ui_routes_present(self):
        with urlopen(self.url+'/manufacturing',timeout=10) as page:
            html=page.read().decode()
        with urlopen(self.url+'/manufacturing.js',timeout=10) as page:
            js=page.read().decode()
        for token in ('nxDockProcess','nxProcessLab','nxExportProcessCSV','nxCompareProcess','nxProcessTimeline'):
            self.assertIn(token,html)
        self.assertIn('/api/v1/cam/compare-processes',js)
        self.assertIn('/api/v1/cam/process-preview',js)

if __name__=='__main__': unittest.main()
