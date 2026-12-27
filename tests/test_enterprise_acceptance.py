import unittest
from copy import deepcopy
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_acceptance import audit
from industrial_twin.upstream_supply import DEFAULT_POLICY

class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r=car.simulate()
    def test_identity_location_replay(self):
        for n,r in [(car,self.r),(survey,survey.simulate())]:
            with self.subTest(network=n.SCHEMA):
                a=audit(r,n)
                self.assertFalse(a['errors']);self.assertEqual(a['delivered_genealogies'],r['summary']['delivered']);self.assertGreater(a['identity_events'],0)
    def test_upstream_run_replay(self):
        c=survey.validate();c['upstream_policy']=deepcopy(DEFAULT_POLICY);r=survey.simulate(c)
        self.assertFalse(audit(r,survey)['errors'])
    def test_tampered_shipment(self):
        r=deepcopy(self.r);s=r['shipments'][0];s['tokens'][0]=next(k for k,t in r['tokens'].items() if t['source']=='opening stock')
        self.assertTrue(audit(r,car)['errors'])
    def test_tampered_receipt(self):
        r=deepcopy(self.r);r['purchases'][0]['qty']+=1
        self.assertTrue(any('receipt count' in e['reason'] for e in audit(r,car)['errors']))
    def test_tampered_input(self):
        r=deepcopy(self.r);r['jobs'][5]['inputs'][0]=r['jobs'][0]['inputs'][0]
        self.assertTrue(audit(r,car)['errors'])
