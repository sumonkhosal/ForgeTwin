import unittest
from copy import deepcopy
from types import SimpleNamespace
from industrial_twin import upstream_transport as tr, upstream_supply as up
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_operations import schedule
from industrial_twin.enterprise_v100 import build

class TransportTest(unittest.TestCase):
    def policy(self):
        return {r:{'fleet':1,'load_capacity':6,'transit_min':60} for r in tr.ROUTES}
    def test_round_trip_and_lot_split(self):
        sim=SimpleNamespace(c={'upstream_transport_policy':self.policy()})
        end,loads=tr.dispatch(sim,tr.ROUTES[0],15,10)
        self.assertEqual([x['qty'] for x in loads],[6,6,3]);self.assertEqual(end,310)
        self.assertEqual([x['departure'] for x in loads],[10,130,250])
        end,loads=tr.dispatch(sim,tr.ROUTES[0],1,15);self.assertEqual(end,430)
    def test_legs_gate_receiving(self):
        c={'days':2,'upstream_policy':deepcopy(up.DEFAULT_POLICY),'upstream_transport_policy':self.policy()}
        s=SimpleNamespace(c=c,t=0);p={'id':1,'ordered':0,'buffer':'x','qty':15,**schedule(s,'x',{'lead_h':1},15)}
        rows=p['upstream_lot'];self.assertEqual(rows[1]['start'],rows[0]['transport'][-1]['arrival'])
        self.assertEqual(rows[2]['start'],rows[1]['transport'][-1]['arrival'])
        self.assertEqual(p['arrival'],rows[2]['finish']+60);self.assertFalse(up.report([p],c)['errors'])
    def test_corrupted_load_and_fleet_overlap(self):
        c={'days':2,'upstream_policy':deepcopy(up.DEFAULT_POLICY),'upstream_transport_policy':self.policy()}
        s=SimpleNamespace(c=c,t=0);p={'id':1,'ordered':0,'buffer':'x','qty':15,**schedule(s,'x',{'lead_h':1},15)}
        q=deepcopy(p);q['upstream_lot'][0]['transport'][0]['qty']=5;self.assertTrue(up.report([q],c)['errors'])
        q=deepcopy(p);loads=q['upstream_lot'][0]['transport'];loads[1].update(departure=loads[0]['departure'],arrival=loads[0]['arrival'],**{'return':loads[0]['return']});self.assertTrue(up.report([q],c)['errors'])
        q=deepcopy(p);q['upstream_lot'][0]['transport']=[];self.assertTrue(up.report([q],c)['errors'])
    def test_requires_pools_and_strict_validation(self):
        for n in (car,survey):
            c=n.validate();c['upstream_transport_policy']=self.policy()
            with self.assertRaises(ValueError):n.validate(c)
            c['upstream_policy']=deepcopy(up.DEFAULT_POLICY);c['upstream_transport_policy'][tr.ROUTES[0]]['fleet']=True
            with self.assertRaises(ValueError):n.validate(c)
    def test_network_integration(self):
        for n in (car,survey):
            with self.subTest(network=n.SCHEMA):
                c=n.validate();c.update(days=4,initial_kits=0,upstream_policy=deepcopy(up.DEFAULT_POLICY))
                a=n.simulate(c);c['upstream_transport_policy']=deepcopy(tr.DEFAULT);r=n.simulate(c);e=build(r,n)
                self.assertGreater(r['purchases'][0]['arrival'],a['purchases'][0]['arrival'])
                u=e['operations']['upstream'];self.assertFalse(u['errors']);self.assertTrue(u['transport']['loads'])
                self.assertFalse(e['audit']['material_discrepancies']);self.assertFalse(e['acceptance']['errors'])
                self.assertTrue(all(0<=x['calendar_occupancy_pct']<=100 for x in u['transport']['metrics']))
                self.assertEqual(r['fingerprint'],n.simulate(c)['fingerprint'])
