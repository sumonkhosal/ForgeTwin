import tempfile
import unittest
from pathlib import Path
from industrial_twin.runtime import Runtime
from industrial_twin.planner import shortest_path, rule_based_diagnostics


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.rt=Runtime(str(Path(self.temp.name)/'run.db'),auto_start=False)
    def tearDown(self):
        self.rt.close();self.temp.cleanup()
    def test_paused_initial(self):
        self.assertFalse(self.rt.state()['running'])
    def test_advance(self):
        result=self.rt.action('advance',120)
        self.assertEqual(result['virtual_time_s'],120)
        self.assertGreater(result['metrics']['delivered'],0)
    def test_step_pauses(self):
        self.rt.action('start')
        self.assertFalse(self.rt.action('step')['running'])
    def test_reset_creates_new_run(self):
        first=self.rt.state()['run_id'];self.rt.action('advance',15);self.rt.action('reset')
        self.assertNotEqual(first,self.rt.state()['run_id'])
        self.assertIn(first,{r['run_id'] for r in self.rt.runs()['runs']})
        self.assertEqual(self.rt.replay(10,first)['state']['virtual_time_s'],10)
    def test_fault_reset(self):
        self.rt.fault('robot_failure',True)
        self.assertTrue(self.rt.state()['faults']['robot_failure'])
        self.rt.fault('robot_failure',False)
        self.assertFalse(self.rt.state()['faults']['robot_failure'])
    def test_commissioning(self):
        res=self.rt.commissioning()
        self.assertTrue(res['passed'],res)
        self.assertGreaterEqual(len(res['cases']),7)
    def test_commissioning_doesnt_mutate(self):
        s=self.rt.state()
        self.rt.commissioning()
        self.assertEqual(self.rt.state(),s)
    def test_comparison(self):
        c=self.rt.compare(180)
        self.assertGreater(c['model']['delivered'],c['reference']['delivered'])
        self.assertIn('SYNTHETIC',c['provenance'])
    def test_comparison_invalid(self):
        with self.assertRaises(ValueError):self.rt.compare(3)
    def test_security_descriptor(self):
        metadata=self.rt.metadata()
        self.assertEqual(metadata['physical_connectors'],[])
        self.assertFalse(metadata['writes_to_physical_devices'])
        self.assertFalse(metadata['industrial_safety_certified'])
    def test_route(self):
        route=shortest_path('dock','output_buffer')
        self.assertEqual(route['length_m'],5)
        self.assertEqual(route['waypoints'],['dock','agv_station','output_buffer'])
    def test_invalid_route(self):
        with self.assertRaises(ValueError):shortest_path('invalid','dock')
    def test_diagnostics(self):
        self.rt.fault('agv_failure',True)
        a=rule_based_diagnostics(self.rt.state())
        self.assertTrue(any(x['code']=='agv_failure' for x in a))
    def test_bad_action(self):
        with self.assertRaises(ValueError):self.rt.action('physical_start')
        with self.assertRaises(ValueError):self.rt.action('advance',1001)

if __name__=='__main__':unittest.main()
