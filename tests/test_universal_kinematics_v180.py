from copy import deepcopy
import math, unittest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_kinematics import import_urdf,solve_waypoints,interference
from industrial_twin.universal_assembly import transform_point,joint_value
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release

URDF='''<robot name="two_axis_test">
<link name="base"><visual><origin xyz="0 0 .1"/><geometry><box size=".4 .4 .2"/></geometry></visual></link>
<link name="arm"><visual><origin xyz=".5 0 0"/><geometry><box size="1 .1 .1"/></geometry></visual></link>
<link name="slide"><visual><origin xyz=".1 0 0"/><geometry><box size=".2 .1 .1"/></geometry></visual></link>
<joint name="yaw" type="revolute"><parent link="base"/><child link="arm"/><origin xyz="0 0 1"/><axis xyz="0 0 2"/><limit lower="-3.141592653589793" upper="3.141592653589793" effort="10" velocity="1"/></joint>
<joint name="extension" type="prismatic"><parent link="arm"/><child link="slide"/><origin xyz="1 0 0"/><axis xyz="1 0 0"/><limit lower="0" upper="1" effort="10" velocity="1"/></joint></robot>'''

def imported_fixture():
    p=fixture();r=import_urdf(URDF,'machine-a');p['assembly_links']={'hall':r['rows']};return p,r

class KinematicsTests(unittest.TestCase):
    def test_import_frame_and_world_axes(self):
        p,r=imported_fixture();validate(p);self.assertEqual(len(r['rows']),6);self.assertEqual(r['mapping'][2]['id'],'urdf-3');rows=r['rows'];q=transform_point(rows,'urdf-3',[0,0,0],0,{'urdf-2':90,'urdf-3':.5});self.assertLess(math.dist(q,[0,1,-1.5]),1e-10)
        self.assertEqual(unpack(pack(p)),p);self.assertEqual(verify_release(unpack(pack(release(p,'R1','URDF')))),p)
        # Fixed RPY ordering: Rx first, then Ry, then Rz. Independent expected vector.
        row=next(r for r in rows if r['id']=='urdf-2');row.update(frame_rpy=[90,0,90],axis_vector=[0,1,0]);q=transform_point(rows,'urdf-2',[0,1,0],0);self.assertLess(math.dist(q,[0,2,0]),1e-10)
    def test_obj_offset_and_scale(self):
        x='<robot name="mesh"><link name="base"><visual><geometry><mesh filename="package://robot/part.obj" scale="2 1 1"/></geometry></visual></link></robot>'
        text='v 1 0 0\nv 2 0 0\nv 1 1 0\nv 1 0 1\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n';r=import_urdf(x,'machine-a',{'part.obj':text},False)['rows'][1];self.assertEqual(r['offset'],[3,.5,.5]);self.assertEqual(r['size'],[2,1,1]);self.assertEqual(r['mesh']['vertices'][1],[1,0,0]);self.assertEqual(r['type'],'custom_mesh')
        with self.assertRaisesRegex(ValueError,'Explicitly upload'):import_urdf(x,'machine-a')
    def test_import_rejects_invalid(self):
        for x in ('<!DOCTYPE x [<!ENTITY a "bad">]>'+URDF,URDF.replace('type="revolute"','type="floating"'),URDF.replace('<axis xyz="0 0 2"/>','<axis xyz="0 0 0"/>'),URDF.replace('name="slide"','name="arm"'),URDF.replace('child link="slide"','child link="base"'),URDF.replace('upper="1"','upper="NaN"'),URDF.replace('<axis xyz="0 0 2"/>','<mimic joint="extension"/>')):
            with self.subTest(x=x[:35]),self.assertRaises(ValueError):import_urdf(x,'machine-a')
    def test_waypoints_and_infeasible(self):
        p,_=imported_fixture();before=deepcopy(p);r=solve_waypoints(p,'hall','machine-a','urdf-3',[0,0,0],[[0,1,-1.5],[1.3,1,0]],.005);self.assertTrue(r['converged'],r);self.assertEqual(p,before);p['assembly_links']['hall']=r['rows'];validate(p)
        for t,target in [(.5,[0,1,-1.5]),(1,[1.3,1,0])]:self.assertLess(math.dist(transform_point(r['rows'],'urdf-3',[0,0,0],t),target),.005)
        r=solve_waypoints(p,'hall','machine-a','urdf-3',[0,0,0],[[15,1,-15]],.005);self.assertFalse(r['converged']);self.assertIsNone(r['rows'])
    def test_sampled_motion_proxy(self):
        p,_=imported_fixture();r=solve_waypoints(p,'hall','machine-a','urdf-3',[0,0,0],[[0,1,-1.5]],.005);p['assembly_links']['hall']=r['rows'];a=p['geometry']['hall']['assets'][1];a.update(x=-5,z=-1.5);a['params'].update(width=.4,depth=.4,height=2);c=interference(p,'hall','machine-a',41);self.assertGreater(c['pair_checks'],0);self.assertTrue(any(x['kind']=='static_obstacle' and x['second']==a['id'] for x in c['findings']),c)
        a.update(x=5,z=0);c=interference(p,'hall','machine-a',41);self.assertFalse(any(x['kind']=='static_obstacle' for x in c['findings']),c)
    def test_phase_and_visual_only(self):
        p,r=imported_fixture();p['assembly_links']['hall'][1]['visible_phase']=[.2,.8];q=simulate(p);old=deepcopy(p);del old['assembly_links'];v=simulate(old);self.assertEqual(q['summary'],v['summary']);self.assertEqual(q['events'],v['events']);self.assertEqual(q['ledger'],v['ledger']);
        for change in [{'frame_rpy':[0,0,400]},{'axis_vector':[0,0,2]},{'visible_phase':[.8,.2]},{'frame_only':'yes'}]:
            z=deepcopy(p);z['assembly_links']['hall'][1].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):validate(z)

