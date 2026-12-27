import unittest
from copy import deepcopy
from test_universal_project import example
from test_universal_spatial_v150 import spatial_fixture
from industrial_twin.universal_project import blank,schema,simulate,validate
from industrial_twin.universal_geometry import capture,layout_report
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release
from industrial_twin.universal_enterprise import plan,compare

def fixture():
    p=blank();p.update(days=1,traceability=True,detail_playback=True)
    p['plants']=[dict(id='hall',name='Hall',workers=2,shift_hours=24,width=40,depth=30)]
    p['materials']=[dict(id=k,name=k) for k in ('raw','product')]
    p['buffers']=[dict(id=k,plant='hall',material=k,capacity=100,initial=n) for k,n in [('raw',48),('product',0)]]
    p['stations']=[dict(schema()['defaults']['stations'],id='make',plant='hall',positions=2,minutes=60,inputs={'raw':1},output='product')]
    p['demand']=[dict(id='customer',buffer='product',daily=48)]
    assets=[dict(id=k,name=k,type='bench',x=x,z=0,yaw=0,params=dict(width=2,depth=2,height=1)) for k,x in [('machine-a',-5),('machine-b',5)]]
    p=capture(p,'hall',assets,{'make':'machine-a'})
    p['machine_slots']={'make':[{'asset':k,'outages':[]} for k in ('machine-a','machine-b')]}
    return p

class ResourceTests(unittest.TestCase):
    def test_slots_preserve_baseline_and_unique_jobs(self):
        p=fixture();old=deepcopy(p);del old['machine_slots'];a=simulate(old);r=simulate(p)
        self.assertEqual(r['summary'],a['summary']);self.assertEqual(r['summary']['delivered'],48)
        self.assertEqual([s['completed'] for s in r['machine_slots']],[24,24]);self.assertEqual(r['snapshots'][0]['busy_slots'],{'make':[0,1]})
        self.assertEqual({e['asset'] for e in r['events'] if e['kind']=='start'},{'machine-a','machine-b'})
        self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_individual_outage_capacity(self):
        p=fixture();p['machine_slots']['make'][0]['outages']=[[0,1440]];r=simulate(p)
        self.assertEqual(r['summary']['delivered'],24);self.assertEqual([x['completed'] for x in r['machine_slots']],[0,24]);self.assertEqual(r['genealogy']['summary']['audit_errors'],0)
    def test_partial_outage_boundary(self):
        p=fixture();p['machine_slots']['make'][0]['outages']=[[30,120]];r=simulate(p)
        start=[e['t'] for e in r['events'] if e['kind']=='start' and e['slot']==0];self.assertEqual(start[0],120)
    def test_invalid_slot_mapping_and_count(self):
        p=fixture();p['machine_slots']['make'][1]['asset']='machine-a'
        with self.assertRaisesRegex(ValueError,'duplicated'):validate(p)
        p=fixture();p['stations'][0]['positions']=3
        with self.assertRaisesRegex(ValueError,'count'):validate(p)
        p=fixture();p['machine_slots']['make'][0]['asset']='machine-b'
        with self.assertRaisesRegex(ValueError,'primary'):validate(p)
    def test_asset_remove_guard(self):
        p=fixture()
        with self.assertRaisesRegex(ValueError,'missing'):capture(p,'hall',p['geometry']['hall']['assets'][:1],p['geometry']['hall']['bindings'])
    def test_portable_release(self):
        p=fixture();self.assertEqual(unpack(pack(p)),p);self.assertEqual(verify_release(unpack(pack(release(p,'R1','')))),p)
    def test_shared_carrier_and_pending_trace(self):
        p=fixture();p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':60}};r=simulate(p)
        self.assertEqual(r['summary']['delivered'],23); self.assertEqual(r['local_handling'][0]['arrived'],23);self.assertEqual(r['local_handling'][0]['queued'],25);self.assertGreater(r['local_handling'][0]['queue_min'],0)
        self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0);self.assertEqual(r['ledger'][1]['reserved'],25)
        p['local_handling']['hall']['carriers']=2;q=simulate(p);self.assertEqual(q['summary']['delivered'],46)
        self.assertTrue(any(x['kind']=='make' and x['due_min']-x['release_min']==120 for x in plan(p)['orders']))
    def test_buffer_link_drives_route(self):
        p=spatial_fixture();p['buffer_access']={'out':p['spatial_routes']['move']['start'],'in':p['spatial_routes']['move']['end']};p['spatial_routes']['move'].update(start={'buffer':'out'},end={'buffer':'in'})
        a=simulate(p);p['geometry']['mix']['assets'][0]['x']=5;b=simulate(p)
        self.assertEqual((a['spatial_routes'][0]['lead_min'],b['spatial_routes'][0]['lead_min']),(181,31));self.assertEqual(b['summary']['delivered'],10)
        del p['buffer_access']['in']
        with self.assertRaisesRegex(ValueError,'buffer access'):validate(p)
    def test_aisle_marker_nonblocking(self):
        p=spatial_fixture();a=simulate(p);g=p['geometry']['mix'];g['assets'].append(dict(id='aisle',name='Aisle',type='aisle_marker',x=0,z=10,yaw=0,params=dict(width=12,depth=2,height=.1)));b=simulate(p);self.assertEqual(a['spatial_routes'],b['spatial_routes'])
    def test_capacity_compare_explicit_guard(self):
        with self.assertRaisesRegex(ValueError,'Clear explicit'):compare(fixture(),'make',3,1)

    def test_demand_allocated_route_waits_for_orders(self):
        p=example();p['demand'][0]['daily']=3;p['route_demand']={'move':'order'};r=simulate(p)
        self.assertEqual(r['summary']['delivered'],3);self.assertEqual(r['demand_allocation'][0]['allocated'],3);self.assertEqual(min(e['t'] for e in r['events'] if e['kind']=='departure'),360)
        self.assertEqual(r['summary']['audit_errors'],0)
    def test_explicit_cross_station_scrap_credit(self):
        p=example();p['stations'][1]['reject_pct']=100;p['demand'][0]['daily']=2;p['demand_release']={'form':{'customers':['order'],'allowance':0}};a=simulate(p)
        p['demand_release']['form']['scrap_sources']=['glaze'];b=simulate(p)
        self.assertEqual(a['stations'][0]['started'],2);self.assertEqual(b['stations'][0]['started'],10);self.assertEqual(b['summary']['audit_errors'],0)
