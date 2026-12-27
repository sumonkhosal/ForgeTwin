import unittest, json
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_project import blank, schema, simulate, validate
from industrial_twin.universal_geometry import catalog,capture,layout_report
from industrial_twin.universal_enterprise import plan
from test_universal_project import example


def furniture():
    # Independently specified fictional project; no legacy import or engine dispatch by name.
    p=blank();p.update(name='Modular furniture network',days=3)
    p['plants']=[dict(id=k,name=n,workers=w,shift_hours=16,width=60,depth=40) for k,n,w in [('wood','Panel shop',6),('metal','Hardware shop',4),('assembly','Assembly and dispatch',8)]]
    materials=['board','steel','paint','panel-cut','panel-finish','frame-cut','frame-weld','frame-finish','desk','shelf','desk-packed','shelf-packed']
    p['materials']=[dict(id=m,name=m.replace('-',' ').title()) for m in materials]
    for k,pl,m,initial in [('board','wood','board',0),('cut','wood','panel-cut',0),('panel','wood','panel-finish',0),('steel','metal','steel',0),('paint','metal','paint',0),('framecut','metal','frame-cut',0),('frameweld','metal','frame-weld',0),('frame','metal','frame-finish',0),('panel-in','assembly','panel-finish',0),('frame-in','assembly','frame-finish',0),('desk','assembly','desk',0),('shelf','assembly','shelf',0),('desk-packed','assembly','desk-packed',0),('shelf-packed','assembly','shelf-packed',0)]:
        p['buffers'].append(dict(id=k,plant=pl,material=m,capacity=120,initial=initial))
    ops=[('cut-board','wood',{'board':1},'cut',12,2,'cnc',5,6),('edge-finish','wood',{'cut':1},'panel',10,2,'conveyor',20,6),('cut-steel','metal',{'steel':1},'framecut',8,2,'cnc',5,6),('form-frame','metal',{'framecut':1},'frameweld',18,2,'press_brake',20,6),('coat-frame','metal',{'frameweld':1,'paint':1},'frame',20,2,'robot_heavy',40,25),('assemble-desk','assembly',{'panel-in':2,'frame-in':1},'desk',22,2,'cobot',8,5),('assemble-shelf','assembly',{'panel-in':3,'frame-in':1},'shelf',28,2,'cobot',20,5),('pack-desk','assembly',{'desk':1},'desk-packed',8,1,'packager',8,25),('pack-shelf','assembly',{'shelf':1},'shelf-packed',10,1,'packager',20,25)]
    for k,pl,inp,out,t,n,kind,x,z in ops:p['stations'].append(dict(schema()['defaults']['stations'],id=k,name=k,plant=pl,inputs=inp,output=out,minutes=t,positions=n,kind=kind,x=x,z=z))
    for k,target in [('board',120),('steel',80),('paint',80)]:p['suppliers'].append(dict(schema()['defaults']['suppliers'],id=k,name=k,buffer=k,lead_min=60,review_min=60,reorder_point=15,target=target,cost_eur=5))
    for k,a,b in [('panels','panel','panel-in'),('frames','frame','frame-in')]:p['routes'].append(dict(schema()['defaults']['routes'],id=k,name=k,source=a,destination=b,lead_min=45,interval_min=60,capacity=20,fleet=2))
    p['demand']=[dict(id='desk-client',buffer='desk-packed',daily=8),dict(id='shelf-client',buffer='shelf-packed',daily=4)]
    return p

