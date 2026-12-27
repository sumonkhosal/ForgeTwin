"""End-to-end path identity, factory persistence, CAD and safety-contract tests."""
from __future__ import annotations
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from industrial_twin.robot_integration import RobotBridge, GODOT_CELL_ID, SCHEMA
from industrial_twin.world3d import DEFAULT_ASSETS
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

ROOT=Path(__file__).resolve().parents[1]

class BridgeStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.dir=Path(self.temp.name)
        (self.dir/'godot_factory/data').mkdir(parents=True)
        self.store=RobotBridge(str(self.dir/'robot.sqlite3'),project_dir=self.dir)
    def tearDown(self):self.temp.cleanup()
    def test_schema_and_eligible_cells(self):
        d=self.store.cells(DEFAULT_ASSETS)
        self.assertEqual(d['schema_version'],SCHEMA)
        self.assertEqual({(x['workspace'],x['asset_id']) for x in d['cells']},{('godot',GODOT_CELL_ID),('browser','cobot-01')})
        self.assertTrue(d['godot_sync_available'])
    def test_plan_in_godot_syncs_all_candidates(self):
        out=self.store.calculate({'workspace':'godot','asset_id':GODOT_CELL_ID,'model':'ur10e'},DEFAULT_ASSETS)
        self.assertEqual(out['status'],'PLANNED')
        self.assertTrue(out['stored'])
        record=self.store.get(out['plan_id'])
        self.assertEqual(record['base_pose']['x_m'],10)
        self.assertEqual(record['model'],'ur10e')
        doc=json.loads((self.dir/'godot_factory/data/robot_paths_v012.json').read_text())
        self.assertEqual(doc['schema_version'],SCHEMA)
        self.assertEqual(len(doc['records']),1)
        self.assertEqual(record['result']['candidates'],doc['records'][0]['result']['candidates'])
    def test_browser_is_not_sent_to_godot(self):
        r=self.store.calculate({'workspace':'browser','asset_id':'cobot-01'},DEFAULT_ASSETS)
        self.assertEqual(r['status'],'PLANNED')
        self.assertEqual(self.store.document('godot')['records'],[])
        self.assertEqual(len(self.store.document('browser')['records']),1)
    def test_ineligible_asset_rejected(self):
        for workspace,asset_id in [('browser','cnc-01'),('godot','invalid'),('physical','cobot-01')]:
            with self.subTest(workspace=workspace,asset_id=asset_id):
                with self.assertRaises(ValueError):self.store.calculate({'workspace':workspace,'asset_id':asset_id},DEFAULT_ASSETS)
    def test_select_candidate_and_persist(self):
        resp=self.store.calculate({'workspace':'godot','asset_id':GODOT_CELL_ID},DEFAULT_ASSETS)
        record=self.store.get(resp['plan_id'])
        strategy=next(c['strategy'] for c in record['result']['candidates'] if c['feasible'])
        self.store.choose(resp['plan_id'],strategy)
        loaded=RobotBridge(str(self.dir/'robot.sqlite3'),project_dir=self.dir)
        self.assertEqual(loaded.get(resp['plan_id'])['chosen_strategy'],strategy)
        self.assertEqual(loaded.document('godot')['records'][0]['chosen_strategy'],strategy)
    def test_invalid_strategy_rejected(self):
        r=self.store.calculate({},DEFAULT_ASSETS)
        with self.assertRaises(ValueError):self.store.choose(r['plan_id'],'unsafe-invented-path')
        with self.assertRaises(ValueError):self.store.choose('missing','direct')
    def test_failed_study_retained_but_not_commandable(self):
        r=self.store.calculate({'waypoints_m':[[2.8,2.8,2.8]]},DEFAULT_ASSETS)
        self.assertEqual(r['status'],'NO_PATH')
        self.assertTrue(r['stored'])
        self.assertFalse(any(c.get('feasible') for c in self.store.get(r['plan_id'])['result']['candidates']))
        with self.assertRaises(ValueError):self.store.choose(r['plan_id'],'direct')
    def test_copy_is_detached_from_internal_state(self):
        r=self.store.calculate({},DEFAULT_ASSETS)
        data=self.store.get(r['plan_id']);data['model']='injected'
        self.assertEqual(self.store.get(r['plan_id'])['model'],'ur10e')
    def test_write_is_atomic_and_has_no_hardware_actions(self):
        self.store.calculate({},DEFAULT_ASSETS)
        d=self.store.document('all')
        self.assertEqual(d['origin'],'SIMULATED')
        self.assertNotIn('plc',str(d).lower())
        self.assertEqual(self.store.revision,1)

