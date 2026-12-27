"""v0.21 operation-inspector and manufacturing-workspace regression checks."""
import unittest
from pathlib import Path
from industrial_twin.smart_cam_v020 import plan_and_preview

ROOT=Path(__file__).parents[1]

class OperationInspectorEngineTests(unittest.TestCase):
    def sample(self):
        return {'stock_mm':[180,120,20],'features':[
          {'type':'pocket','x_mm':35,'y_mm':24,'width_mm':70,'height_mm':65,'depth_mm':6},
          {'type':'hole','x_mm':130,'y_mm':45,'diameter_mm':5,'depth_mm':8},
          {'type':'hole','x_mm':144,'y_mm':71,'diameter_mm':5,'depth_mm':8},
        ]}
    def test_valid_mill_override_changes_tool_and_output(self):
        job=self.sample();job['features'][0].update(tool_id=1,feed_mm_min=320,rpm=4600,stepdown_mm=1.5,stepover_pct=36)
        r=plan_and_preview(job)
        pocket=r['suggested_job']['operations'][0]
        self.assertEqual(pocket['tool_id'],1)
        self.assertEqual(pocket['feed_mm_min'],320)
        self.assertEqual(pocket['rpm'],4600)
        self.assertEqual(pocket['stepdown_mm'],1.5)
        self.assertEqual(pocket['stepover_pct'],36)
        self.assertIn('T1 M6',r['gcode'])
        self.assertIn('S4600 M3',r['gcode'])
        self.assertTrue(any(m['feed_mm_min']==320 and m['mode']=='G1' for m in r['toolpath']))
        self.assertFalse(r['machine_ready'])
    def test_drills_split_if_user_factors_differ(self):
        job=self.sample();job['features'][1]['feed_mm_min']=150
        r=plan_and_preview(job)
        self.assertEqual([p['kind'] for p in r['process_plan']],['pocket','drill','drill'])
        self.assertEqual(len(r['suggested_job']['operations']),3)
    def test_matching_drill_override_works(self):
        job=self.sample();job['features'][1].update(tool_id=4,rpm=2500)
        self.assertTrue(plan_and_preview(job)['nc_preflight']['syntax_subset_passed'])
    def test_incompatible_drill_override_fails(self):
        job=self.sample();job['features'][1]['tool_id']=5
        with self.assertRaisesRegex(ValueError,'drill override'):plan_and_preview(job)
    def test_large_contour_tool_override_fails(self):
        job={'features':[{'type':'contour','rect_mm':[4,4,50,60], 'tool_id':2}]}
        with self.assertRaisesRegex(ValueError,'insufficient contour margin'):plan_and_preview(job)
    def test_bad_feed_and_spindle_fail_closed(self):
        for key,value in [('feed_mm_min',10000),('rpm',10000),('stepover_pct',95),('stepdown_mm',16)]:
            job=self.sample();job['features'][0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):plan_and_preview(job)
    def test_invalid_tool_type_fails(self):
        job=self.sample();job['features'][0]['tool_id']=4
        with self.assertRaisesRegex(ValueError,'incompatible'):plan_and_preview(job)

class CAMWorkspaceContractTests(unittest.TestCase):
    def test_navigator_viewport_inspector_and_original_edit_controls(self):
        html=(ROOT/'src/industrial_twin/static/manufacturing.html').read_text()
        for token in ('id="nxTree"','id="camCanvas"','id="nxOpFeed"','id="nxApply"',
            'id="nxPropertySetup"','id="camFeatureList"','id="nxDockNc"','id="runCAM"',
            'id="runSmartCAM"','id="camTimeline"','id="nxViewMode"'):
            with self.subTest(token=token):self.assertIn(token,html)
        self.assertIn('SMART CAM / v0.20',html)  # inherited engine and test compatibility
    def test_edit_path_is_bound_to_real_planner(self):
        js=(ROOT/'src/industrial_twin/static/manufacturing.js').read_text()
        for token in ('oldSmartPayload=smartPayload','smartPayload=function()',
            'row.dataset[key]','nxMarkDirty()','renderCamReport=function(r)',
            "$('runSmartCAM').click()",'drawCAM=nxDrawCAM'):
            with self.subTest(token=token):self.assertIn(token,js)
    def test_no_fake_controller_validation(self):
        html=(ROOT/'src/industrial_twin/static/manufacturing.html').read_text()
        self.assertIn('NOT SAFE FOR PRODUCTION',html)
        self.assertIn('Unverified toolpaths / no CNC connection',html)

if __name__=='__main__':unittest.main()
