import unittest
from copy import deepcopy
from industrial_twin import multiplant_v065 as car,uav_network_v068 as survey
from industrial_twin.enterprise_capacity import resource_report,automotive_trial,automotive_reference
from industrial_twin.enterprise_v100 import build

class CapacityTests(unittest.TestCase):
    def test_both_partitions(self):
        for n in (car,survey):
            c=n.validate();c['days']=2
            r=n.simulate(c);d=build(r,n)['operations']['capacity_diagnostics'];self.assertFalse(d['errors'])
            for x in d['rows']:
                self.assertEqual(sum(x['minutes'].values()),x['calendar_min'])
                self.assertEqual(x['calendar_min'],2*1440*x['positions'])
    def test_corruption(self):
        c=car.validate();c['days']=1;r=car.simulate(c);r['stage_metrics'][0]['busy_machine_min']+=1
        self.assertEqual(resource_report(r,car)['errors'],['E10'])
    def test_trial_exact_replay_and_no_mutation(self):
        c=car.validate();c['days']=3;old=deepcopy(c);r=automotive_trial(c,'E10',.8)
        self.assertEqual(c,old);self.assertEqual(r['base']['fingerprint'],car.simulate(c)['fingerprint'])
        c['cycle_multiplier']['E10']=.8;trial=car.simulate(c)
        self.assertEqual(r['trial']['fingerprint'],trial['fingerprint']);self.assertEqual(r['trial']['delivered'],trial['summary']['delivered'])
        self.assertEqual(r['delivery_delta'],r['trial']['delivered']-r['base']['delivered'])
    def test_bad_trials(self):
        for stage,factor in [('unknown',.8),('E10',True),('E10',1),('E10',float('nan')),('E10',2)]:
            with self.assertRaises(ValueError):automotive_trial(None,stage,factor)
        c=car.validate();c['cycle_multiplier']['E10']=.25
        with self.assertRaises(ValueError):automotive_trial(c,'E10',.5)
    def test_reference(self):
        for stage,kind in [('E10','cam'),('B10','robot')]:
            a=automotive_reference(stage);b=automotive_reference(stage)
            self.assertEqual(a['stage'],stage);self.assertEqual(a['kind'],kind);self.assertGreater(a['duration_s'],0);self.assertEqual(a['evidence_sha256'],b['evidence_sha256']);self.assertIn('not released',a['relation'])
        with self.assertRaises(ValueError):automotive_reference('C40')
