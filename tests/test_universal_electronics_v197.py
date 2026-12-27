import unittest
from copy import deepcopy
from tools.build_electronics_requirements_v197 import requirements
from industrial_twin.universal_requirements import compile_requirements
from industrial_twin.universal_autolayout import ELECTRONICS_KINDS, MODELS, models
from industrial_twin.universal_project import simulate
from industrial_twin.universal_geometry import layout_report
from industrial_twin.universal_assets import pack,unpack

class ElectronicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s,settings=requirements();cls.draft=compile_requirements(s,settings,dict(layout=True,clearance=.75,mesh=True,motion=True));cls.p=cls.draft['project'];cls.r=simulate(cls.p)
    def test_independent_construction(self):
        p=self.p;self.assertEqual(len(p['plants']),7);self.assertEqual(len(p['stations']),14);self.assertEqual(sum(len(v) for v in p['machine_slots'].values()),31);self.assertEqual(len(p['buffers']),28);self.assertEqual(len(p['routes']),6);self.assertFalse(layout_report(p)['overlaps']);self.assertFalse(self.draft['warnings']);self.assertEqual(unpack(pack(p)),p)
    def test_new_models(self):
        lib=models();self.assertEqual(len(ELECTRONICS_KINDS),8)
        for kind in ELECTRONICS_KINDS:
            with self.subTest(kind=kind):
                self.assertIn(MODELS[kind],lib);self.assertIn(MODELS[kind],{r['model'] for r in self.draft['placements']})
    def test_baseline(self):
        r=self.r;self.assertEqual(r['summary']['ordered'],250);self.assertEqual(r['summary']['delivered'],250);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0);self.assertFalse(r['event_log_truncated']);self.assertGreater(r['summary']['scrap'],0)
    def test_missing_power_supply(self):
        q=deepcopy(self.p);b=next(b for b in q['buffers'] if b['material']=='powerkit');b['initial']=0;q['suppliers']=[s for s in q['suppliers'] if s['buffer']!=b['id']];r=simulate(q);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_total_test_rejection(self):
        q=deepcopy(self.p);next(s for s in q['stations'] if s['id']=='functional-test')['reject_pct']=100;r=simulate(q);self.assertEqual(r['summary']['delivered'],0);self.assertGreater(r['summary']['scrap'],self.r['summary']['scrap']);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_total_final_assembly_outage(self):
        q=deepcopy(self.p)
        for slot in q['machine_slots']['join-controller']:slot['outages']=[[0,7200]]
        r=simulate(q);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_geometry_not_operational(self):
        s,settings=requirements();q=compile_requirements(s,settings,dict(layout=False,clearance=.75,mesh=False,motion=False))['project'];r=simulate(q);self.assertEqual(r['summary'],self.r['summary']);self.assertEqual(r['ledger'],self.r['ledger'])
