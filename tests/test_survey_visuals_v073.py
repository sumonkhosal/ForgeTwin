"""Visual asset and event lineage contract tests; no aircraft engineering data."""
import json, math, shutil, subprocess
from pathlib import Path
import unittest
from industrial_twin import uav_network_v068 as u
ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/'src/industrial_twin/static'
class SurveyVisualTests(unittest.TestCase):
    def test_visual_asset_contract(self):
        a=json.loads((STATIC/'uav_assets.json').read_text());self.assertEqual(a['schema'],'ft-survey-visual-library-2')
        for k in ['survey_shell','survey_arms','survey_rotors','survey_camera','survey_feet','composite_chamber','electronics_station','visual_inspection','optical_station','integration_bench','environment_chamber','qa_cell','shipping_case']:
            with self.subTest(asset=k):
                m=a['assets'][k];self.assertTrue(m['visual_only']);self.assertGreater(m['faces'],0)
                self.assertEqual(sum(len(p['triangles'])//18 for p in m['parts']),m['faces'])
                for p in m['parts']:
                    self.assertEqual(len(p['triangles'])%18,0);self.assertTrue(all(math.isfinite(v) for v in p['triangles']))
    def test_reference_data_and_routes(self):
        html=(STATIC/'uav_network_v068.html').read_text();self.assertIn('data-tab="product"',html);self.assertIn('product3d',html)
        suite=(STATIC/'suite.js').read_text();self.assertIn('network/survey-uav',suite);self.assertIn('network/classic1600',suite)
    @unittest.skipUnless(shutil.which('node'),'Node optional for frontend contract test')
    def test_visual_lineage_no_future_records(self):
        script=(STATIC/'uav_network_v068.js').read_text().rsplit('init();',1)[0]
        script+='''\nconst assert=require('node:assert/strict');const t={a:{sku:'airframe_kits',t:0,parents:[]},b:{sku:'frames',t:10,parents:['a']},c:{sku:'integrated',t:20,parents:['b']},d:{sku:'finished',t:30,parents:['c']}};
assert.equal(genealogyAt(t,'d',0).mode,'none');assert.equal(genealogyAt(t,'d',10).mode,'frame');assert.equal(genealogyAt(t,'d',20).mode,'finished');assert.equal(genealogyAt(t,'d',19).rows.length,2);assert.equal(genealogyAt(t,'missing',100).rows.length,0);assert.equal(Object.keys(EQUIPMENT).length,16);'''
        r=subprocess.run(['node','-'],input=script,text=True,capture_output=True,timeout=10);self.assertEqual(r.returncode,0,r.stderr)
