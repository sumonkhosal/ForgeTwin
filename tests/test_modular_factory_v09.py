import json,math,hashlib,unittest
from pathlib import Path
import trimesh
from industrial_twin.ergonomics_v09 import Worker,Task,evaluate,report
R=Path(__file__).resolve().parents[1]
D=json.loads((R/'godot_factory/data/modular_catalog.json').read_text())
AS=R/'godot_factory/assets/models'
class ModularCatalogTests(unittest.TestCase):
 def test_thirty_six_independent_machine_types(self):
  self.assertEqual(36,D['machine_count']);self.assertEqual(41,len(D['assets']))
  self.assertEqual(36,len([a for a in D['assets'] if a['category']!='People & ergonomics']))
 def test_unique_slugs(self):self.assertEqual(41,len({a['id'] for a in D['assets']}))
 def test_each_is_renderable(self):
  for a in D['assets']:
   with self.subTest(asset=a['id']):
    s=trimesh.load(AS/(a['id']+'.glb'),force='scene')
    self.assertGreater(len(s.geometry),8)
    self.assertTrue((AS/(a['id']+'.glb')).read_bytes().startswith(b'glTF'))
 def test_cad_export_all(self):
  for a in D['assets']:
   with self.subTest(asset=a['id']):
    self.assertTrue((R/'assets/cad/step'/(a['id']+'.step')).exists())
 def test_five_family_categories(self):
  self.assertEqual(5,len({a['category'] for a in D['assets'] if a['category']!='People & ergonomics'}))
 def test_workers_exist(self):
  for name in ('worker_seated','worker_standing','worker_walking','workbench_manual','workbench_inspection'):
   self.assertIn(name,{a['id'] for a in D['assets']})
 def test_scene_and_ui(self):
  scene=(R/'godot_factory/scripts/Main.gd').read_text()
  self.assertIn('modular_catalog.json',scene)
  self.assertIn('_add_equipment()',scene)
  self.assertIn('_update_ergo_overlay()',scene)
  self.assertIn('_filter_catalog(',scene)
  self.assertIn('func _load_pending_library_block',scene)
  gallery=(R/'godot_factory/scripts/BlockCatalog.gd').read_text()
  self.assertIn('All categories',gallery)
  self.assertIn('forge_pending_block.json',gallery)
 def test_metadata_does_not_claim_oem_accuracy(self):
  for a in D['assets']:self.assertIn('Conceptual',a['accuracy'].capitalize()) if a['id'].startswith('worker') else self.assertNotIn('OEM measured', a['accuracy'].replace('not OEM measured',''))

class ErgonomicPlanningTests(unittest.TestCase):
 def test_near_reach(self):
  a=evaluate(Worker('a'),Task('t',surface_height_m=1.06,horizontal_reach_m=.30,shift_duration_h=4))
  self.assertEqual('no model flags',a['classification']);self.assertFalse(a['validated'])
 def test_long_reach_flags(self):
  a=evaluate(Worker('w',height_m=1.60),Task('t',horizontal_reach_m=.78))
  self.assertIn('EXTENDED_REACH_OUTSIDE_MODEL',{f['code'] for f in a['flags']})
 def test_tall_vs_short(self):
  short=evaluate(Worker('a',height_m=1.55),Task('t',horizontal_reach_m=.60))
  tall=evaluate(Worker('b',height_m=1.95),Task('t',horizontal_reach_m=.60))
  self.assertLess(short['computed']['max_reach_model_m'],tall['computed']['max_reach_model_m'])
 def test_height_review(self):
  a=evaluate(Worker('a'),Task('t',surface_height_m=.52))
  self.assertIn('WORK_HEIGHT_DEVIATION_LARGE',{f['code'] for f in a['flags']})
 def test_load_review(self):
  a=evaluate(Worker('a'),Task('t',load_kg=13))
  self.assertIn('LOAD_REQUIRES_FORMAL_REVIEW',{f['code'] for f in a['flags']})
 def test_repetition_review(self):
  a=evaluate(Worker('a'),Task('t',repetitions_per_minute=25))
  self.assertIn('HIGH_REPETITION',{f['code'] for f in a['flags']})
 def test_prolonged_standing(self):
  a=evaluate(Worker('a'),Task('t',shift_duration_h=9))
  self.assertIn('PROLONGED_STANDING',{f['code'] for f in a['flags']})
 def test_seated_not_prolonged_standing(self):
  a=evaluate(Worker('a',posture='seated'),Task('t',shift_duration_h=9,surface_height_m=.74))
  self.assertNotIn('PROLONGED_STANDING',{f['code'] for f in a['flags']})
 def test_invalid_inputs(self):
  for height in (-1,float('nan'),5):
   with self.assertRaises(ValueError):evaluate(Worker('x',height_m=height),Task('t'))
 def test_report(self):
  r=report([{'worker':{'worker_id':'w'},'task':{'task_id':'t','horizontal_reach_m':.9}}])
  self.assertEqual(r['people_count'],1);self.assertEqual(r['flagged_workstations'],1)
 def test_empty_report(self):self.assertEqual(report([])['people_count'],0)
if __name__=='__main__':unittest.main()
