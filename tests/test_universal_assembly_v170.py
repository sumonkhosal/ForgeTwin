from copy import deepcopy
import unittest,math
from test_universal_resources_v157 import fixture
from industrial_twin.universal_assembly import transform_point,joint_value
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_geometry import capture
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release


def links():
    a=dict(id='arm',asset='machine-a',parent='',type='box',origin=[0,1,0],offset=[.5,0,0],size=[1,.2,.2],joint='revolute',axis='y',limits=[-180,180],keys=[[0,0],[.5,90],[1,0]])
    b=dict(id='slide',asset='machine-a',parent='arm',type='custom_mesh',origin=[1,0,0],offset=[.2,0,0],size=[.4,.1,.1],joint='prismatic',axis='x',limits=[0,1],keys=[[0,0],[.5,.5],[1,0]],mesh={'vertices':[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],'triangles':[[0,1,2],[0,1,3],[0,2,3],[1,2,3]]})
    return [a,b]

class AssemblyTests(unittest.TestCase):
    def test_hierarchy_and_axes(self):
        rows=links(); self.assertEqual(transform_point(rows,'slide',[0,0,0],None),(1,1,0))
        for actual,expected in zip(transform_point(rows,'slide',[0,0,0],.5),(0,1,-1.5)):self.assertAlmostEqual(actual,expected)
        self.assertAlmostEqual(joint_value(rows[0],.25),45)
        self.assertEqual(transform_point(rows,'slide',[0,0,0],1),(1,1,0))
    def test_visual_only_simulation_and_revision(self):
        p=fixture(); before=simulate(p);p['assembly_links']={'hall':links()};validate(p);after=simulate(p)
        for k in ('summary','events','ledger','machine_slots'):self.assertEqual(before[k],after[k])
        q=deepcopy(p['assembly_links']['hall'][1]);q['id']='slide2';p['assembly_links']['hall'].append(q)
        self.assertEqual(len(pack(p)['meshes']),1);self.assertEqual(unpack(pack(p)),p);self.assertEqual(verify_release(unpack(pack(release(p,'assembly','')))),p)
    def test_reject_invalid(self):
        for change in [{'parent':'missing'},{'parent':'slide'},{'asset':'missing'},{'keys':[[0,0],[.5,999],[1,0]]},{'keys':[[0,0],[0,1],[1,0]]},{'joint':'fixed'},{'limits':[90,-90]}]:
            with self.subTest(change=change):
                p=fixture();r=links();r[0].update(change);p['assembly_links']={'hall':r}
                with self.assertRaises(ValueError):validate(p)
        p=fixture();r=links();r[1]['asset']='machine-b';p['assembly_links']={'hall':r}
        with self.assertRaisesRegex(ValueError,'another machine'):validate(p)
    def test_capture_keeps_links(self):
        p=fixture();p['assembly_links']={'hall':links()};g=p['geometry']['hall'];self.assertEqual(capture(p,'hall',g['assets'],g['bindings'])['assembly_links'],p['assembly_links'])
        with self.assertRaises(ValueError):capture(p,'hall',g['assets'][1:],{})

class RobotStudyImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from industrial_twin.robot_manufacturing_v032 import demo,study
        request=demo();cls.report={'schema_version':'forgetwin-cam-robot-study-evidence-v032','request':request,'result':study(request)}
    def test_actual_study_exact_samples_and_time(self):
        from industrial_twin.universal_assembly import import_joint_study
        report=self.report; r=import_joint_study(report,'demo.json',0,3,-1,5);points=report['result']['placements'][0]['trajectory'];dur=points[-1]['time_s'];self.assertEqual(r['source']['samples'],len(points));self.assertEqual(r['source']['duration_s'],dur);self.assertEqual(r['keys'][0][0],0);self.assertEqual(r['keys'][-1][0],1)
        for q in points:
            self.assertTrue(any(abs(k[0]-q['time_s']/dur)<1e-10 and abs(k[1]-(5-math.degrees(q['joint_rad'][2])))<.001 for k in r['keys']))
        p=fixture();a=links()[0];a.update(keys=r['keys'],limits=r['limits'],source=r['source']);p['assembly_links']={'hall':[a]};validate(p);self.assertEqual(verify_release(release(p,'source','')),p)
    def test_source_rejects_incomplete_and_bad_timing(self):
        from industrial_twin.universal_assembly import import_joint_study
        for field,value in [('status','CONTACT_PROXY'),('completed',False),('estimated_total_s',1)]:
            q=deepcopy(self.report);q['result']['placements'][0][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):import_joint_study(q,'demo.json',0,1)
        with self.assertRaises(ValueError):import_joint_study(self.report,'demo.json',0,7)
