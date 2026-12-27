"""v0.46–v0.48 source-bound virtual factory acceptance tests."""
import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.factory_motion_v045 import compile_factory_motion, demo, demo_with_axis
from industrial_twin.factory_interference_v046 import verify_factory_motion
from industrial_twin.factory_godot_v047 import export_godot_motion
from industrial_twin.factory_performance_v048 import analyse_factory
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.world3d import DEFAULT_ASSETS


class FactoryIntelligenceCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example=demo_with_axis()
        cls.motion=compile_factory_motion(cls.example)
        cls.single=compile_factory_motion(demo())

    def test_verification_safe_schema(self):
        r=verify_factory_motion({'motion':self.motion})
        self.assertFalse(r['machine_approved'])
        self.assertFalse(r['hardware_output'])
        self.assertFalse(r['coverage']['continuous_swept_check'])
        self.assertEqual(r['coverage']['robot_tracks'],2)
        self.assertGreater(r['sampled_times'],5)

    def test_two_track_contact(self):
        m=copy.deepcopy(self.single)
        t=copy.deepcopy(m['tracks'][0]);t['id']='simultaneous_robot';t['robot_id']='other'
        m['tracks'].append(t)
        r=verify_factory_motion({'motion':m})
        self.assertEqual(r['status'],'CONTACT')
        self.assertTrue(any(x['kind']=='ROBOT_VS_ROBOT' for x in r['events']))

    def test_extraneous_asset_contact(self):
        m=copy.deepcopy(self.single)
        pt=m['tracks'][0]['samples'][0]['link_points_m'][0]
        origin=m['factory_origin_m']
        a=copy.deepcopy(DEFAULT_ASSETS[0])
        a['x']=pt[0]+origin[0];a['z']=origin[2]-pt[1]
        r=verify_factory_motion({'motion':m,'assets':[a]})
        self.assertGreater(r['sampled_contacts'],0)
        e=verify_factory_motion({'motion':m,'assets':[a],'exclude_asset_ids':[a['id']]})
        self.assertLess(e['sampled_contacts'],r['sampled_contacts'])

    def test_exclusion_requires_real_asset(self):
        with self.assertRaisesRegex(ValueError,'Excluded equipment'):
            verify_factory_motion({'motion':self.single,'exclude_asset_ids':['not-present']})

    def test_contact_reduction_on_separation(self):
        m=copy.deepcopy(self.single)
        new=copy.deepcopy(m['tracks'][0]);new['id']='other';new['robot_id']='other'
        new['samples']=[{**s,'link_points_m':[[x+4,y,z] for x,y,z in s['link_points_m']]} for s in new['samples']]
        m['tracks'].append(new)
        r=verify_factory_motion({'motion':m})
        self.assertEqual(r['sampled_contacts'],0)

    def test_reject_nonfinite_segments(self):
        m=copy.deepcopy(self.single)
        m['tracks'][0]['samples'][0]['link_points_m'][0][0]=float('nan')
        with self.assertRaisesRegex(ValueError,'allowed limits'):
            verify_factory_motion({'motion':m})

    def test_reject_unsorted_samples(self):
        m=copy.deepcopy(self.single)
        m['tracks'][0]['samples'][0]['t_s']=1.4
        with self.assertRaisesRegex(ValueError,'Non-monotonic'):
            verify_factory_motion({'motion':m})

    def test_reject_invalid_schema(self):
        with self.assertRaisesRegex(ValueError,'compiled'):
            verify_factory_motion({'motion':{'schema_version':'invalid'}})

    def test_reject_invalid_margin(self):
        with self.assertRaisesRegex(ValueError,'safety margin'):
            verify_factory_motion({'motion':self.single,'margin_m':-1})

    def test_interference_deterministic(self):
        req={'motion':self.motion,'sample_interval_s':.5}
        self.assertEqual(verify_factory_motion(req),verify_factory_motion(req))

    def test_godot_right_handed_transform(self):
        r=export_godot_motion({'motion':self.motion})
        self.assertEqual(r['coordinate_system'],'RIGHT_HANDED_GODOT_Y_UP_METRES')
        s=self.motion['tracks'][0]['samples'][0]['tcp_m'];o=self.motion['factory_origin_m']
        p=r['tracks'][0]['samples'][0]['tcp_godot_m']
        for actual,expected in zip(p,[o[0]+s[0],o[1]+s[2],o[2]-s[1]]):
            self.assertAlmostEqual(actual,expected,places=6)

    def test_godot_preserves_absolute_time(self):
        r=export_godot_motion({'motion':self.motion})
        for exported,original in zip(r['tracks'],self.motion['tracks']):
            self.assertEqual([x['t_s'] for x in exported['samples']],
                             [round(x['t_s'],6) for x in original['samples']])

    def test_godot_is_neutral(self):
        r=export_godot_motion({'motion':self.motion})
        self.assertFalse(r['verified_in_godot'])
        self.assertFalse(r['hardware_output'])
        self.assertFalse(r['machine_approved'])
        self.assertEqual(r['evidence_sha256'],export_godot_motion({'motion':self.motion})['evidence_sha256'])

    def test_godot_builtin_demo(self):
        path=Path(__file__).parents[1]/'godot_factory/data/factory_motion_v047_demo.json'
        obj=json.loads(path.read_text())
        self.assertEqual(obj['schema_version'],'forgetwin-godot-factory-motion-v047-1')
        self.assertEqual(len(obj['tracks']),2)

    def test_godot_visual_script_exists(self):
        p=Path(__file__).parents[1]/'godot_factory/scripts/FactoryMotionPlayer.gd'
        self.assertIn('func set_time',p.read_text())
        self.assertIn('factory_motion_player.call("set_time",time_s)',(p.parent/'Main.gd').read_text())

    def test_task_metrics(self):
        r=analyse_factory({'motion':self.motion})
        self.assertFalse(r['hardware_output'])
        self.assertGreater(r['baseline']['makespan_s'],0)
        self.assertEqual(r['baseline']['task_count'],len(self.motion['tasks']))
        self.assertGreater(len(r['baseline']['robot_utilization']),0)
        self.assertIsNone(r['scenario'])

    def test_task_scenario_is_independent(self):
        st=copy.deepcopy(self.example['station'])
        key=st['tasks'][0]['id']
        raw={'motion':self.motion,'station':st,'task_duration_factors':{key:1.5}}
        r=analyse_factory(raw)
        self.assertIsNotNone(r['scenario'])
        self.assertEqual(st,self.example['station'])
        self.assertIn('scenario_assumption',r['scenario'])

    def test_task_rejects_nans(self):
        for value in (float('nan'),float('inf'),True,8.,-3.):
            with self.subTest(value=value),self.assertRaises(ValueError):
                analyse_factory({'motion':self.motion,'station':self.example['station'],
                  'task_duration_factors':{'task_a':value}})

    def test_unknown_scenario_task(self):
        with self.assertRaisesRegex(ValueError,'Unknown task'):
            analyse_factory({'motion':self.motion,'station':self.example['station'],
                             'task_duration_factors':{'ghost':1.1}})

    def test_schedule_detects_overlap(self):
        m=copy.deepcopy(self.motion)
        a=copy.deepcopy(m['tasks'][0]);a['id']='test-overlap';a['start_s']=m['tasks'][0]['start_s'];
        m['tasks'].append(a)
        r=analyse_factory({'motion':m})
        self.assertTrue(r['baseline']['schedule_warnings'])

    def test_schedule_deterministic(self):
        req={'motion':self.motion,'station':self.example['station']}
        self.assertEqual(analyse_factory(req),analyse_factory(req))


class FactoryIntelligenceHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.runtime=Runtime(str(Path(cls.tmp.name)/'factory48.db'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
        cls.src=demo()
        cls.motion=compile_factory_motion(cls.src)
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=4)
        cls.runtime.close();cls.tmp.cleanup()
    def send(self,path,obj=None):
        data=json.dumps(obj).encode() if obj is not None else None
        req=Request(self.url+path,data=data,method='POST' if data else 'GET',
                    headers={'Content-Type':'application/json'} if data else {})
        with urlopen(req,timeout=60) as res:return json.loads(res.read()) if path.startswith('/api') else res.read()
    def test_all_three_routes(self):
        for name in ['interference','godot-export','performance']:
            with self.subTest(name=name):
                data=self.send('/api/v1/factory-motion/'+name,{'motion':self.motion})
                self.assertFalse(data['hardware_output'])
    def test_reject_invalid(self):
        for path in ['interference','godot-export','performance']:
            with self.subTest(path=path),self.assertRaises(HTTPError) as err:
                self.send('/api/v1/factory-motion/'+path,{'motion':{}})
            self.assertEqual(err.exception.code,400)
    def test_updated_browser_ui(self):
        html=self.send('/world3d')
        for control in [b'fiVerify',b'fiGodot',b'fiAnalyze',b'fiFactor',b'fiResults']:
            self.assertIn(control,html)
        js=self.send('/world3d.js')
        self.assertIn(b'factoryIntelligenceInit',js)
        self.assertIn(b'factory-motion/interference',js)

if __name__=='__main__':unittest.main()
