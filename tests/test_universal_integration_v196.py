import unittest,json,math
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_detail import proposal,link_groups,linked_rows,resource_asset,move_slot,capture_group
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_project import simulate,validate,schema
from industrial_twin.universal_geometry import capture,catalog
from test_universal_detail_v194 import demo

ROOT=Path(__file__).resolve().parents[1]
def linked_demo():
    p,s=demo();a=deepcopy(catalog()['templates']['bench']);a.update(id='a',name='Machine A',x=0,z=0)
    b=deepcopy(a);b.update(id='b',name='Obstacle',x=5,z=0)
    p=capture(p,'mix',[a,b],{'form':'a'});p['machine_slots']={'form':[{'asset':'a','outages':[]}]}
    return proposal(p,s)['project']
class Integration(unittest.TestCase):
    def test_binding_translation_rotation_and_roundtrip(self):
        p=linked_demo();q=link_groups(p)['project'];r=q['detailed_scene']['plants']['mix']['slots'][0]
        self.assertEqual(r['link']['asset'],'a');self.assertEqual(linked_rows(r,r['idle'],resource_asset(q,'mix','form',0)),r['idle'])
        moved=move_slot(q,'mix','form',0,2,3);a=resource_asset(moved,'mix','form',0);self.assertEqual((a['x'],a['z']),(2,3));self.assertEqual(moved['stations'][0]['x'],11)
        a['yaw']=90;g=moved['geometry']['mix'];rot=capture(moved,'mix',g['assets'],g['bindings']);validate(rot)
        r=rot['detailed_scene']['plants']['mix']['slots'][0];row=linked_rows(r,r['frames'][1],resource_asset(rot,'mix','form',0))[0];self.assertAlmostEqual(row['m'][0],0);self.assertAlmostEqual(row['m'][2],1);self.assertEqual(row['m'][12:15],[2,0,3]);self.assertEqual(unpack(pack(rot)),rot)
        t=capture_group(rot,'mix','form',0);self.assertNotIn('link',t['group']);self.assertEqual(t['group']['idle'][0],row)
        unlinked=link_groups(rot,unlink=True)['project'];rr=unlinked['detailed_scene']['plants']['mix']['slots'][0];self.assertNotIn('link',rr);self.assertEqual(rr['idle'][0],row)
        self.assertEqual(simulate(p)['summary'],simulate(rot)['summary'])
    def test_reject_overlap_and_missing_binding(self):
        p=link_groups(linked_demo())['project'];before=deepcopy(p)
        with self.assertRaisesRegex(ValueError,'overlap'):move_slot(p,'mix','form',0,5,0)
        with self.assertRaises(ValueError):move_slot(p,'mix','form',0,10,10)
        self.assertEqual(p,before)
        p['machine_slots']['form'][0]['asset']='';p['geometry']['mix']['bindings']={}
        with self.assertRaisesRegex(ValueError,'binding'):validate(p)
    def test_unmapped_and_cost_basis(self):
        p,s=demo();q=proposal(p,s)['project'];r=link_groups(q);self.assertEqual(r['linked'],0);self.assertEqual(len(r['missing']),1)
        b=simulate(p)['cost_basis'];self.assertEqual(b['opening_unpriced_units'],20);self.assertEqual(b['supplier_priced_opening_stock_eur'],0);self.assertEqual(b['including_known_opening_stock_eur'],b['direct_cost_eur'])
        p['suppliers']=[dict(schema()['defaults']['suppliers'],buffer='claybin',cost_eur=2.5,target=20,reorder_point=0,review_min=10000)]
        r=simulate(p);b=r['cost_basis'];self.assertEqual(b['opening_unpriced_units'],0);self.assertEqual(b['supplier_priced_opening_stock_eur'],50);self.assertAlmostEqual(b['including_known_opening_stock_eur']-b['direct_cost_eur'],50,places=2)
    def test_all_reference_bindings(self):
        for name,n in [('classic',90),('survey',38)]:
            with self.subTest(name=name):
                p=unpack(json.loads((ROOT/f'src/industrial_twin/static/universal_{name}_layout.json').read_text()))
                validate(p)
                self.assertEqual(sum(len(v) for v in p['machine_slots'].values()),n)
                self.assertEqual(unpack(pack(p)),p)
