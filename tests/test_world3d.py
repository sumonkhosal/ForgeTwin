"""Engineering tests for the standalone synthetic 3D world and illustrative IK."""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from industrial_twin.world3d import (DEFAULT_ASSETS, WorldWorkspace, astar_route,
                                     solve_arm, fk_arm, validate_asset, WIDTH, DEPTH)

class World3DUnitTests(unittest.TestCase):
    def test_default_catalog_valid(self):
        for item in DEFAULT_ASSETS:
            self.assertEqual(validate_asset(item)['id'], item['id'])
        self.assertEqual(len(set(a['id'] for a in DEFAULT_ASSETS)),len(DEFAULT_ASSETS))

    def test_workspace_initial_state(self):
        w=WorldWorkspace(':memory:');d=w.scene()
        self.assertEqual(d['data_origin'],'SIMULATED')
        self.assertEqual(d['revision'],1)
        self.assertFalse(d['capabilities']['facial_recognition'])
        self.assertFalse(d['capabilities']['plc_outputs'])

    def test_persistence_revision_and_reload(self):
        with tempfile.TemporaryDirectory() as t:
            path=str(Path(t)/'factory.db')
            w=WorldWorkspace(path)
            assets=w.scene()['assets']
            assets[0]['x']=3.35
            self.assertEqual(w.save(assets,1)['revision'],2)
            self.assertAlmostEqual(WorldWorkspace(path).scene()['assets'][0]['x'],3.35)

    def test_conflict_keeps_original_state(self):
        w=WorldWorkspace(':memory:')
        assets=w.scene()['assets'];assets[0]['x']=4
        with self.assertRaisesRegex(ValueError,'revision conflict'):w.save(assets,0)
        self.assertNotEqual(w.scene()['assets'][0]['x'],4)

    def test_deep_copy_prevents_mutation(self):
        w=WorldWorkspace(':memory:')
        copy1=w.scene();copy1['assets'][0]['x']=-9
        self.assertNotEqual(w.scene()['assets'][0]['x'],-9)

    def test_reset(self):
        w=WorldWorkspace(':memory:')
        assets=w.scene()['assets'];assets[0]['x']=4
        w.save(assets,1)
        w.reset(2)
        self.assertEqual(w.scene()['assets'],DEFAULT_ASSETS)
        self.assertEqual(w.scene()['revision'],3)

    def test_duplicate_id_rejected(self):
        a=copy.deepcopy(DEFAULT_ASSETS);a[1]['id']=a[0]['id']
        with self.assertRaisesRegex(ValueError,'Duplicate'):WorldWorkspace._validated_assets(a)

    def test_too_many_assets(self):
        with self.assertRaises(ValueError):WorldWorkspace._validated_assets(DEFAULT_ASSETS*8)

    def test_invalid_numeric(self):
        for v in [float('nan'),float('inf'),True,'4.1']:
            a=copy.deepcopy(DEFAULT_ASSETS[0]);a['x']=v
            with self.assertRaises(ValueError):validate_asset(a)

    def test_camera_privacy_cannot_be_disabled(self):
        a=next(copy.deepcopy(x) for x in DEFAULT_ASSETS if x['type']=='camera')
        a['params']['privacy_mode']=False
        with self.assertRaisesRegex(ValueError,'Privacy'):validate_asset(a)

    def test_conveyor_parameter_bounds(self):
        a=next(copy.deepcopy(x) for x in DEFAULT_ASSETS if x['type']=='conveyor')
        a['params']['speed_mps']=8
        with self.assertRaisesRegex(ValueError,'speed_mps'):validate_asset(a)
        a['params']['speed_mps']=.8;a['params']['direction']=0
        with self.assertRaises(ValueError):validate_asset(a)

    def test_asset_exceeds_boundary(self):
        a=copy.deepcopy(DEFAULT_ASSETS[0]);a['x']=11
        with self.assertRaisesRegex(ValueError,'hall boundary'):validate_asset(a)

    def test_route_open_aisle(self):
        r=astar_route(DEFAULT_ASSETS,'dock','packout')
        self.assertGreater(r['distance_m'],17)
        self.assertEqual(r['waypoints'][0],[-9.5,5.5])
        self.assertFalse(r['validated_for_real_vehicle'])

    def test_route_determinism(self):
        a=astar_route(DEFAULT_ASSETS,'dock','packout')
        b=astar_route(DEFAULT_ASSETS,'dock','packout')
        self.assertEqual(a,b)

    def test_route_same_start_end(self):
        self.assertEqual(astar_route(DEFAULT_ASSETS,'dock','dock')['distance_m'],0)

    def test_route_other_nodes(self):
        for dst in ('service','storage','charging','infeed'):
            r=astar_route(DEFAULT_ASSETS,'dock',dst)
            self.assertGreaterEqual(len(r['waypoints']),2)

    def test_route_invalid_node(self):
        with self.assertRaises(ValueError):astar_route(DEFAULT_ASSETS,'dock','control_physical_plc')

    def test_ik_reachable_with_small_residual(self):
        r=solve_arm([1.25,.95,-.25])
        self.assertTrue(r['reachable'])
        self.assertLess(r['selected']['position_error_m'],1e-4)
        self.assertGreaterEqual(len(r['candidates']),1)

    def test_ik_candidates_sorted_by_motion(self):
        r=solve_arm([1.1,.8,0])
        vals=[c['travel_score'] for c in r['candidates']]
        self.assertEqual(vals,sorted(vals))

    def test_ik_forward_and_inverse_agree(self):
        for target in ([1.1,.75,0],[1.3,.85,-.1],[.82,.75,.35]):
            r=solve_arm(target)
            self.assertTrue(r['reachable'])
            self.assertLess(math.dist(fk_arm(r['selected']['joints_deg']),target),.0001)

    def test_ik_out_of_workspace(self):
        self.assertFalse(solve_arm([2.8,2.8,2.8])['reachable'])

    def test_ik_current_angles_validated(self):
        with self.assertRaises(ValueError):solve_arm([1.2,.9,0],[999,0,0,0,0,0])

    def test_ik_rejects_nonfinite_target(self):
        with self.assertRaises(ValueError):solve_arm([1,float('nan'),0])

    def test_ik_is_position_only(self):
        r=solve_arm([1.25,.95,0])
        self.assertIn('position-only',r['method'])
        self.assertIn('collision',r['limitations'])

if __name__=='__main__':unittest.main()
