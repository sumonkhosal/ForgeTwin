import csv, io, json, unittest
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_requirements import FIELDS, compile_requirements
from industrial_twin.universal_project import simulate
from industrial_twin.universal_geometry import layout_report
from industrial_twin.universal_assets import pack, unpack
from test_universal_project import example

def sheets_for(p):
    """Test adapter only: transcribe declared engineering requirements."""
    b={r['id']:r for r in p['buffers']};rows={k:[] for k in FIELDS}
    rows['plants']=p['plants'];rows['materials']=p['materials'];rows['storage']=[dict(r,zone=r['id']) for r in p['buffers']]
    for r in p['stations']:
        o=b[r['output']];rej=b.get(r['reject_to'],{})
        rows['operations'].append(dict(r,output_material=o['material'],output_zone=o['id'],reject_material=rej.get('material',''),reject_zone=rej.get('id','')))
        for bid,n in r['inputs'].items():rows['recipe'].append(dict(operation=r['id'],material=b[bid]['material'],zone=bid,quantity=n))
    for r in p['suppliers']:
        x=b[r['buffer']];rows['suppliers'].append(dict(r,plant=x['plant'],material=x['material'],zone=x['id']))
    for r in p['routes']:
        a,z=b[r['source']],b[r['destination']];rows['routes'].append(dict(r,source_plant=a['plant'],source_zone=a['id'],destination_plant=z['plant'],destination_zone=z['id'],material=a['material']))
    for r in p['demand']:
        x=b[r['buffer']];rows['demand'].append(dict(r,plant=x['plant'],material=x['material'],zone=x['id']))
    result={}
    for key,header in FIELDS.items():
        f=io.StringIO();w=csv.DictWriter(f,header.split(),delimiter='\t',lineterminator='\n',extrasaction='ignore');w.writeheader();w.writerows(rows[key]);result[key]=f.getvalue()
    return result

def settings_for(p):return {**{k:p[k] for k in ('name','days','seed','electricity_eur_kwh','labor_eur_hour')},'traceability':True,'detail_playback':True}
OPTIONS={'layout':True,'clearance':.75,'mesh':True,'motion':True}
class RequirementsTests(unittest.TestCase):
    def test_compile_and_layout(self):
        p=example();s=sheets_for(p);old=deepcopy(s);r=compile_requirements(s,settings_for(p),OPTIONS);q=r['project'];self.assertEqual(s,old)
        self.assertEqual(len(r['placements']),6);self.assertTrue(all(x['reachable'] for x in r['demand_checks']));self.assertFalse(layout_report(q)['overlaps']);self.assertEqual(simulate(q)['summary'],simulate(dict(p,traceability=True,detail_playback=True))['summary']);self.assertEqual(unpack(pack(q)),q)
    def test_missing_storage_unknown_recipe_and_bad_numbers(self):
        p=example();s=sheets_for(p);t=settings_for(p)
        for k,old,new,msg in [('recipe','claybin','missing','missing explicit storage'),('recipe','form\t','ghost\t','unknown operation'),('storage','100\t20','bad\t20','invalid/missing capacity'),('storage','100\t20','0\t20','invalid capacity')]:
            a=dict(s);a[k]=a[k].replace(old,new,1)
            with self.subTest(k=k,new=new),self.assertRaisesRegex(ValueError,msg):compile_requirements(a,t,OPTIONS)
    def test_no_supply_warns(self):
        p=example();p['buffers'][0]['initial']=0;r=compile_requirements(sheets_for(p),settings_for(p),dict(OPTIONS,layout=False));self.assertFalse(r['demand_checks'][0]['reachable']);self.assertIn('no material path',' '.join(r['warnings']))
    def test_duplicate_storage(self):
        p=example();s=sheets_for(p);s['storage']+=s['storage'].splitlines()[1]+'\n'
        with self.assertRaisesRegex(ValueError,'Duplicate storage'):compile_requirements(s,settings_for(p),OPTIONS)
    def test_reference_networks(self):
        root=Path(__file__).resolve().parents[1]/'src/industrial_twin/static'
        for name,n,expected in [('classic',90,821),('survey',38,334)]:
            with self.subTest(name=name):
                p=json.loads((root/f'universal_{name}.json').read_text());r=compile_requirements(sheets_for(p),settings_for(p),OPTIONS);q=r['project'];self.assertEqual(sum(x['role']=='machine' for x in r['placements']),n);self.assertFalse(layout_report(q)['overlaps']);res=simulate(q);self.assertEqual(res['summary']['delivered'],expected);self.assertEqual(res['summary']['audit_errors'],0)
