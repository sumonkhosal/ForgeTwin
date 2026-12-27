import json,math,threading,tempfile,unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import cadquery as cq
import trimesh
from industrial_twin.cobot_paths import plan,frames,inverse_position,DEFAULT_START,DEFAULT_FINISH,_interpolation_clear
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
R=Path(__file__).resolve().parents[1]

class RobotPathTests(unittest.TestCase):
 def test_ur10e_fk_matches_expected_zero_pose(self):
  f=frames([0.]*6)
  self.assertAlmostEqual(f['tcp_m'][0],-1.18425,places=4)
  self.assertEqual(len(f['link_points_m']),7)
 def test_default_path_works(self):
  p=plan({});self.assertEqual('PLANNED',p['status']);self.assertGreaterEqual(len(p['candidates']),2)
  self.assertIn('trajectory',next(x for x in p['candidates'] if x['feasible']))
 def test_three_robots_supported(self):
  for model in ('ur5e','ur10e','ur16e'):
   with self.subTest(model=model):
    p=plan({'model':model});self.assertEqual(p['status'],'PLANNED')
    self.assertTrue(any(x.get('feasible') for x in p['candidates']))
 def test_invalid_robot_fails(self):
  with self.assertRaises(ValueError):plan({'model':'nonexistent-physical-device'})
 def test_link_points_in_path(self):
  c=next(x for x in plan({})['candidates'] if x.get('feasible'))
  self.assertEqual(len(c['trajectory'][0]['link_points_m']),7)
 def test_repeatability(self):
  self.assertEqual(plan({}),plan({}))
 def test_end_positions(self):
  p=plan({});a=next(c for c in p['candidates'] if c.get('feasible') and c['strategy']==p['recommended_strategy'])
  self.assertLess(math.dist(a['trajectory'][-1]['tcp_m'],frames(DEFAULT_FINISH)['tcp_m']),.004)
 def test_kinematics_inversion(self):
  res=inverse_position(frames(DEFAULT_FINISH)['tcp_m'],DEFAULT_START)
  self.assertTrue(res['reachable']);self.assertLess(res['residual_m'],.003)
 def test_sampled_clearance_valid(self):
  p=plan({});a=next(c for c in p['candidates'] if c.get('feasible'))
  q=a['trajectory']
  for i in range(1,len(q)):self.assertTrue(_interpolation_clear(q[i-1]['joints_rad'],q[i]['joints_rad'],[]))
 def test_speed_changes_time(self):
  slow=plan({'max_velocity_rad_s':.25})
  fast=plan({'max_velocity_rad_s':1.4})
  a=next(x for x in slow['candidates'] if x['strategy']=='direct')
  b=next(x for x in fast['candidates'] if x['strategy']=='direct')
  self.assertGreater(a['duration_s'],b['duration_s'])
 def test_real_obstacle_can_make_start_invalid(self):
  p=plan({'obstacles':[{'min_m':[-.75,-.55,.35],'max_m':[-.5,-.32,.75]}]})
  self.assertEqual(p['status'],'NO_PATH')
 def test_bad_parameters_rejected(self):
  cases=[{'waypoints_m':[]}, {'waypoints_m':[[float('nan'),0,0]]}, {'waypoints_m':[[50,0,0]]},
    {'start_joints_rad':[999]*6},{'max_velocity_rad_s':0},{'max_acceleration_rad_s2':-4},
    {'obstacles':[{'min_m':[0,0,0],'max_m':[-1,1,1]}]},{'obstacles':[{'min_m':[0,0,0],'max_m':[0,0,0]}]},
    {'obstacles':[{'min_m':[0,0,0],'max_m':[.1,.1,100]}]}]
  for case in cases:
   with self.subTest(case=case):
    with self.assertRaises(ValueError):plan(case)
 def test_out_of_reach_fails_closed(self):
  self.assertEqual(plan({'waypoints_m':[[2.8,2.8,2.8]]})['status'],'NO_PATH')
 def test_multiple_waypoints(self):
  goal=frames(DEFAULT_FINISH)['tcp_m'];p=frames(DEFAULT_START)['tcp_m']
  mid=[(p[i]+goal[i])/2 for i in range(3)]
  self.assertEqual(plan({'waypoints_m':[mid,goal]})['status'],'PLANNED')
 def test_only_advisory_no_control(self):
  p=plan({});self.assertIn('OFFLINE RESEARCH',p['safety']);self.assertNotIn('controller_command',p)

