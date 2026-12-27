"""v0.28 robotics preview: FK/IK, 6D interpolation, program states and API contracts."""
import copy
import json
import math
import random
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.cobot_paths import frames
from industrial_twin.robot_studio_v028 import (
    IDENTITY,SCHEMA,StationLibrary,_interpolate_pose,_dh_jacobian,_quat,_rotation_quat,
    _matmul,_inv,demo,inverse_pose,matrix_pose,pose_matrix,preview,solve_target,validate_station,
)
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


class GeometryTests(unittest.TestCase):
    def test_identity_frames(self):
        self.assertEqual(pose_matrix(IDENTITY), [[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]])
    def test_pose_transform_roundtrip(self):
        p={'translation_m':[.1,-.2,.55], 'rpy_deg':[40.,-21.,85.]}
        x=pose_matrix(p)
        y=pose_matrix(matrix_pose(x))
        for i in range(4):
            for j in range(4):self.assertAlmostEqual(x[i][j],y[i][j],places=9)
    def test_inverse_rigid_transform(self):
        a=pose_matrix({'translation_m':[-.8,.35,.1],'rpy_deg':[10,40,-50]})
        self.assertLess(max(abs(v-float(i==j)) for i,row in enumerate(_matmul(a,_inv(a))) for j,v in enumerate(row)),1e-10)
    def test_quaternion_roundtrip(self):
        rng=random.Random(19)
        for _ in range(40):
            a=pose_matrix({'translation_m':[0,0,0],'rpy_deg':[rng.uniform(-180,180) for i in range(3)]})
            b=_rotation_quat(_quat(a))
            for i in range(3):
                for j in range(3):self.assertAlmostEqual(a[i][j],b[i][j],places=9)
    def test_orientation_slerp_endpoints(self):
        a=pose_matrix({'translation_m':[.1,0,0],'rpy_deg':[5,10,20]})
        b=pose_matrix({'translation_m':[.5,.2,.3],'rpy_deg':[100,-40,90]})
        for mat,t in ((a,0),(b,1)):
            x=_interpolate_pose(a,b,t)
            for i in range(4):
                for j in range(4):self.assertAlmostEqual(mat[i][j],x[i][j],places=9)
    def test_geometric_jacobian_finite_difference(self):
        from industrial_twin.robot_studio_v028 import _rotation_error
        q=[.5,-1.2,1.5,-.6,1.3,.4];j=_dh_jacobian(q,'ur10e')
        p=frames(q,'ur10e')['transform']
        h=1e-6
        for k in range(6):
            qp=q[:];qp[k]+=h
            pert=frames(qp,'ur10e')['transform']
            fd=[(pert[i][3]-p[i][3])/h for i in range(3)]+[v/h for v in _rotation_error(pert,p)]
            for i in range(6):self.assertAlmostEqual(fd[i],j[i][k],delta=2e-5)
    def test_ik_recovers_known_poses_three_models(self):
        for m in ('ur5e','ur10e','ur16e'):
            goal=[.42,-1.32,1.47,-.54,1.3,.19]
            seed=[v+.05 for v in goal]
            ans=inverse_pose(frames(goal,m)['transform'],seed,model=m)
            self.assertTrue(ans['reachable'],(m,ans))
            self.assertLess(ans['position_error_mm'],1.6)
            self.assertLess(ans['orientation_error_deg'],.61)
    def test_far_target_not_declared_reachable(self):
        target=pose_matrix({'translation_m':[3,3,3],'rpy_deg':[90,0,0]})
        self.assertFalse(inverse_pose(target,[.2,-1.3,1.4,-.4,1.,.2])['reachable'])
    def test_6d_target_world_frame(self):
        d=demo();a=d['instructions'][0]['target_joints_rad']
        pose=matrix_pose(frames(a,d['model'])['transform'])
        result=solve_target({'model':d['model'],'seed_joints_rad':a,'target_pose':pose})
        self.assertTrue(result['reachable'])
        self.assertLess(result['orientation_error_deg'],.01)
        self.assertFalse(result['hardware_output'])
    def test_6d_target_nontrivial_tool_work_frames(self):
        from industrial_twin.robot_studio_v028 import _fk_world
        q=[.4,-1.36,1.4,-.48,1.2,.15]
        base={'translation_m':[.3,-.45,.2],'rpy_deg':[0,0,35]}
        work={'translation_m':[.45,-.15,.33],'rpy_deg':[0,0,20]}
        tool={'translation_m':[0,0,.08],'rpy_deg':[0,0,15]}
        robot_tcp,_=_fk_world(q,'ur10e',pose_matrix(base),pose_matrix(tool))
        workpose=matrix_pose(_matmul(_inv(pose_matrix(work)),robot_tcp))
        res=solve_target({'model':'ur10e','seed_joints_rad':q,'base_frame':base,'work_frame':work,'tool_frame':tool,'target_pose':workpose})
        self.assertTrue(res['reachable'],res)
        self.assertLess(res['position_error_mm'],.1)
        self.assertLess(res['orientation_error_deg'],.1)