class ProductCatalogTests(unittest.TestCase):
    def test_catalog_geometry_and_reconstruction(self):
        import json,hashlib
        from pathlib import Path
        from collections import Counter
        static=Path(__file__).resolve().parents[1]/'src/industrial_twin/static';catalog=json.loads((static/'universal_product_catalog_v180.json').read_text());self.assertEqual(len(catalog),18)
        for name,m in catalog.items():
            raw=(static/m['source']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),m['source_sha256']);a=json.loads(raw)['assets'][name];orig=Counter(tuple(round(x,5) for x in raw['triangles'][i:i+3]) for raw in a['parts'] for i in range(0,len(raw['triangles']),6));rebuilt=Counter(tuple(round((v-.5)*d+c,5) for v,d,c in zip(part['mesh']['vertices'][index],part['size'],part['offset'])) for part in m['parts'] for tri in part['mesh']['triangles'] for index in tri);self.assertEqual(orig,rebuilt,name);self.assertEqual(m['source_triangles'],m['retained_triangles']);p=fixture();rows=[dict(id='root',asset='machine-a',parent='',type='box',joint='fixed',axis='x',origin=[0,1,0],offset=[0,0,0],size=[.01]*3,limits=[0,0],keys=[[0,0],[1,0]],frame_only=True,visible_phase=[.2,1],handover=True)];rows.extend(dict(id=q['id'],asset='machine-a',parent='root',type='custom_mesh',joint='fixed',axis='x',origin=[0,0,0],offset=q['offset'],size=q['size'],limits=[0,0],keys=[[0,0],[1,0]],color=q['color'],mesh=q['mesh']) for q in m['parts']);p['assembly_links']={'hall':rows};validate(p);self.assertEqual(unpack(pack(p)),p)
    def test_handover_and_color_rejection(self):
        p,r=imported_fixture();row=next(q for q in r['rows'] if q['id']=='urdf-3-visual-1');row.update(color='#abcdef',visible_phase=[.3,1],handover=True);validate(p)
        for change in ({'visible_phase':[0,.8]},{'color':'red'},{'handover':1}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                q=deepcopy(p);next(x for x in q['assembly_links']['hall'] if x['id']==row['id']).update(change);validate(q)
        p['assembly_links']['hall'][0]['visible_phase']=[0,.7]
        with self.assertRaisesRegex(ValueError,'ancestor'):validate(p)