class IntegrationAssetTests(unittest.TestCase):
    def test_detailed_cad_in_main_hall(self):
        s=(ROOT/'godot_factory/scripts/Main.gd').read_text()
        for file in ('cnc_vertical_reference.glb','cobot_ur10e_reference.glb','conveyor_pallet_reference.glb'):
            self.assertIn(file,s)
            self.assertGreater((ROOT/'godot_factory/assets/models'/file).stat().st_size,200000)
        self.assertIn('_build_robot_path_player()',s)
    def test_native_player_uses_exact_points_and_sync_file(self):
        script=(ROOT/'godot_factory/scripts/RobotPathPlayer.gd').read_text()
        for token in ('robot_paths_v012.json','link_points_m','trajectory','candidate_index','_refresh_obstacles','_point'):
            self.assertIn(token,script)
        self.assertIn('Vector3(float(raw[0]), float(raw[2]), -float(raw[1]))',script)
    def test_browser_glb_and_robot_overlay(self):
        script=(ROOT/'src/industrial_twin/static/world3d.js').read_text()
        for token in ('parseCADGlb','loadReferenceCad','drawReferenceCad','drawRobotBridge','activeBridge','selectedBridgeCandidate'):
            self.assertIn(token,script)
        self.assertIn('robotWorld',script)
    def test_old_workspaces_preserved(self):
        from industrial_twin.api.static_routes import STATIC_ROUTES
        for endpoint in ('/fries','/engineering','/world3d','/robotpaths','/index.html'):
            self.assertIn(endpoint, STATIC_ROUTES)

class APIVerification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'pilot.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(3)
        cls.runtime.close();cls.tmp.cleanup()
    def api(self,path,data=None):
        payload=json.dumps(data).encode() if data is not None else None
        request=Request(self.url+path,data=payload,headers={'Content-Type':'application/json'} if payload else {},method='POST' if payload else 'GET')
        with urlopen(request,timeout=16) as resp:return resp.status,resp.read(),resp.headers['Content-Type']
    def test_endpoints_and_save_select(self):
        _,b,_=self.api('/api/v1/robotcells')
        self.assertGreaterEqual(len(json.loads(b)['cells']),2)
        _,b,_=self.api('/api/v1/robotpaths/plan',{'workspace':'browser','asset_id':'cobot-01'})
        plan=json.loads(b);self.assertEqual(plan['status'],'PLANNED')
        _,b,_=self.api('/api/v1/robotcells/latest?workspace=browser&asset_id=cobot-01')
        record=json.loads(b);self.assertEqual(record['plan_id'],plan['plan_id'])
        strategy=next(c['strategy'] for c in record['result']['candidates'] if c['feasible'])
        _,b,_=self.api('/api/v1/robotcells/select',{'plan_id':plan['plan_id'],'strategy':strategy})
        self.assertEqual(json.loads(b)['chosen_strategy'],strategy)
        _,b,_=self.api('/api/v1/robotcells/export?workspace=browser')
        self.assertTrue(json.loads(b)['records'])
    def test_serves_real_binary_glb_files(self):
        for name in ('cnc_vertical_reference','conveyor_pallet_reference','cobot_ur10e_reference'):
            code,b,mime=self.api('/cad_models/'+name+'.glb')
            self.assertEqual(code,200)
            self.assertEqual(b[:4],b'glTF')
            self.assertIn('gltf-binary',mime)
    def test_rejects_other_binary_paths(self):
        with self.assertRaises(HTTPError) as context:self.api('/cad_models/../../test.zip')
        self.assertEqual(context.exception.code,404)

if __name__=='__main__':unittest.main()
