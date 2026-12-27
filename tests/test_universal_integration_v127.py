import json, unittest
from pathlib import Path
from copy import deepcopy
from industrial_twin.universal_project import simulate, validate
from industrial_twin.universal_enterprise import plan,compare
from industrial_twin.universal_geometry import capture,validate_geometry
from industrial_twin.world3d import WorldWorkspace
from test_universal_project import example

class IntegrationTests(unittest.TestCase):
    def test_plan_quantities_and_shortage(self):
        p=example();p['buffers'][0]['initial']=3
        r=plan(p);self.assertEqual(r['status'],'preview');self.assertEqual(r['shortages'][0]['qty'],17)
        self.assertEqual({o['kind'] for o in r['orders']},{'make','transfer'})
        self.assertEqual(sum(o['qty'] for o in r['orders'] if o['source']=='form'),10)
        self.assertEqual(next(x for x in r['netting'] if x['buffer']=='claybin')['gross'],20)
    def test_stock_netting_eliminates_orders(self):
        p=example();p['buffers'][-1]['initial']=10
        self.assertEqual(plan(p)['orders'],[])
    def test_nominal_source_resolution(self):
        for n,expected in [('classic',1344),('survey',336)]:
            with self.subTest(n=n):
                p=json.loads((Path(__file__).resolve().parents[1]/'src/industrial_twin/static'/f'universal_{n}.json').read_text());self.assertEqual(plan(p)['status'],'blocked');p['planning_sources']={'finished':'make:Q10'};r=plan(p);self.assertEqual(r['status'],'preview');self.assertGreater(len(r['orders']),0);self.assertEqual(simulate(p)['summary']['ordered'],expected)
    def test_missing_choice(self):
        p=example();p['planning_sources']={'ready':'make:nonexistent'}
        with self.assertRaises(ValueError):plan(p)
    def test_cycle(self):
        p=example();p['stations'][0]['inputs']={'out':1};p['stations'][0]['output']='claybin';p['stations'].append(dict(p['stations'][0],id='loop',inputs={'claybin':1},output='out'))
        self.assertEqual(plan(p)['status'],'blocked')
    def test_paired_comparison(self):
        p=example();original=deepcopy(p);r=compare(p,'form',2,2);self.assertEqual(p,original);self.assertEqual([x['seed'] for x in r['scenarios'][0]['runs']],[42,43]);self.assertEqual(r['scenarios'][1]['positions'],2);self.assertEqual(r['scenarios'][1]['mean_delivered'],10)
    def test_geometry_roundtrip(self):
        p=example();p['plants'][0].update(width=24,depth=16);w=WorldWorkspace(':memory:');scene=w.scene();a=scene['assets'];a[0]['yaw']=20;u=capture(p,'mix',a,{'form':a[0]['id']});validate(u);self.assertEqual(len(u['geometry']['mix']['assets']),len(a));self.assertEqual(u['geometry']['mix']['assets'][0]['yaw'],20);self.assertEqual(u['stations'][0]['inputs'],p['stations'][0]['inputs']);self.assertEqual(simulate(u)['summary'],simulate(p)['summary']);w.save(u['geometry']['mix']['assets'],scene['revision']);self.assertEqual(w.scene()['assets'],a)
    def test_geometry_crossplant_and_stale(self):
        p=example();p['plants'][0].update(width=24,depth=16);a=WorldWorkspace(':memory:').scene()['assets'];
        with self.assertRaises(ValueError):capture(p,'mix',a,{'glaze':a[0]['id']})
        u=capture(p,'mix',a,{'form':a[0]['id']});u['stations'][0]['x']+=1
        with self.assertRaises(ValueError):validate_geometry(u)
    def test_geometry_revision_conflict(self):
        w=WorldWorkspace(':memory:');s=w.scene();w.save(s['assets'],s['revision']);
        with self.assertRaises(ValueError):w.save(s['assets'],s['revision'])
