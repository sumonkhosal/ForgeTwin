from copy import deepcopy
import unittest
from test_universal_project import example
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_geometry import capture
from industrial_twin.universal_spatial import resolve_spatial
from industrial_twin.universal_enterprise import plan
from industrial_twin.universal_release import release,verify_release


def spatial_fixture():
    p=example();p['stations'][1]['plant']='mix';p['stations'][1]['x']=14;p['stations'][1]['z']=14
    for b in p['buffers']:
        b['plant']='mix'
    p['plants'][0].update(width=40,depth=40)
    p['routes'][0].update(interval_min=1,capacity=1,fleet=1,cost_eur=4)
    a={'id':'dock','type':'loading_dock','name':'Dock','x':-10,'z':10,'yaw':0,'params':{'width':2,'depth':2,'height':1}}
    p=capture(p,'mix',[a],{})
    p['spatial_routes']={'move':{'start':{'asset':'dock','x':2,'z':0},'end':{'asset':'','x':10,'z':10},'speed_m_min':.1,'handling_min':1,'clearance':.5,'grid':.5,'cost_eur_m':.25}}
    return p

class SpatialTests(unittest.TestCase):
    def test_layout_changes_actual_time_cost_and_delivery(self):
        p=spatial_fixture();a=simulate(p);orig=deepcopy(p);p['geometry']['mix']['assets'][0]['x']=5;b=simulate(p)
        self.assertEqual(a['spatial_routes'][0]['distance_m'],18);self.assertEqual(b['spatial_routes'][0]['distance_m'],3)
        self.assertEqual(a['spatial_routes'][0]['lead_min'],181);self.assertEqual(b['spatial_routes'][0]['lead_min'],31)
        self.assertLess(a['summary']['delivered'],b['summary']['delivered']);self.assertEqual(b['summary']['delivered'],10)
        for project,r in [(orig,a),(p,b)]:
            self.assertEqual(r['summary']['audit_errors'],0);self.assertAlmostEqual(r['cost']['transport_eur'],r['routes'][0]['trips']*r['spatial_routes'][0]['cost_eur']);self.assertEqual(verify_release(release(project,'A','test')),project)
            orders=plan(project)['orders'];self.assertTrue(any(o['kind']=='transfer' and o['due_min']-o['release_min']==r['spatial_routes'][0]['lead_min'] for o in orders))
    def test_planned_trace(self):
        p=spatial_fixture();p['execution_policy']='planned';p['traceability']=True;r=simulate(p);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0);self.assertEqual(r['spatial_routes'][0]['lead_min'],181)
    def test_invalid_interplant(self):
        p=spatial_fixture();p['buffers'][2]['plant']='finish';p['buffers'][3]['plant']='finish';p['stations'][1]['plant']='finish'
        with self.assertRaisesRegex(ValueError,'same hall'):validate(p)
    def test_blocked_point_and_missing_asset(self):
        p=spatial_fixture();p['spatial_routes']['move']['start']['x']=0
        with self.assertRaisesRegex(ValueError,'blocked'):simulate(p)
        p['spatial_routes']['move']['start']['asset']='missing'
        with self.assertRaisesRegex(ValueError,'missing asset'):validate(p)
    def test_rotation_and_no_mutation(self):
        p=spatial_fixture();p['geometry']['mix']['assets'][0]['yaw']=90;orig=deepcopy(p);r=resolve_spatial(p,validate(p))['move'];self.assertEqual(r['waypoints'][0],[-10,12]);self.assertEqual(p,orig)
    def test_outage_blocks_overlap_and_resumes(self):
        p=example();p['station_outages']={'form':[[5,100]]};r=simulate(p);starts=[e['t'] for e in r['events'] if e['kind']=='start' and e['station']=='form'];self.assertEqual(min(starts),100);self.assertEqual(r['summary']['delivered'],10);self.assertGreater(r['stations'][0]['outage_idle_min'],0)
    def test_explicit_demand_release(self):
        p=example();p['demand_release']={'form':{'customers':['order'],'allowance':0}};r=simulate(p);self.assertEqual(min(e['t'] for e in r['events'] if e['kind']=='start' and e['station']=='form'),360);self.assertEqual(r['summary']['delivered'],10)
