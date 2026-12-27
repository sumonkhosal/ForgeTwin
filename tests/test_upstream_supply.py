import unittest
from copy import deepcopy
from types import SimpleNamespace
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_operations import schedule
from industrial_twin.enterprise_v100 import build
from industrial_twin.upstream_supply import DEFAULT_POLICY, POOLS, report, validate

class UpstreamTests(unittest.TestCase):
    def test_shared_contention_and_sequence(self):
        policy={k:{'daily_capacity':10,'slots':1} for k in POOLS}
        s=SimpleNamespace(c={'upstream_policy':policy},t=0)
        a=schedule(s,'x',{'lead_h':1},10);b=schedule(s,'y',{'lead_h':1},10)
        self.assertEqual(a['arrival'],3*1440+60)
        self.assertEqual(b['arrival'],4*1440+60)
        self.assertEqual(b['upstream_lot'][0]['queue_min'],1440)
    def test_existing_policy_composes(self):
        p={k:{'daily_capacity':10,'slots':1} for k in POOLS}
        s=SimpleNamespace(c={'upstream_policy':p,'supplier_policy':{'x':{'daily_capacity':10,'slots':1,'hold_days':1}}},t=0)
        a=schedule(s,'x',{'lead_h':1},10)
        self.assertEqual(a['supplier_release'],4*1440)
        self.assertEqual(a['arrival'],5*1440+60)
    def test_validation(self):
        p=deepcopy(DEFAULT_POLICY);p[POOLS[0]]['slots']=True
        with self.assertRaises(ValueError):validate(p)
        for n in (car,survey):
            c=n.validate();c['upstream_policy']={}
            with self.assertRaises(ValueError):n.validate(c)
    def test_audit_tamper(self):
        policy=deepcopy(DEFAULT_POLICY);s=SimpleNamespace(c={'upstream_policy':policy},t=0)
        p={'id':0,'ordered':0,'buffer':'x','qty':10,**schedule(s,'x',{'lead_h':1},10)}
        c={'days':2,'upstream_policy':policy}
        self.assertFalse(report([p],c)['errors']);p['upstream_lot'][1]['qty']+=1
        self.assertTrue(report([p],c)['errors'])
    def test_real_runs_conserve_stock(self):
        for n in (car,survey):
            with self.subTest(network=n.SCHEMA):
                c=n.validate();c.update(days=4,initial_kits=0,upstream_policy=deepcopy(DEFAULT_POLICY))
                baseline=n.simulate({k:v for k,v in c.items() if k!='upstream_policy'})
                r=n.simulate(c);e=build(r,n);u=e['operations']['upstream']
                self.assertTrue(u['enabled']);self.assertEqual(len(u['records']),3*len(r['purchases']))
                self.assertFalse(u['errors']);self.assertFalse(e['audit']['material_discrepancies']);self.assertFalse(e['audit']['source_errors']);self.assertFalse(e['audit']['identity_errors'])
                self.assertGreater(r['purchases'][0]['arrival'],baseline['purchases'][0]['arrival'])
                self.assertTrue(all(0<=m['occupancy_pct']<=100 for m in u['metrics']))
    def test_disabled_and_deterministic(self):
        c=survey.validate();c['days']=2;c['upstream_policy']=deepcopy(DEFAULT_POLICY)
        a=survey.simulate(c);b=survey.simulate(c)
        self.assertEqual(a['purchases'],b['purchases']);self.assertEqual(a['fingerprint'],b['fingerprint'])
        del c['upstream_policy'];r=survey.simulate(c);self.assertFalse(build(r,survey)['operations']['upstream']['enabled'])
