"""v2.07 presence and source-constrained living visual integration checks.
Browser execution and live event checks are in tools/living_factory_browser_v207.py.
"""
from pathlib import Path
from test_universal_studio_v202 import StudioBuilderTests
ROOT=Path(__file__).resolve().parents[1]

class LivingFactoryVisualTests(StudioBuilderTests):
    def test_living_layer_is_part_of_builder_and_uses_same_campus_composer(self):
        html=self.get('/project-builder').decode()
        script=self.get('/living_factory_v207.js').decode()
        builder=self.get('/universal_builder.js').decode()
        self.assertEqual(html.count('id="livingFactory"'),1)
        self.assertEqual(html.count('id="livingFactoryAudit"'),1)
        self.assertIn('/living_factory_v207.js',html)
        self.assertIn('LivingFactory.compose(project,pl,origin',builder)
        self.assertIn('composeIndustrialHall(p,pl,[0,0]',builder)
        self.assertIn('composeIndustrialHall(p,pl,o',builder)
        self.assertIn('inspectLivingFactory',builder)
        self.assertIn('function workloads(p,pl,snap,active,time)',script)
        self.assertIn('const job=running&&time!==null?',script)
        self.assertIn('for(const buffer of Object.keys(st.inputs||{}))',script)
        self.assertIn('no worker schedule',builder)
    def test_existing_robot_cnc_evidence_path_is_retained(self):
        source=(ROOT/'src/industrial_twin/static/universal_builder.js').read_text()
        self.assertIn('Import CAM / robot timing JSON',(ROOT/'src/industrial_twin/static/universal_builder.html').read_text())
        self.assertIn('renderMotionEditor',source)
        self.assertIn('renderAssembly',source)
