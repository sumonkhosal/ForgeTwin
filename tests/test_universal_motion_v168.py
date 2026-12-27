import unittest
from copy import deepcopy
from test_universal_resources_v157 import fixture
from test_universal_project import example
from test_universal_spatial_v150 import spatial_fixture
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_geometry import capture,layout_report
from industrial_twin.universal_release import release,verify_release
from industrial_twin.universal_assets import pack,unpack


def attachment():
    return dict(id='ram',asset='machine-a',axis='y',travel=-.5,cycles=2,x=0,y=1,z=0,width=.6,depth=.4,height=.25)

def roof():
    return dict(id='roof',name='Display roof',type='roof_panel',x=0,z=0,yaw=0,params=dict(width=38,depth=38,height=8))

class MotionTests(unittest.TestCase):
    def test_roof_render_only(self):
        p=spatial_fixture();r=simulate(p);g=p['geometry']['mix'];p=capture(p,'mix',g['assets']+[roof()],g['bindings']);q=simulate(p)
        self.assertEqual(r['summary'],q['summary']);self.assertEqual(r['spatial_routes'],q['spatial_routes']);self.assertFalse(any('roof' in (x['first'],x['second']) for x in layout_report(p)['overlaps']))
    def test_roof_cannot_bind(self):
        p=spatial_fixture();g=p['geometry']['mix']
        with self.assertRaises(ValueError):capture(p,'mix',g['assets']+[roof()],{'form':'roof'})
    def test_motion_is_visual_and_portable(self):
        p=fixture();a=simulate(p);p['motion_profiles']={'hall':[attachment()]};b=simulate(p)
        self.assertEqual(a['summary'],b['summary']);self.assertEqual(a['events'],b['events']);self.assertEqual(verify_release(unpack(pack(release(p,'A','motion')))),p)
    def test_motion_validation(self):
        for field,val in [('axis','script'),('travel',-20),('cycles',0),('asset','missing'),('width',0)]:
            with self.subTest(field=field):
                p=fixture();r=attachment();r[field]=val;p['motion_profiles']={'hall':[r]}
                with self.assertRaises(ValueError):validate(p)
    def test_cannot_remove_referenced_attachment_asset(self):
        p=fixture();p.pop('machine_slots');p['motion_profiles']={'hall':[attachment()]}
        with self.assertRaisesRegex(ValueError,'attachment'):capture(p,'hall',p['geometry']['hall']['assets'][1:],{})
    def test_recorded_trip_times(self):
        p=example();p['detail_playback']=True;r=simulate(p);e=next(e for e in r['events'] if e['kind']=='departure');lead=p['routes'][0]['lead_min'];self.assertEqual(e['arrival'],e['t']+lead);self.assertEqual(e['return_t'],e['t']+2*lead);self.assertGreater(e['trip'],0)
    def test_handling_identity(self):
        p=fixture();p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':60}};r=simulate(p);e=next(e for e in r['events'] if e['kind']=='handling_departure');self.assertEqual((e['station'],e['buffer'],e['arrival']-e['t']),('make','product',60));self.assertTrue(any(a['kind']=='start' and a['job']==e['job'] and a['asset'] for a in r['events']));self.assertEqual(r['summary']['audit_errors'],0)
