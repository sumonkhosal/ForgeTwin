"""Scenario Studio, event-analytic, and report regression tests."""
from dataclasses import asdict
from pathlib import Path
import json
import tempfile
import unittest
from industrial_twin.scenario_lab import make_scenario, catalog, run_study, PRESETS
from industrial_twin.runtime import Runtime
from industrial_twin.storage import EventStore
from industrial_twin.simulation import Plant

class StudioScenarioTests(unittest.TestCase):
    def test_available_presets(self):
        self.assertEqual(len(catalog()['presets']), 5)
    def test_preset_configuration(self):
        self.assertEqual(make_scenario('slow_cnc').cnc_process_s, 15)
    def test_override_is_used(self):
        self.assertEqual(make_scenario('balanced', {'cnc_process_s': 22}).cnc_process_s, 22)
    def test_no_input_mutation(self):
        p={'cnc_process_s': 12}
        make_scenario('balanced',p)
        self.assertEqual(p,{'cnc_process_s':12})
    def test_invalid_preset(self):
        with self.assertRaises(ValueError):make_scenario('unknown')
    def test_unknown_field(self):
        with self.assertRaises(ValueError):make_scenario('balanced', {'plc_write': True})
    def test_string_number_rejected(self):
        with self.assertRaises(ValueError):make_scenario('balanced',{'arrival_every_s':'5'})
    def test_boolean_rejected(self):
        with self.assertRaises(ValueError):make_scenario('balanced',{'input_capacity':True})
    def test_zero_rejected(self):
        with self.assertRaises(ValueError):make_scenario('balanced',{'output_capacity':0})
    def test_huge_rejected(self):
        with self.assertRaises(ValueError):make_scenario('balanced',{'output_capacity':100})
    def test_study_coverage(self):
        result=run_study(300)
        self.assertEqual(len(result['results']),5)
        self.assertTrue(all(r['inventory_conserved'] for r in result['results']))
    def test_study_reproducible(self):
        self.assertEqual(run_study(90),run_study(90))
    def test_study_custom_horizon(self):
        self.assertEqual(run_study(200)['horizon_s'],200)
    def test_study_invalid_horizon(self):
        with self.assertRaises(ValueError):run_study(5)
    def test_study_invalid_names(self):
        with self.assertRaises(ValueError):run_study(200,presets=['oops'])
    def test_study_uses_variant(self):
        self.assertNotEqual(asdict(make_scenario('balanced')),asdict(make_scenario('slow_cnc')))

class StudioRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'events.sqlite3'
        self.rt=Runtime(str(self.path),auto_start=False)
    def tearDown(self):
        self.rt.close()
        self.temp.cleanup()
    def test_config_changes_isolated_run(self):
        old=self.rt.state()['run_id']
        self.rt.action('advance',steps=45)
        new=self.rt.apply_scenario('slow_cnc',{'cnc_process_s':19})
        self.assertNotEqual(old,new['run_id'])
        self.assertEqual(new['scenario']['cnc_process_s'],19)
        self.assertEqual(new['virtual_time_s'],0)
        self.assertFalse(new['running'])
        self.assertEqual(self.rt.replay(45,old)['state']['virtual_time_s'],45)
    def test_invalid_config_does_not_reset(self):
        old=self.rt.state()['run_id']
        with self.assertRaises(ValueError):self.rt.apply_scenario('bad')
        self.assertEqual(old,self.rt.state()['run_id'])
    def test_trends_include_final_tick(self):
        self.rt.action('advance',steps=185)
        report=self.rt.trends(max_points=25)
        self.assertEqual(report['points'][-1]['t'],185)
        self.assertLessEqual(len(report['points']),27)
        self.assertEqual(report['points'][-1]['delivered'],self.rt.state()['metrics']['delivered'])
    def test_trends_from_other_run(self):
        self.rt.action('advance',steps=48)
        old=self.rt.state()['run_id']
        self.rt.apply_scenario('fast_cell')
        self.assertEqual(self.rt.trends(old)['total_duration_s'],48)
    def test_part_trace(self):
        self.rt.action('advance',steps=110)
        t=self.rt.trace('W00001')
        names=[e['event_type'] for e in t['events']]
        self.assertIn('PART_CREATED',names)
        self.assertIn('PART_DELIVERED',names)
        self.assertEqual(t['origin'],'SIMULATED')
    def test_part_trace_invalid_id(self):
        with self.assertRaises(ValueError):self.rt.trace("W00001' OR 1=1")
    def test_run_report(self):
        self.rt.action('advance',steps=90)
        report=self.rt.run_report()
        self.assertEqual(report['time_horizon_s'],90)
        self.assertTrue(report['inventory_conserved'])
        self.assertFalse(report['physical_evidence'])
        self.assertEqual(report['metrics']['delivered'],self.rt.state()['metrics']['delivered'])
    def test_report_past_run(self):
        self.rt.action('advance',steps=30)
        old=self.rt.state()['run_id']
        self.rt.action('reset')
        self.assertEqual(self.rt.run_report(old)['time_horizon_s'],30)
    def test_report_missing_run(self):
        with self.assertRaises(ValueError):self.rt.run_report('nonexistent')
    def test_quality_per_asset(self):
        self.rt.fault('telemetry_disconnect',True)
        snap=self.rt.state()
        self.assertEqual(snap['asset_quality']['hall1/conveyor/infeed'],'STALE')
        self.assertEqual(snap['asset_quality']['hall1/cnc/cnc01'],'GOOD')
    def test_reset_keeps_selected_configuration(self):
        self.rt.apply_scenario('slow_cnc', {'cnc_process_s':21})
        self.rt.action('advance', steps=30)
        self.rt.action('reset')
        self.assertEqual(self.rt.state()['scenario']['cnc_process_s'],21)
        self.assertEqual(self.rt.state()['virtual_time_s'],0)

    def test_trends_use_latest_same_time_snapshot(self):
        self.rt.action('advance', steps=15)
        self.rt.fault('cnc_failure', True)
        points=self.rt.trends()['points']
        self.assertEqual(points[-1]['t'],15)
        self.assertEqual(points[-1]['active_faults'],1)

    def test_commissioning_expanded(self):
        result=self.rt.commissioning()
        self.assertTrue(result['passed'])
        self.assertEqual(result['count'],11)
    def test_report_summary(self):
        self.rt.action('advance',steps=70)
        summary=self.rt.event_summary()
        self.assertTrue(any(e['event_type']=='PART_CREATED' for e in summary['counts']))
    def test_study_does_not_affect_live(self):
        before=self.rt.state()
        self.rt.study(90)
        after=self.rt.state()
        self.assertEqual(before['run_id'],after['run_id'])
        self.assertEqual(before['virtual_time_s'],after['virtual_time_s'])
    def test_runtime_speed_validation(self):
        self.assertEqual(self.rt.set_interval(0.25)['tick_interval'],0.25)
        with self.assertRaises(ValueError):self.rt.set_interval(True)
        with self.assertRaises(ValueError):self.rt.set_interval(0)

if __name__=='__main__':unittest.main()