class V131Tests(unittest.TestCase):
    def test_variable_hall_and_catalog(self):
        p=furniture();a=deepcopy(catalog()['templates']['cnc']);a.update(id='mill',x=20,z=10,yaw=30)
        q=capture(p,'wood',[a],{'cut-board':'mill'});validate(q)
        self.assertEqual(q['geometry']['wood']['assets'][0],a)
        self.assertEqual(simulate(q)['summary'],simulate(p)['summary'])
        self.assertEqual(capture(q,'wood',[],{})['geometry']['wood'],{'assets':[],'bindings':{}})
        a['x']=29.9
        with self.assertRaises(ValueError):capture(p,'wood',[a],{})
    def test_catalog_templates(self):
        p=furniture()
        for key,a in catalog()['templates'].items():
            with self.subTest(key=key):
                a.update(x=0,z=0,yaw=0);validate(capture(p,'wood',[a],{}))
    def test_overlap_is_reported(self):
        p=furniture();a=deepcopy(catalog()['templates']['cnc']);a.update(id='a',x=0,z=0);b=dict(a,id='b')
        q=capture(p,'wood',[a,b],{});self.assertTrue(any(r['first']=='a' and r['second']=='b' for r in layout_report(q)['overlaps']))
    def test_nominal_release_changes_actual_flow(self):
        p=example();p['buffers'][0]['initial']=30;p['demand'][0]['daily']=4
        push=simulate(p);p['execution_policy']='planned';r=simulate(p)
        self.assertEqual(r['summary']['delivered'],4);self.assertEqual(r['summary']['work_orders'],8);self.assertGreater(push['summary']['work_orders'],8)
        self.assertEqual(r['summary']['audit_errors'],0);self.assertTrue(all(a['planned']==a['executed'] for a in r['execution']))
    def test_no_auth_no_unplanned_scrap_replacement(self):
        p=example();p['buffers'][0]['initial']=40;p['stations'][0]['reject_pct']=100;p['execution_policy']='planned';r=simulate(p)
        self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['scrap'],10);self.assertEqual(r['summary']['audit_errors'],0)
    def test_ambiguous_source_rejected(self):
        p=example();p['stations'].append(dict(p['stations'][0],id='second'));p['execution_policy']='planned'
        with self.assertRaises(ValueError):simulate(p)
    def test_third_network(self):
        p=furniture();r=simulate(p);self.assertEqual(r['summary']['ordered'],36);self.assertGreater(r['summary']['delivered'],0);self.assertEqual(r['summary']['audit_errors'],0)
        p['execution_policy']='planned';r=simulate(p);self.assertEqual(r['summary']['ordered'],36);self.assertEqual(r['summary']['audit_errors'],0);self.assertTrue(all(x['executed']<=x['planned'] for x in r['execution']));self.assertEqual(plan(p)['status'],'preview')
    def test_legacy_refs_unchanged(self):
        for name,expected in [('classic',821),('survey',334)]:
            with self.subTest(name=name):
                p=json.loads((Path(__file__).resolve().parents[1]/'src/industrial_twin/static'/f'universal_{name}.json').read_text());self.assertEqual(simulate(p)['summary']['delivered'],expected)
                p['planning_sources']={'finished':'make:Q10'};p['execution_policy']='planned';r=simulate(p);self.assertEqual(r['summary']['audit_errors'],0);self.assertTrue(all(x['executed']<=x['planned'] and x['unexecuted']==x['planned']-x['executed'] for x in r['execution']))
    def test_traceability_across_split_and_rejoin(self):
        p=furniture();p.update(execution_policy='planned',traceability=True);r=simulate(p);g=r['genealogy'];self.assertEqual(r['summary']['delivered'],36);self.assertEqual(g['summary']['audit_errors'],0)
        lots={x['lot']:x for x in g['lots']};self.assertTrue(g['transfers']);self.assertEqual(sum(x['qty'] for e in g['deliveries'] for x in e['parts']),36)
        for delivery in g['deliveries']:
            for part in delivery['parts']:
                packed=lots[part['lot']];self.assertEqual(packed['origin'],'manufacture');assembly=lots[packed['parents'][0]['lot']];self.assertIn(assembly['source'],('assemble-desk','assemble-shelf'));self.assertGreaterEqual(len(assembly['parents']),2)
                self.assertTrue(all(x['lot']<assembly['lot'] for x in assembly['parents']))
    def test_trace_scrap(self):
        p=example();p['stations'][0]['reject_pct']=100;p['traceability']=True;r=simulate(p);self.assertEqual(r['genealogy']['summary']['audit_errors'],0);self.assertEqual(len(r['genealogy']['scrap']),10)
    def test_mesh_validation_and_roundtrip(self):
        p=furniture();a={'id':'mesh','name':'Fixture','type':'custom_mesh','x':0,'z':0,'yaw':0,'params':{'width':2.,'depth':1.,'height':1.},'mesh':{'vertices':[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],'triangles':[[0,1,2],[0,1,3],[1,2,3]]}}
        q=capture(p,'assembly',[a],{});validate(q);self.assertEqual(q['geometry']['assembly']['assets'][0],a)
        a['mesh']['triangles'][0]=[1,1,2]
        with self.assertRaises(ValueError):capture(p,'assembly',[a],{})
