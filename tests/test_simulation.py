import unittest
from dataclasses import replace
from industrial_twin.simulation import Plant, Scenario


class PlantTests(unittest.TestCase):
    def test_initial_empty(self):
        p=Plant('t'); s=p.snapshot()
        self.assertEqual(s['metrics']['created'],0)
        self.assertEqual(s['metrics']['delivered'],0)
        self.assertEqual(s['origin'],'SIMULATED')
    def test_progress(self):
        p=Plant('t'); p.step(100)
        self.assertGreater(p.completed,3)
        self.assertGreater(p.created,p.completed)
    def test_inventory_conservation_each_tick(self):
        p=Plant('t')
        for _ in range(250):
            p.step()
            self.assertTrue(p.check_inventory_invariant())
    def test_determinism_events(self):
        a=Plant('same');b=Plant('same')
        a.step(160);b.step(160)
        self.assertEqual(a.snapshot(),b.snapshot())
        self.assertEqual(a.take_events(),b.take_events())
    def test_determinism_with_faults(self):
        a=Plant('same'); b=Plant('same')
        for p in (a,b):
            p.step(50);p.set_fault('agv_failure',True);p.step(100)
            p.set_fault('agv_failure',False);p.step(50)
        self.assertEqual(a.snapshot(),b.snapshot())
    def test_outfeed_jam_interlock(self):
        p=Plant('t');p.set_fault('outfeed_jam',True);p.step(100)
        self.assertEqual(p.completed,0)
        self.assertEqual(p.snapshot()['asset_states']['hall1/conveyor/outfeed'],'BLOCKED')
    def test_cnc_fault_interlock(self):
        p=Plant('t');p.set_fault('cnc_failure',True);p.step(100)
        self.assertEqual(p.completed,0)
    def test_robot_fault(self):
        p=Plant('t');p.set_fault('robot_failure',True);p.step(100)
        self.assertEqual(p.completed,0)
    def test_agv_fault(self):
        p=Plant('t');p.set_fault('agv_failure',True);p.step(100)
        self.assertEqual(p.completed,0)
        self.assertLessEqual(len(p.output_buffer),p.config.output_capacity)
    def test_robot_recovery(self):
        p=Plant('t');p.set_fault('robot_failure',True);p.step(60);p.set_fault('robot_failure',False);p.step(150)
        self.assertGreater(p.completed,0)
    def test_agv_recovery(self):
        p=Plant('t');p.set_fault('agv_failure',True);p.step(100);p.set_fault('agv_failure',False);p.step(100)
        self.assertGreater(p.completed,0)
        self.assertTrue(p.check_inventory_invariant())
    def test_sensor_stuck_on(self):
        p=Plant('t');p.set_fault('sensor_stuck_on',True)
        self.assertTrue(p.snapshot()['sensor_states']['hall1/sensor/pe02'])
    def test_quality_stale(self):
        p=Plant('t');p.set_fault('telemetry_disconnect',True)
        self.assertEqual(p.snapshot()['source_quality'],'STALE')
    def test_oee_not_fabricated(self):
        p=Plant('t');p.step(150)
        self.assertIsNone(p.snapshot()['metrics']['quality_qualified_oee'])
    def test_invalid_fault(self):
        p=Plant('t')
        with self.assertRaises(ValueError):p.set_fault('physical_shutdown',True)
        with self.assertRaises(ValueError):p.set_fault('agv_failure','true')
    def test_invalid_step(self):
        p=Plant('t')
        for v in (0,-1,1.4,True,10001):
            with self.subTest(v=v),self.assertRaises(ValueError):p.step(v)
    def test_custom_scenario_changes_throughput(self):
        a=Plant('a');b=Plant('b',replace(Scenario(),cnc_process_s=18));a.step(200);b.step(200)
        self.assertGreater(a.completed,b.completed)
    def test_event_schema(self):
        p=Plant('t');p.step(5)
        events=p.take_events()
        self.assertTrue(events)
        self.assertEqual(len(set(e['event_id'] for e in events)),len(events))
        self.assertTrue(all(e['origin']=='SIMULATED' for e in events))
        self.assertTrue(all(e['schema_version']=='idt.v1' for e in events))
        self.assertTrue(all(e['observed_at'].endswith('+00:00') for e in events))
    def test_scenario_positive(self):
        with self.assertRaises(ValueError):Scenario(cnc_process_s=0)

if __name__=='__main__':unittest.main()
