import unittest, json
from pathlib import Path
from copy import deepcopy
from industrial_twin.universal_project import blank, validate, simulate, schema

def example():
    p=blank();p.update(name='Ceramic tile network',days=1)
    p['plants']=[dict(id=k,name=k,workers=2,shift_hours=24,width=20,depth=20) for k in ('mix','finish')]
    p['materials']=[dict(id=k,name=k) for k in ('clay','rawtile','tile')]
    p['buffers']=[dict(id=k,plant=pl,material=m,capacity=100,initial=initial) for k,pl,m,initial in [('claybin','mix','clay',20),('out','mix','rawtile',0),('in','finish','rawtile',0),('ready','finish','tile',0)]]
    for k,pl,inp,out in [('form','mix',{'claybin':2},'out'),('glaze','finish',{'in':1},'ready')]:
        p['stations'].append(dict(schema()['defaults']['stations'],id=k,name=k,plant=pl,inputs=inp,output=out,minutes=10))
    p['routes']=[dict(schema()['defaults']['routes'],id='move',source='out',destination='in',lead_min=5,interval_min=10)]
    p['demand']=[dict(id='order',buffer='ready',daily=10)]
    return p
class UniversalTests(unittest.TestCase):
    def test_blank_rejected(self):
        with self.assertRaises(ValueError):simulate(blank())
    def test_arbitrary_multi_plant(self):
        r=simulate(example());self.assertEqual(r['summary']['delivered'],10);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['ledger'][0]['consumed'],20)
    def test_determinism(self):self.assertEqual(simulate(example()),simulate(example()))
    def test_rejection(self):
        p=example();p['stations'][0]['reject_pct']=100;r=simulate(p);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['scrap'],10)
    def test_input_quantity_changes_throughput(self):
        p=example();p['stations'][0]['inputs']['claybin']=4;self.assertEqual(simulate(p)['summary']['delivered'],5)
    def test_unknown_reference(self):
        p=example();p['stations'][0]['inputs']={'missing':1}
        with self.assertRaises(ValueError):validate(p)
    def test_wrong_route_material(self):
        p=example();p['buffers'][2]['material']='tile'
        with self.assertRaises(ValueError):validate(p)
    def test_capacity(self):
        p=example();p['buffers'][0]['capacity']=10
        with self.assertRaises(ValueError):validate(p)
    def test_supplier(self):
        p=example();p['buffers'][0]['initial']=0;p['suppliers']=[dict(schema()['defaults']['suppliers'],buffer='claybin',lead_min=5,target=20,review_min=10000)];r=simulate(p);self.assertEqual(r['summary']['delivered'],10);self.assertEqual(r['ledger'][0]['purchased'],20)
    def test_reference_files(self):
        for name,expected in [('classic',1344),('survey',336)]:
            with self.subTest(name=name):
                p=json.loads((Path(__file__).resolve().parents[1]/'src/industrial_twin/static'/f'universal_{name}.json').read_text());r=simulate(p);self.assertEqual(r['summary']['ordered'],expected);self.assertGreater(r['summary']['delivered'],0);self.assertEqual(r['summary']['audit_errors'],0)
    def test_reference_not_special_identifier(self):
        p=example();p['name']='Classic 1600';self.assertEqual(simulate(p)['summary']['delivered'],10)
    def test_layout_bounds(self):
        p=example();p['stations'][0]['x']=100
        with self.assertRaises(ValueError):validate(p)
