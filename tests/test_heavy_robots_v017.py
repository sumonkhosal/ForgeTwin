"""High-payload robot catalog integration and safe metadata tests."""
import json,threading,tempfile,unittest
from pathlib import Path
from urllib.request import urlopen
from industrial_twin.heavy_robots_v017 import catalog,model
from industrial_twin.world3d import validate_asset,WorldWorkspace
from industrial_twin.easy_robot_v015 import CATALOG,plan_easy
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
ROOT=Path(__file__).resolve().parents[1]
class CatalogTests(unittest.TestCase):
 def test_ten(self):self.assertEqual(len(catalog()['models']),10)
 def test_real_model_facts(self):
  for m in catalog()['models']:
   self.assertGreaterEqual(m['payload_kg'],200);self.assertGreater(m['reach_m'],2.5)
   self.assertIn(m['axes'],(4,6));self.assertEqual(m['geometry_accuracy'],'SCHEMATIC_ONLY')
   self.assertTrue(m['source_url'].startswith('https://'))
 def test_cad_pairs(self):
  for m in catalog()['models']:
   glb=ROOT/'assets/cad/glb'/(m['id']+'.glb');step=ROOT/'assets/cad/step'/(m['id']+'.step')
   self.assertEqual(glb.read_bytes()[:4],b'glTF');self.assertGreater(step.stat().st_size,12000)
 def test_model_identity_and_spec_lock(self):
  for m in catalog()['models']:
   a={'id':'test','name':m['name'],'type':'robot_heavy','x':0,'z':0,'yaw':0,'params':{'robot_model_id':m['id'],'reach_m':m['reach_m'],'payload_kg':m['payload_kg'],'cage_size_m':m['suggested_cell_size_m'],'gate_state':0}}
   self.assertEqual(validate_asset(a)['type'],'robot_heavy')
   a['params']['payload_kg']+=10
   with self.assertRaises(ValueError):validate_asset(a)
 def test_unknown_id_rejected(self):
  with self.assertRaises(ValueError):model('bad')
 def test_save_and_reload(self):
  with tempfile.TemporaryDirectory() as tmp:
   w=WorldWorkspace(str(Path(tmp)/'factory.db'));s=w.scene();m=model('kuka_kr500');a={'id':'new-robot','name':m['name'],'type':'robot_heavy','x':0,'z':0,'yaw':0,'params':{'robot_model_id':m['id'],'reach_m':m['reach_m'],'payload_kg':m['payload_kg'],'cage_size_m':m['suggested_cell_size_m'],'gate_state':0}}
   w.save(s['assets']+[a],s['revision']);self.assertEqual(WorldWorkspace(str(Path(tmp)/'factory.db')).scene()['assets'][-1]['params']['robot_model_id'],m['id'])
 def test_planner_simulation_only(self):
  self.assertEqual(len(CATALOG),15)
  p=plan_easy({'model':'kuka_kr500','target_m':[1.1,0,1.4],'load_kg':80})
  self.assertFalse(p['control_output_enabled']);self.assertFalse(p['validated_for_hardware'])
 def test_virtual_gate(self):self.assertEqual(plan_easy({'model':'kuka_kr500','gate_closed':False})['status'],'INTERLOCKED')
 def test_godot_models_exist(self):
  m=json.loads((ROOT/'godot_factory/data/heavy_robots_v017.json').read_text())['assets'];self.assertEqual(len(m),10)
  for r in m:self.assertTrue((ROOT/'godot_factory'/r['model_path'].replace('res://','')).exists())
class HTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite3'),auto_start=False);cls.s=TwinHTTPServer(('127.0.0.1',0),cls.rt,None);cls.th=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.th.start();cls.url='http://127.0.0.1:'+str(cls.s.server_port)
 @classmethod
 def tearDownClass(cls):cls.s.shutdown();cls.s.server_close();cls.th.join(3);cls.rt.close();cls.tmp.cleanup()
 def test_pages_and_api(self):
  for u in ['/heavy-robots','/heavy_robots.js','/heavy_robots.css','/world3d','/workbench','/analytics-studio','/motion-studio','/api/v1/heavy-robots']:
   with urlopen(self.url+u,timeout=10) as r:self.assertEqual(r.status,200)
 def test_glbs_online(self):
  for m in catalog()['models']:
   with urlopen(self.url+'/cad_models/'+m['id']+'.glb',timeout=10) as r:self.assertEqual(r.read(4),b'glTF')
 def test_old_dashboard(self):
  with urlopen(self.url+'/',timeout=10) as r:self.assertIn(b'Production Overview',r.read())
if __name__=='__main__':unittest.main()
