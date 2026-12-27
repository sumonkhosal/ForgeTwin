import json, unittest
from pathlib import Path
from copy import deepcopy
from industrial_twin.universal_requirements import compile_requirements
from industrial_twin.universal_geometry import layout_report, proxy
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_project import simulate
from tools.build_electronics_requirements_v197 import requirements
from test_universal_project import example
from test_universal_requirements_v192 import sheets_for,settings_for

OPTIONS=dict(layout=True,clearance=.75,mesh=True,motion=True,building=dict(height=8,column_spacing=6,door_width=3))
ROOT=Path(__file__).resolve().parents[1]

def fixture(name):
    if name=='electronics':return requirements()
    p=example() if name=='ceramic' else json.loads((ROOT/'src/industrial_twin/static'/f'universal_{name}.json').read_text())
    return sheets_for(p),settings_for(p)

class CoordinatedConstructionTests(unittest.TestCase):
    def test_cross_industry_single_draft(self):
        for name,expected,slots in [('ceramic',10,2),('electronics',250,31),('classic',821,90),('survey',334,38)]:
            with self.subTest(name=name):
                s,t=fixture(name);copy=deepcopy((s,t,OPTIONS));draft=compile_requirements(s,t,OPTIONS);q=draft['project']
                self.assertEqual((s,t,OPTIONS),copy)
                self.assertEqual(unpack(pack(q)),q);self.assertFalse(layout_report(q)['overlaps']);self.assertEqual(len(draft['buildings']),len(q['plants']));self.assertEqual(sum(x['machines'] for x in draft['buildings']),slots)
                self.assertEqual(sum(x['buffers'] for x in draft['buildings']),len(q['buffers']))
                self.assertEqual(len(draft['local_flows']),sum(len(st['inputs'])+1+bool(st['reject_to']) for st in q['stations']))
                self.assertEqual(sum(x['motion_slots'] for x in draft['buildings']),sum(map(len,q.get('motion_profiles',{}).values())))
                for pl in q['plants']:
                    W,D=pl['width'],pl['depth'];assets=q['geometry'][pl['id']]['assets'];self.assertTrue(all(any(a['type']==typ for a in assets) for typ in ['wall','column','roof_panel']))
                    for a in assets:
                        if a['type'] in ('wall','column','roof_panel'):continue
                        b=proxy(a,W,D);m=.8+OPTIONS['clearance'];self.assertGreaterEqual(b['x']+1e-7,m);self.assertGreaterEqual(b['z']+1e-7,m);self.assertLessEqual(b['x']+b['width'],W-m+1e-7);self.assertLessEqual(b['z']+b['depth'],D-m+1e-7)
                        self.assertTrue(b['x']+b['width']<=(W-3)/2-.75+1e-7 or b['x']>=(W+3)/2+.75-1e-7 or b['z']+b['depth']<=D-.8-2-.75+1e-7 or b['z']>=D-.8+.75-1e-7)
                old=compile_requirements(s,t,{k:v for k,v in OPTIONS.items() if k!='building'})['project'];r=simulate(q);baseline=simulate(old)
                self.assertEqual(r['summary'],baseline['summary']);self.assertEqual(r['ledger'],baseline['ledger']);self.assertEqual(r['summary']['delivered'],expected);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_building_disabled_backwards_compatible(self):
        s,t=fixture('ceramic');old={k:v for k,v in OPTIONS.items() if k!='building'};a=compile_requirements(s,t,old);b=compile_requirements(s,t,dict(old,building=None));self.assertEqual(a,b);self.assertFalse(a['buildings'])
    def test_bad_geometry_rejected(self):
        s,t=fixture('electronics')
        for change,pattern in [({'height':2},'roof elevation'),({'door_width':100},'Building:'),({'column_spacing':0},'Building:')]:
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,pattern):compile_requirements(s,t,dict(OPTIONS,building=dict(OPTIONS['building'],**change)))
        with self.assertRaisesRegex(ValueError,'requires layout'):compile_requirements(s,t,dict(OPTIONS,layout=False))
        with self.assertRaisesRegex(ValueError,'No placement found'):compile_requirements(s,t,dict(OPTIONS,clearance=5))
