from copy import deepcopy
import unittest
from test_universal_resources_v157 import fixture
from test_universal_assembly_v170 import links
from industrial_twin.universal_workcells import capture,propose
from industrial_twin.universal_project import simulate,validate
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_assembly import transform_point

def source():
    p=fixture();p['assembly_links']={'hall':links()};p['motion_profiles']={'hall':[dict(id='spindle',asset='machine-a',axis='y',travel=.2,cycles=2,x=0,y=.5,z=0,width=.2,depth=.2,height=.2)]};return p

def target():
    p=fixture();p.pop('geometry');p['machine_slots']['make']=[{'asset':'','outages':[[0,60]]},{'asset':'','outages':[]}];p['plants'][0]['id']='destination';p['stations'][0]['plant']='destination';p['buffers'][0]['plant']=p['buffers'][1]['plant']='destination';return p

class WorkcellTests(unittest.TestCase):
    def test_group_transform_and_remapping(self):
        p=source();baseline=deepcopy(p);t=capture(p,'hall',['machine-a','machine-b'],'machine-a','Twin machines');self.assertEqual(p,baseline)
        dest=target();before=deepcopy(dest);r=propose(dest,'destination',t,-3,-5,90,{'machine-a':{'station':'make','slot':1},'machine-b':{'station':'make','slot':2}});q=r['project'];self.assertEqual(dest,before)
        g=q['geometry']['destination'];self.assertAlmostEqual(g['assets'][1]['x'],-3);self.assertAlmostEqual(g['assets'][1]['z'],5);self.assertEqual(g['assets'][1]['yaw'],90)
        a,b=q['assembly_links']['destination'];self.assertEqual(b['parent'],a['id']);self.assertEqual(a['asset'],g['assets'][0]['id']);self.assertEqual(transform_point([a,b],b['id'],[0,0,0],.5),transform_point(links(),'slide',[0,0,0],.5));self.assertEqual(q['motion_profiles']['destination'][0]['asset'],g['assets'][0]['id']);self.assertEqual(q['machine_slots']['make'][0]['outages'],[[0,60]])
        self.assertEqual(simulate(q)['summary'],simulate(dest)['summary']);self.assertEqual(unpack(pack(q)),q);validate(q)
    def test_repeat_copy_ids_and_conflict(self):
        p=source();t=capture(p,'hall',['machine-a'],'machine-a','Cell');r=propose(p,'hall',t,0,7);q=r['project'];self.assertEqual(len({a['id'] for a in q['assembly_links']['hall']}),4);self.assertEqual(len(pack(q)['meshes']),1)
        before=deepcopy(q)
        for args in [(0,7,0,None),(19,14,0,None),(0,-7,0,{'machine-a':{'station':'make','slot':1}})]:
            with self.subTest(args=args),self.assertRaises(ValueError):propose(q,'hall',t,*args)
        self.assertEqual(q,before)
    def test_malformed_parent_and_slot_duplicate(self):
        t=capture(source(),'hall',['machine-a','machine-b'],'machine-a','Cell');t['assembly_links']['template'][1]['parent']='bad'
        with self.assertRaises(ValueError):propose(target(),'destination',t,-5,0)
        t=capture(source(),'hall',['machine-a','machine-b'],'machine-a','Cell')
        with self.assertRaises(ValueError):propose(target(),'destination',t,-5,0,0,{k:{'station':'make','slot':1} for k in ['machine-a','machine-b']})
    def test_nested_codec(self):
        t=capture(source(),'hall',['machine-a'],'machine-a','Cell');row=deepcopy(t['assembly_links']['template'][1]);row['id']='another';t['assembly_links']['template'].append(row)
        r={'project':target(),'template':t};self.assertEqual(unpack(pack(r)),r)