class MachineCADTests(unittest.TestCase):
 def test_both_models_exist(self):
  for slug in ('press_brake_reference','column_drill_reference'):
   with self.subTest(slug=slug):
    step=R/'assets/cad/step'/f'{slug}.step';glb=R/'assets/cad/glb'/f'{slug}.glb';meta=R/'assets/meta'/f'{slug}.json'
    self.assertGreater(step.stat().st_size,100000)
    doc=cq.importers.importStep(str(step))
    self.assertGreater(len(doc.solids().vals()),50)
    self.assertGreater(len(trimesh.load(glb,force='scene').geometry),50)
    md=json.loads(meta.read_text());self.assertTrue(md['reference_urls']);self.assertIn('not OEM CAD',str(md.get('caveats')))
 def test_godot_transforms_y_up(self):
  for slug in ('press_brake_reference','column_drill_reference'):
   asset=R/'godot_factory/assets/models'/f'{slug}.glb'
   b=trimesh.load(asset,force='scene').bounds
   self.assertGreater(b[1][1],1.5);self.assertGreaterEqual(b[0][1],-.005)
 def test_old_catalog_unchanged_and_additions_in_new_file(self):
  original=json.loads((R/'godot_factory/data/modular_catalog.json').read_text())
  additional=json.loads((R/'godot_factory/data/machining_additions_v011.json').read_text())
  self.assertEqual(original['machine_count'],36)
  self.assertEqual(len(original['assets']),41)
  self.assertEqual({a['id'] for a in additional['assets']},{'press_brake_reference','column_drill_reference'})
 def test_reference_showroom_and_builder_have_new_assets(self):
  scene=(R/'godot_factory/scripts/ReferenceCell.gd').read_text()
  self.assertIn('press_brake_reference',scene)
  self.assertIn('column_drill_reference',scene)
  for script in ('Main.gd','BlockCatalog.gd'):
   self.assertIn('machining_additions_v011.json',(R/'godot_factory/scripts'/script).read_text())

class APIPathTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  cls.runtime=Runtime(str(Path(cls.tmp.name)/'paths.db'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
  cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=5)
  cls.runtime.close();cls.tmp.cleanup()
 def ask(self,path,body=None):
  data=json.dumps(body).encode() if body is not None else None
  req=Request(self.base+path,data=data,headers={'Content-Type':'application/json'} if data else {},method='POST' if data is not None else 'GET')
  with urlopen(req,timeout=12) as response:return response.status,response.read()
 def test_old_views_unchanged(self):
  for path,token in [('/',b'Production Overview'),('/world3d',b'glscene'),('/fries',b'fries'),('/engineering',b'engineering')]:
   code,body=self.ask(path);self.assertEqual(code,200);self.assertIn(token.lower(),body.lower())
 def test_new_lab_page_and_assets(self):
  for path,tok in [('/robotpaths',b'Robot Path Studio'),('/robotpaths.js',b'calculate'),('/robotpaths.css',b'.viz')]:
   code,body=self.ask(path);self.assertEqual(code,200);self.assertIn(tok,body)
 def test_path_api(self):
  _,b=self.ask('/api/v1/robotpaths/sample?model=ur5e');self.assertEqual(len(json.loads(b)['start_joints_rad']),6)
  _,b=self.ask('/api/v1/robotpaths/plan',{});self.assertEqual(json.loads(b)['status'],'PLANNED')
 def test_reject_invalid_synthetic_plan(self):
  with self.assertRaises(HTTPError) as e:self.ask('/api/v1/robotpaths/plan',{'waypoints_m':[[50,0,0]]})
  self.assertEqual(e.exception.code,400)
if __name__=='__main__':unittest.main()
