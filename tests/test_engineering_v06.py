import copy
import json
import math
import os
from pathlib import Path
import unittest

from industrial_twin.fries_factory import EXAMPLE
from industrial_twin.engineering_v06 import (SCHEMA_VERSION,equipment_catalog,thermal_pid_demo,staffing_model,discrete_shift,PIDController)
from industrial_twin.fleet_v06 import route,plan_fleet,virtual_factory_route

class EngineeringV06Tests(unittest.TestCase):
    def test_mass_balance(self):
        for hours in (.5,1,2):
            for batch in (25,100,250):
                report=discrete_shift(EXAMPLE,hours,batch)
                self.assertAlmostEqual(report['mass_balance_residual_kg'],0,places=4)
                self.assertAlmostEqual(report['input_kg']+report['added_oil_kg'],
                    report['removed_kg']+report['finished_kg']+report['wip_and_unstarted_kg'],places=2)
    def test_monotone_mass_loss(self):
        report=discrete_shift(EXAMPLE,1)
        for row in report['events']:
            expected=row['input_kg']-row['waste_kg']+row['added_oil_kg']
            self.assertAlmostEqual(row['output_kg'],expected,places=3)
    def test_event_ids_unique(self):
        report=discrete_shift(EXAMPLE,1)
        ids=[e['event_id'] for e in report['events']]
        self.assertEqual(len(ids),len(set(ids)))
    def test_finished_is_unique(self):
        r=discrete_shift(EXAMPLE,1)
        ids=[v['lot_id'] for v in r['completed_lots']]
        self.assertEqual(len(ids),len(set(ids)))
    def test_discrete_reproducibility(self):
        self.assertEqual(discrete_shift(EXAMPLE,.5),discrete_shift(copy.deepcopy(EXAMPLE),.5))
    def test_no_worker_effect(self):
        config=copy.deepcopy(EXAMPLE);config['workers']['casepack']=0
        result=discrete_shift(config,1)
        self.assertEqual(result['finished_kg'],0)
    def test_bad_batch(self):
        for value in (0,-1,501):
            with self.assertRaises(ValueError):discrete_shift(EXAMPLE,1,value)
    def test_staffing_break_time(self):
        a=staffing_model(EXAMPLE,break_minutes=0)
        b=staffing_model(EXAMPLE,break_minutes=90)
        self.assertGreaterEqual(b['workers_required_on_process'],a['workers_required_on_process'])
    def test_staffing_demand(self):
        a=staffing_model(EXAMPLE,demand_scale=.5)
        b=staffing_model(EXAMPLE,demand_scale=1.5)
        self.assertGreater(b['workers_required_on_process'],a['workers_required_on_process'])
    def test_staffing_bad_values(self):
        for demand in (0,2.5,float('nan')):
            with self.assertRaises(ValueError):staffing_model(EXAMPLE,demand_scale=demand)
    def test_pid_converges_example(self):
        result=thermal_pid_demo(82,35,360)
        self.assertLess(abs(result['final_error_c']),1)
        self.assertGreater(len(result['samples']),80)
    def test_pid_cooling(self):
        result=thermal_pid_demo(-25,0,800,cooling=True)
        self.assertLess(abs(result['final_error_c']),2)
    def test_pid_bounds(self):
        ctl=PIDController()
        for _ in range(100):
            self.assertTrue(0<=ctl.step(100,0,1)<=100)
    def test_pid_rejects_bad(self):
        with self.assertRaises(ValueError):PIDController().step(5,5,0)
    def test_catalog(self):
        report=equipment_catalog()
        self.assertIn('cnc',report['equipment'])
        self.assertIn('forklift',report['equipment'])
        self.assertIn('cobot',report['equipment'])
    def test_catalog_meters(self):
        for item in equipment_catalog()['equipment'].values():
            self.assertTrue(all(n>0 for n in item['dimensions_m']))
    def test_simple_route(self):
        r=route((0,0),(4,0),width=5,depth=3)
        self.assertEqual(r['steps'],4)
        self.assertEqual(r['path'][0],(0,0))
        self.assertEqual(r['path'][-1],(4,0))
    def test_route_blocked(self):
        r=route((0,0),(4,0),blocked={(2,0)},width=5,depth=3)
        self.assertGreater(r['steps'],4)
        self.assertNotIn((2,0),r['path'])
    def test_route_invalid_goal(self):
        with self.assertRaises(ValueError):route((0,0),(5,0),width=5,depth=3)
    def test_reservations(self):
        result=virtual_factory_route()
        paths=[x['path'] for x in result['plans']]
        for t in range(120):
            p=[path[min(t,len(path)-1)] for path in paths]
            self.assertEqual(len(p),len(set(p)))
            if t:
                previous=[path[min(t-1,len(path)-1)] for path in paths]
                self.assertFalse(previous[0]==p[1] and previous[1]==p[0])
    def test_fleet_input(self):
        with self.assertRaises(ValueError):plan_fleet([])
    def test_immutable_origin(self):
        for r in (staffing_model(EXAMPLE),discrete_shift(EXAMPLE,1),virtual_factory_route()):
            self.assertEqual(r['origin'],'SIMULATED')

class GodotProjectAssetsTests(unittest.TestCase):
    project=Path(__file__).resolve().parents[1]/'godot_factory'
    def test_required_sources_exist(self):
        for path in ['project.godot','scenes/Main.tscn','scripts/Main.gd','data/factory_profile.json','assets/asset_manifest.json']:
            self.assertTrue((self.project/path).is_file(),path)
    def test_all_stages_have_asset(self):
        d=json.loads((self.project/'data/factory_profile.json').read_text())
        for s in d['stages']:
            self.assertTrue((self.project/'assets'/'models'/(s['id']+'.glb')).exists())
    def test_glb_valid_signature(self):
        for p in (self.project/'assets'/'models').glob('*.glb'):
            data=p.read_bytes()
            self.assertEqual(data[:4],b'glTF')
            self.assertEqual(int.from_bytes(data[4:8],'little'),2)
            self.assertEqual(int.from_bytes(data[8:12],'little'),len(data))
    def test_manifest_hashes(self):
        import hashlib
        manifest=json.loads((self.project/'assets/asset_manifest.json').read_text())
        for entry in manifest['assets'].values():
            d=(self.project/entry['path']).read_bytes()
            self.assertEqual(hashlib.sha256(d).hexdigest(),entry['sha256'])
    def test_godot_only_demo_claims(self):
        src=(self.project/'scripts/Main.gd').read_text()
        self.assertIn('NO HARDWARE CONTROL',src)
        self.assertIn('RigidBody3D',src)
        self.assertIn('Camera3D',src)

if __name__=='__main__':unittest.main()
