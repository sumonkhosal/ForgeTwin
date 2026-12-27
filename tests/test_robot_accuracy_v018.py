"""New source-backed robot profiles, FK, validation and API regression checks."""
import json, math, tempfile, threading, unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from industrial_twin.robot_accuracy_v018 import PROFILES,sources,pose,compute,inspect_urdf,estimate_joint_lower_bound
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class Sources(unittest.TestCase):
 def test_all_10_catalogued_and_labeled(self):
  a=sources()['models'];self.assertEqual(len(a),10)
  self.assertEqual(sum(x['profile_ready'] for x in a),2)
  self.assertTrue(all(not x['oem_cad_bundled'] for x in a))
 def test_exact_profiles(self):
  self.assertEqual(len(PROFILES['abb_irb6700']['joints']),6)
  self.assertEqual(len(PROFILES['yaskawa_gp225']['joints']),6)
  self.assertAlmostEqual(PROFILES['abb_irb6700']['joints'][0]['origin_m'][2],.78)
  self.assertAlmostEqual(PROFILES['yaskawa_gp225']['joints'][0]['origin_m'][2],.65)
  self.assertEqual(PROFILES['yaskawa_gp225']['joints'][3]['axis'],[-1,0,0])
 def test_zero_pose_finite(self):
  for m in PROFILES:
   with self.subTest(m=m):
    r=compute({'model_id':m,'joint_angles_deg':[0]*6})
    self.assertEqual(len(r['points_m']),8);self.assertEqual(len(r['tcp_m']),3)
    self.assertTrue(all(math.isfinite(n) for p in r['points_m'] for n in p))
    self.assertTrue(r['no_hardware_use'])
 def test_known_zero_poses(self):
  a=compute({'model_id':'abb_irb6700','joint_angles_deg':[0]*6})
  self.assertAlmostEqual(a['tcp_m'][0],1.7025,places=5)
  self.assertAlmostEqual(a['tcp_m'][2],2.115,places=5)
  g=compute({'model_id':'yaskawa_gp225','joint_angles_deg':[0]*6})
  self.assertAlmostEqual(g['tcp_m'][0],1.8,places=5)
  self.assertAlmostEqual(g['tcp_m'][2],2.1,places=5)
 def test_base_changes_pose(self):
  a=compute({'model_id':'abb_irb6700','joint_angles_deg':[0]*6})
  b=compute({'model_id':'abb_irb6700','joint_angles_deg':[0]*6,'base_m':[2,3,4]})
  for i in range(3):self.assertAlmostEqual(b['tcp_m'][i]-a['tcp_m'][i],[2,3,4][i])
 def test_joint_1_changes_side(self):
  q=[0]*6;a=compute({'model_id':'abb_irb6700','joint_angles_deg':q})
  q[0]=90;b=compute({'model_id':'abb_irb6700','joint_angles_deg':q})
  self.assertAlmostEqual(b['tcp_m'][0],0,places=5)
  self.assertAlmostEqual(b['tcp_m'][1],a['tcp_m'][0],places=5)
 def test_joint_limits_and_unknown_model(self):
  for id in PROFILES:
   p=PROFILES[id];bad=[0]*len(p['joints']);bad[0]=p['joints'][0]['max_deg']+1
   with self.assertRaises(ValueError):compute({'model_id':id,'joint_angles_deg':bad})
  with self.assertRaises(ValueError):compute({'model_id':'fanuc_m410','joint_angles_deg':[0]*4})
 def test_nonfinite_and_malformed(self):
  for k,v in [('joint_angles_deg',[float('nan')]*6),('joint_angles_deg',[0]*5),('base_m',[0,0,float('inf')])]:
   inp={'model_id':'abb_irb6700','joint_angles_deg':[0]*6};inp[k]=v
   with self.assertRaises(ValueError):compute(inp)
 def test_segment_vs_box(self):
  mid=compute({'model_id':'yaskawa_gp225','joint_angles_deg':[0]*6,'obstacles':[{'center_m':[.15,0,.65],'size_m':[.4,.4,.4]}]})
  self.assertTrue(mid['collision_proxy']['detected'])
  far=compute({'model_id':'yaskawa_gp225','joint_angles_deg':[0]*6,'obstacles':[{'center_m':[4,4,4],'size_m':[.4,.4,.4]}]})
  self.assertFalse(far['collision_proxy']['detected'])
 def test_time_lower_bound(self):
  r=estimate_joint_lower_bound(PROFILES['abb_irb6700'],[0]*6,[100,0,0,0,0,0])
  self.assertEqual(r['parallel_axis_min_time_s'],1)
 def test_urdf_inspect(self):
  xml='''<robot name="tiny"><link name="base"/><link name="arm"><visual><geometry><mesh filename="package://a/a.stl"/></geometry></visual></link><joint name="j1" type="revolute"><parent link="base"/><child link="arm"/><origin xyz="1 2 3"/><axis xyz="0 0 1"/><limit lower="-1" upper="1" velocity="2"/></joint></robot>'''
  r=inspect_urdf(xml);self.assertEqual(len(r['movable_joints']),1)
  self.assertEqual(r['visual_mesh_references'],1)
  for s in ('<!DOCTYPE something>','<xacro:foo />','x' * 250001):
   with self.assertRaises(ValueError):inspect_urdf(s)
class Server(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.tmp.name)/'db.sqlite'),auto_start=False);cls.s=TwinHTTPServer(('127.0.0.1',0),cls.rt,None);cls.thread=threading.Thread(target=cls.s.serve_forever,daemon=True);cls.thread.start();cls.base=f'http://127.0.0.1:{cls.s.server_port}'
 @classmethod
 def tearDownClass(cls):cls.s.shutdown();cls.s.server_close();cls.thread.join(2);cls.rt.close();cls.tmp.cleanup()
 def fetch(self,path,payload=None):
  raw=json.dumps(payload).encode() if payload is not None else None
  with urlopen(Request(self.base+path,data=raw,headers={'Content-Type':'application/json'} if raw else {}),timeout=12) as r:return r.read()
 def test_page_and_resources(self):
  for path in ['/robot-accuracy','/robot_accuracy.css','/robot_accuracy.js','/workbench','/heavy-robots']:
   self.assertGreater(len(self.fetch(path)),100)
 def test_source_api(self):
  self.assertEqual(len(json.loads(self.fetch('/api/v1/robot-accuracy/sources'))['models']),10)
 def test_profile_api(self):
  self.assertEqual(len(json.loads(self.fetch('/api/v1/robot-accuracy/profile?model_id=abb_irb6700'))['joints']),6)
 def test_pose_api(self):
  r=json.loads(self.fetch('/api/v1/robot-accuracy/pose',{'model_id':'yaskawa_gp225','joint_angles_deg':[0]*6}))
  self.assertAlmostEqual(r['tcp_m'][0],1.8)
 def test_import_api(self):
  xml='<robot name="t"><link name="x"/></robot>'
  r=json.loads(self.fetch('/api/v1/robot-accuracy/urdf-inspect',{'urdf_text':xml}))
  self.assertEqual(r['robot_name'],'t')
 def test_bad_model_400(self):
  with self.assertRaises(HTTPError) as e:self.fetch('/api/v1/robot-accuracy/profile?model_id=kuka_kr210')
  self.assertEqual(e.exception.code,400)
if __name__=='__main__':unittest.main()
