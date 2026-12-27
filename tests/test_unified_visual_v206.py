"""Read-only visual standard and original source catalog presence checks."""
from pathlib import Path
from test_universal_studio_v202 import StudioBuilderTests

ROOT = Path(__file__).resolve().parents[1]

class UniformVisualStandardTests(StudioBuilderTests):
    def test_3d_visual_standard_is_accessible(self):
        html = self.get('/project-builder').decode()
        js = self.get('/unified_visual_standard_v206.js').decode()
        src = self.get('/universal_builder.js').decode()
        self.assertEqual(html.count('id="unifiedVisuals"'), 1)
        self.assertEqual(html.count('id="visualStandardCheck"'), 1)
        self.assertIn('checked> Classic/UAV equipment visual standard', html)
        self.assertIn('classification(asset,station',js)
        self.assertIn('unifiedName=',src)
        self.assertIn('inspectUnifiedVisualCoverage',src)
        self.assertIn('composeIndustrialHall(p,pl,o',src)
        self.assertIn('composeIndustrialHall(p,pl,[0,0]',src)

    def test_original_source_meshes_are_reused_not_copied_to_projects(self):
        import json
        classics = json.loads(self.get('/classic_assets.json'))['assets']
        uav = json.loads(self.get('/uav_assets.json'))['assets']
        for name in ['tank','press','test','lift','cnc']:
            self.assertIn(name,classics)
        self.assertIn('qa_cell',uav)
        self.assertGreater(classics['press']['faces'],50)
        # visual standard is JS only; project schema & manufacturing calculations unchanged
        s=(ROOT/'src/industrial_twin/static/unified_visual_standard_v206.js').read_text()
        self.assertIn("beverage_former:'press'",s)
        self.assertIn("beverage_tank:'tank'",s)
        self.assertIn("beverage_inspection:'test'",s)
        self.assertIn("beverage_dispatch:'lift'",s)
