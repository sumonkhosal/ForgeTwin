import json, unittest
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_autolayout import propose
from industrial_twin.universal_project import simulate, validate
from industrial_twin.universal_geometry import layout_report
from industrial_twin.universal_assets import pack, unpack
from test_universal_resources_v157 import fixture
from test_universal_project import example

class GuidedLayoutTests(unittest.TestCase):
    def test_logical_network_and_full_roundtrip(self):
        p=example(); old=deepcopy(p); r=propose(p,buffers=True,motion=True); q=r['project']
        self.assertEqual(p,old); self.assertEqual(simulate(p)['summary'],simulate(q)['summary'])
        self.assertFalse(layout_report(q)['overlaps']);self.assertEqual(unpack(pack(q)),q)
        self.assertTrue(all(x['asset'] for rows in q['machine_slots'].values() for x in rows))
        self.assertTrue(all(x['endpoints_ready'] for x in r['connections']))
        self.assertEqual(len(q['buffer_access']),len(q['buffers']))
        self.assertEqual(propose(q,buffers=True,motion=True)['placements'],[])
    def test_preserve_existing_resource_and_outage(self):
        p=fixture(); p['machine_slots']['make'][0]['outages']=[[0,1440]]
        p['machine_slots']['make'][1]['asset']=''; p['geometry']['hall']['assets'].pop()
        r=propose(p,mesh=False); q=r['project']; self.assertEqual(len(r['placements']),1)
        self.assertEqual(q['machine_slots']['make'][0],p['machine_slots']['make'][0]);self.assertEqual(q['geometry']['hall']['assets'][0],p['geometry']['hall']['assets'][0]);self.assertEqual(simulate(q)['summary']['delivered'],24)
    def test_scope_and_invalid_options(self):
        p=example(); pid=p['plants'][0]['id'];q=propose(p,plant=pid,mesh=False)['project'];self.assertEqual(set(q['geometry']),{pid})
        for opts in ({'plant':'unknown'},{'clearance':0},{'mesh':'yes'}):
            with self.subTest(opts=opts),self.assertRaises(ValueError):propose(p,**opts)
    def test_fail_atomic_if_crowded(self):
        p=fixture();p.pop('machine_slots');p.pop('geometry');p['stations'][0].update(positions=100,width=10,depth=10);old=deepcopy(p)
        with self.assertRaisesRegex(ValueError,'No placement'):propose(p,mesh=False)
        self.assertEqual(p,old)
    def test_motion_and_unknown_proxy(self):
        p=fixture();p.pop('machine_slots');p.pop('geometry');p['stations'][0]['kind']='press';q=propose(p,motion=True)['project'];self.assertEqual(len(q['motion_profiles']['hall']),2);self.assertEqual(simulate(q)['summary'],simulate(p)['summary'])
        p['stations'][0]['kind']='unknown process';r=propose(p);self.assertTrue(r['warnings']);self.assertTrue(all(x['model']=='bench' for x in r['placements']))
    def test_reference_networks(self):
        root=Path(__file__).resolve().parents[1]/'src/industrial_twin/static'
        for name,n,expected in [('classic',90,821),('survey',38,334)]:
            with self.subTest(name=name):
                p=json.loads((root/f'universal_{name}.json').read_text());r=propose(p,buffers=True,motion=True);q=r['project'];validate(q)
                self.assertEqual(sum(x['role']=='machine' for x in r['placements']),n);self.assertFalse(layout_report(q)['overlaps']);self.assertEqual(simulate(q)['summary']['delivered'],expected)
                self.assertEqual(simulate(q)['summary'],simulate(p)['summary'])
