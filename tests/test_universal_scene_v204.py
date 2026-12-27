from pathlib import Path
import json
from industrial_twin.universal_assets import unpack
from industrial_twin.universal_project import validate
from test_universal_studio_v202 import StudioBuilderTests
ROOT=Path(__file__).resolve().parents[1]
class UnifiedSceneTests(StudioBuilderTests):
    def test_layout_examples(self):
        for name,plants,slots in [('classic',11,90),('survey',8,38)]:
            with self.subTest(name=name):
                data=unpack(json.loads(self.get('/api/v1/universal/reference?name='+name+'_layout')))
                self.assertEqual(data,unpack(json.loads((ROOT/'src/industrial_twin/static'/f'universal_{name}_layout.json').read_text())))
                self.assertEqual(len(data['plants']),plants)
                self.assertEqual(sum(s['positions'] for s in data['stations']),slots)
                validate(data)
    def test_both_modes_and_same_scene_composer(self):
        html=self.get('/project-builder').decode();js=self.get('/universal_builder.js').decode()
        for key in ['campusClassic','campusSurvey','hallLabels','planMode','perspectiveMode','campusMode']:
            self.assertEqual(html.count(f'id="{key}"'),1)
        self.assertIn('composeIndustrialHall(p,pl,[0,0]',js)
        self.assertIn('composeIndustrialHall(p,pl,o',js)
        self.assertIn('matchingLegacyMesh(a.mesh)',js)