class ProgramTests(unittest.TestCase):
    def test_default_all_models(self):
        for m in ('ur5e','ur10e','ur16e'):
            r=preview(demo(m))
            self.assertEqual(r['status'],'PREVIEWED',r['errors'])
            self.assertEqual(len(r['operations']),4)
            self.assertGreater(r['samples'],7)
            self.assertFalse(r['hardware_output'])
    def test_time_non_decreasing(self):
        r=preview(demo());times=[p['t_s'] for p in r['trajectory']]
        self.assertEqual(times,sorted(times))
        self.assertAlmostEqual(times[-1],r['duration_s'],delta=2e-4)
    def test_retrace_joint_end(self):
        r=preview(demo())
        start=r['trajectory'][0]['joints_rad'];finish=r['trajectory'][-1]['joints_rad']
        self.assertEqual(start,finish)
    def test_linear_end_tcp_meets_goal(self):
        d=demo();r=preview(d)
        end=next(reversed([p for p in r['trajectory'] if p['instruction_index']==1]))
        q=end['joints_rad'];goal=d['instructions'][1]['target_pose']
        obtained=frames(q,'ur10e')['transform']
        target=pose_matrix(goal)
        self.assertLess(math.dist([obtained[i][3] for i in range(3)],target[0][:0]+[target[i][3] for i in range(3)]),.0016)
    def test_dwell_does_not_change_joints(self):
        r=preview(demo());v=[x for x in r['trajectory'] if x['instruction_index']==2][0]
        before=r['trajectory'][r['trajectory'].index(v)-1]
        self.assertEqual(v['joints_rad'],before['joints_rad'])
    def test_reject_unsupported_command(self):
        d=demo();d['instructions'][0]['type']='MoveC'
        with self.assertRaisesRegex(ValueError,'supported'):validate_station(d)
    def test_reject_out_of_range_speed(self):
        d=demo();d['instructions'][1]['speed_m_s']=-.1
        with self.assertRaises(ValueError):preview(d)
    def test_reject_nan_pose(self):
        d=demo();d['instructions'][1]['target_pose']['translation_m'][0]=float('nan')
        with self.assertRaises(ValueError):preview(d)
    def test_reject_too_many_commands(self):
        d=demo();d['instructions']*=5
        with self.assertRaises(ValueError):preview(d)
    def test_unreachable_returns_incomplete_not_fake_motion(self):
        d=demo();d['instructions'][1]['target_pose']={'translation_m':[4.3,4.0,4.0],'rpy_deg':[0,0,0]}
        r=preview(d)
        self.assertEqual(r['status'],'INCOMPLETE')
        self.assertEqual(len(r['operations']),1)
        self.assertEqual(r['errors'][0]['index'],1)
        self.assertTrue(all(p['instruction_index'] != 1 for p in r['trajectory']))
    def test_never_claims_collision_validated_or_controller(self):
        r=preview(demo());text=json.dumps(r)
        self.assertIn('No environment collision check',text)
        self.assertFalse(r['controller_validated'])
        self.assertFalse(r['hardware_output'])
        self.assertNotIn('gcode',r)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=str(Path(self.temp.name)/'robot.sqlite3');self.lib=StationLibrary(self.db)
    def tearDown(self):self.temp.cleanup()
    def test_save_reopen_revision(self):
        a=self.lib.save({'name':'Test cell','station':demo(),'expected_revision':0})
        b=StationLibrary(self.db).get(a['id'])
        self.assertEqual(a,b)
        a['station']['instructions'][0]['name']='Changed'
        rec=self.lib.save({'id':a['id'],'name':'Updated','station':a['station'],'expected_revision':a['revision']})
        self.assertEqual(rec['revision'],2)
        self.assertEqual(self.lib.list()['stations'][0]['name'],'Updated')
    def test_stale_revision_rejected(self):
        a=self.lib.save({'name':'Valid','station':demo()})
        with self.assertRaisesRegex(ValueError,'revision conflict'):
            self.lib.save({'id':a['id'],'name':'Bad','station':demo(),'expected_revision':0})
    def test_delete_requires_revision(self):
        a=self.lib.save({'name':'Valid','station':demo()})
        with self.assertRaises(ValueError):self.lib.delete({'id':a['id'],'expected_revision':99})
        self.assertTrue(self.lib.delete({'id':a['id'],'expected_revision':1})['deleted'])
        self.assertEqual(self.lib.list()['stations'],[])
    def test_bad_id_is_rejected(self):
        with self.assertRaises(ValueError):self.lib.get('../etc/passwd')
    def test_stored_input_detached(self):
        a=demo();self.lib.save({'name':'One','station':a});a['model']='invalid'
        self.assertEqual(self.lib.list()['stations'][0]['name'],'One')


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.runtime=Runtime(str(Path(cls.temp.name)/'pilot.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.runtime.close();cls.temp.cleanup()
    @classmethod
    def request(cls,path,body=None):
        data=None if body is None else json.dumps(body).encode()
        req=Request(cls.base+path,data=data,headers={'Content-Type':'application/json'} if body is not None else {})
        with urlopen(req,timeout=20) as res:return res.status,res.read(),res.headers
    def test_static_page_and_script(self):
        for p in ('/robot-studio','/robot_studio_v028.js','/robot_studio_v028.css'):
            status,b,_=self.request(p)
            self.assertEqual(status,200);self.assertGreater(len(b),3000)
    def test_get_demo(self):
        _,b,_=self.request('/api/v1/robot-studio/demo?model=ur16e')
        self.assertEqual(json.loads(b)['station']['model'],'ur16e')
    def test_post_preview(self):
        _,b,_=self.request('/api/v1/robot-studio/preview',demo())
        self.assertEqual(json.loads(b)['status'],'PREVIEWED')
    def test_post_ik(self):
        q=demo()['instructions'][0]['target_joints_rad']
        _,b,_=self.request('/api/v1/robot-studio/ik',{'target_pose':matrix_pose(frames(q)['transform']),'seed_joints_rad':q})
        self.assertTrue(json.loads(b)['reachable'])
    def test_post_library_roundtrip(self):
        _,body,_=self.request('/api/v1/robot-studio/library/save',{'name':'API v28','station':demo()})
        rec=json.loads(body)
        _,body,_=self.request('/api/v1/robot-studio/library/get?id='+rec['id'])
        self.assertEqual(json.loads(body)['station']['model'],'ur10e')
    def test_bad_command_returns_400(self):
        d=demo();d['instructions']=[{'type':'RobotWrite','name':'Danger'}]
        with self.assertRaises(HTTPError) as err:self.request('/api/v1/robot-studio/preview',d)
        self.assertEqual(err.exception.code,400)

if __name__ == '__main__':unittest.main()
