import json
import unittest
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_assets import unpack, pack
from industrial_twin.universal_qualification import readiness
from industrial_twin.universal_release import digest
from test_universal_project import example

ROOT=Path(__file__).resolve().parents[1]
class QualificationTests(unittest.TestCase):
    def test_generated_and_detailed_coverage(self):
        for file, counts in [
            ('src/industrial_twin/static/universal_classic_layout.json',(90,30,0,49)),
            ('src/industrial_twin/static/universal_survey_layout.json',(38,0,0,29)),
            ('src/industrial_twin/static/universal_pulseforge.json',(34,19,0,32)),
            ('examples/showcases/Classic1600_Complete_v300.json',(90,30,0,61)),
            ('examples/showcases/SurveyUAV_Complete_v300.json',(38,0,0,36)),
            ('examples/showcases/PulseForge_Complete_v300.json',(35,19,0,36)),
        ]:
            with self.subTest(file=file):
                p=unpack(json.loads((ROOT/file).read_text())); original=deepcopy(p); r=readiness(p); s=r['summary']; self.assertEqual(p,original); self.assertEqual(r['project_hash'],digest(p)); self.assertEqual((s['mapped'],s['configured_motion'],s['sampled_motion'],s['mapped_buffers']),counts); self.assertEqual(s['footprint_overlaps'],0); self.assertEqual(readiness(unpack(pack(p))),r)
    def test_logical_only_does_not_claim_mapping(self):
        p=example();r=readiness(p);self.assertEqual(r['summary']['mapped'],0);self.assertEqual(r['summary']['any_configured_visual'],0);self.assertEqual(r['summary']['mapped_buffers'],0);self.assertTrue(all(x['status']=='NOT QUALIFIED BY THIS REPORT' for x in r['external_gates']))
    def test_audit_rejects_invalid_project(self):
        p=example();p['plants'][0]['width']=-1
        with self.assertRaises(ValueError):readiness(p)
    def test_hash_changes_after_edit(self):
        p=example();a=readiness(p);p['name']+=' edited';self.assertNotEqual(a['project_hash'],readiness(p)['project_hash'])
