import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from industrial_twin.fries_factory import EXAMPLE, STAGES, THERMAL, FriesWorkspace, analyze, compare_scenarios, effective_capacity, potato_grade, staffing_study, thermal_temperature, validate

class FriesFactoryTests(unittest.TestCase):
    def setUp(self):
        self.c=copy.deepcopy(EXAMPLE)
    def test_station_count(self):self.assertEqual(len(STAGES),18)
    def test_workers_included_in_metrics(self):
        s=analyze(self.c)['summary'];self.assertEqual(s['assigned_workers'],sum(self.c['workers'].values())+sum(self.c['support_workers'].values()))
    def test_nominal_positive_output(self):
        s=analyze(self.c)['summary'];self.assertGreater(s['finished_kg_h'],200);self.assertLess(s['finished_kg_h'],s['raw_kg_h'])
    def test_nominal_grade_fraction_sum(self):self.assertAlmostEqual(sum(potato_grade(45,95).values()),1,delta=.0001)
    def test_grade_rejects_when_narrower(self):
        self.assertLess(potato_grade(60,85)['accepted'],potato_grade(35,125)['accepted'])
    def test_changing_size_threshold_changes_yield(self):
        before=analyze(self.c)['summary']['finished_kg_h'];self.c['grade_min_mm']=68;self.assertLess(analyze(self.c)['summary']['finished_kg_h'],before)
    def test_increased_raw_input_eventually_bottlenecks(self):
        self.c['raw_input_kg_h']=14500;res=analyze(self.c);self.assertGreater(res['summary']['queued_mass_kg_h'],0)
    def test_waived_staff_stops_manual_trim(self):
        self.c['workers']['trim']=0;self.assertEqual(analyze(self.c)['summary']['finished_kg_h'],0)
    def test_waived_staff_stops_bagger(self):
        self.c['workers']['bagger']=0;self.assertEqual(analyze(self.c)['summary']['finished_kg_h'],0)
    def test_more_staff_may_raise_capacity(self):
        a=effective_capacity('trim',3200,3,2,self.c);b=effective_capacity('trim',3200,3,4,self.c);self.assertGreater(b,a)
    def test_thermal_convergence(self):
        target=THERMAL['freezer']['target'];a=thermal_temperature('freezer',target,0);b=thermal_temperature('freezer',target,3600);self.assertLess(abs(b-target),abs(a-target))
    def test_other_temperature_range_rejected(self):
        self.c['targets_c']['fryer']=250
        with self.assertRaises(ValueError):validate(self.c)
    def test_inverted_grade_rejected(self):
        self.c['grade_min_mm']=84;self.c['grade_max_mm']=85
        with self.assertRaises(ValueError):validate(self.c)
    def test_nan_input_rejected(self):
        self.c['raw_input_kg_h']=math.nan
        with self.assertRaises(ValueError):validate(self.c)
    def test_extra_field_rejected(self):
        self.c['plc_write']=True
        with self.assertRaises(ValueError):validate(self.c)
    def test_bool_not_number(self):
        self.c['raw_input_kg_h']=True
        with self.assertRaises(ValueError):validate(self.c)
    def test_negative_staff_rejected(self):
        self.c['workers']['trim']=-1
        with self.assertRaises(ValueError):validate(self.c)
    def test_invalid_layout_rejected(self):
        self.c['layout']['wash']['x']=30
        with self.assertRaises(ValueError):validate(self.c)
    def test_clashing_station_footprints_rejected(self):
        self.c['layout']['wash']['x']=self.c['layout']['destone']['x']
        with self.assertRaises(ValueError):validate(self.c)
    def test_sensor_audit_provenance(self):
        doc=analyze(self.c)
        self.assertEqual(doc['sensor_audit']['origin'],'SIMULATED')
        self.assertGreaterEqual(doc['sensor_audit']['missing_virtual_rfid_reads'],0)
        self.assertEqual(len(doc['sensor_audit']['synthetic_laser_ranges_m']),3)
    def test_invalid_forklift_rejected(self):
        self.c['forklift_count']=9
        with self.assertRaises(ValueError):validate(self.c)
    def test_loss_accounting_stage(self):
        result=analyze(self.c)
        for row in result['stages']:
            self.assertAlmostEqual(row['processed_kg_h']-row['output_kg_h']+row['oil_added_kg_h'],row['rejected_or_evaporated_kg_h'],delta=.15)
    def test_comparisons_are_independent(self):
        before=copy.deepcopy(self.c);rs=compare_scenarios(self.c);self.assertEqual(len(rs),5);self.assertEqual(self.c,before)
    def test_staffing_study_budget_cap(self):
        with self.assertRaises(ValueError):staffing_study(self.c,31)
    def test_staffing_study_for_understaffed_line(self):
        self.c['workers']['trim']=1
        r=staffing_study(self.c,5)
        self.assertGreaterEqual(r['result_kg_h'],r['initial_kg_h'])
    def test_shift_hours_multiplier(self):
        a=analyze(self.c)['summary']['finished_kg_per_shift'];self.c['shift_hours']=16;self.assertAlmostEqual(analyze(self.c)['summary']['finished_kg_per_shift'],2*a,delta=1.1)
    def test_return_copy_not_mutated(self):
        c=validate(self.c);c['workers']['trim']=9;self.assertNotEqual(self.c['workers']['trim'],9)
    def test_scene_exposes_limitations(self):
        d=FriesWorkspace(':memory:').scene()
        self.assertFalse(d['validated_food_process']);self.assertFalse(d['biometric_recognition']);self.assertFalse(d['physical_control_enabled'])
    def test_revision_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=str(Path(tmp)/'pilot.db');w=FriesWorkspace(db);c=copy.deepcopy(w.config)
            c['workers']['trim']=4
            a=w.save(c,1);self.assertEqual(a['revision'],2)
            with self.assertRaises(ValueError):w.save(c,1)
            restored=FriesWorkspace(db);self.assertEqual(restored.scene()['config']['workers']['trim'],4)
    def test_bad_document_does_not_replace_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=FriesWorkspace(str(Path(tmp)/'p.db'));c=copy.deepcopy(w.config);c['workers']['trim']=-10
            with self.assertRaises(ValueError):w.save(c,1)
            self.assertEqual(w.revision,1)

if __name__=='__main__':unittest.main()
