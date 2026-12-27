from copy import deepcopy
from pathlib import Path
import json,unittest
from industrial_twin.universal_geometry import NATIVE, catalog, layout_report
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_assets import unpack, pack
from industrial_twin.universal_flow_layout import propose_flow_layout, stage_order
ROOT=Path(__file__).resolve().parents[1]
class ConnectedTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  base=unpack(json.loads((ROOT/'src/industrial_twin/static/universal_pulseforge_handling.json').read_text()))
  # Shift station proxies + bound assets together so propose_flow_layout must re-arrange them cleanly
  base['motion_profiles']={}
  st_by_id={s['id']:s for s in base['stations']}
  for pid,g in (base.get('geometry') or {}).items():
   by_asset={a['id']:a for a in g.get('assets',[])}
   for sid,aid in g.get('bindings',{}).items():
    if sid in st_by_id and aid in by_asset:
     st_by_id[sid]['x']=round(st_by_id[sid]['x']+0.35,4)
     by_asset[aid]['x']=round(by_asset[aid]['x']+0.35,4)
  cls.p=base;cls.flow=propose_flow_layout(cls.p);cls.q=cls.flow['project']
 def test_native_catalog(self):
  types={k for k in NATIVE if k.startswith('beverage_')};self.assertEqual(len(types),8);self.assertTrue(types<=catalog()['templates'].keys())
 def test_rearrange(self):
  self.assertGreater(len(self.flow['moves']),0);self.assertFalse(layout_report(self.q)['overlaps']);validate(self.q);self.assertEqual(unpack(pack(self.q)),self.q)
  for k in ['plants','materials','demand','buffers','routes','suppliers','machine_slots','buffer_access','motion_profiles']:self.assertEqual(self.p[k],self.q[k])
  self.assertEqual([{k:v for k,v in st.items() if k not in ('x','z')} for st in self.p['stations']],[{k:v for k,v in st.items() if k not in ('x','z')} for st in self.q['stations']])
 def test_simulation_unchanged(self):
  a,b=simulate(self.p),simulate(self.q);self.assertEqual(a['summary'],b['summary']);self.assertEqual(a['events'],b['events']);self.assertEqual(a['ledger'],b['ledger']);self.assertEqual(a['genealogy']['summary'],b['genealogy']['summary'])
 def test_reject_unsuitable(self):
  with self.assertRaises(ValueError):propose_flow_layout(self.p,8)
  p=deepcopy(self.p);p['machine_slots']['premix'][0]['asset']='';p['geometry']['P01']['bindings'].pop('premix')
  with self.assertRaises(ValueError):propose_flow_layout(p)
  with self.assertRaises(ValueError):stage_order([{'id':'a','inputs':{'b':1},'output':'a'},{'id':'b','inputs':{'a':1},'output':'b'}])
