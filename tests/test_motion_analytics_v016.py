import copy
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError

from industrial_twin.motion_v016 import profile
from industrial_twin.analytics_studio_v014 import run_graph,SCHEMA
from industrial_twin.analytics_advanced_v016 import dataset_profile
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


def graph(types, params=None):
    params=params or {}
    return {'schema_version':SCHEMA,'name':'Extended analytics test',
        'nodes':[{'id':f'n{i}','type':t,'x':i*220,'y':70,'params': params.get(t, {})} for i,t in enumerate(types)],
        'edges':[{'from':f'n{i}','to':f'n{i+1}'} for i in range(len(types)-1)]}


class MotionTests(unittest.TestCase):
    def test_default_profile_invariants(self):
        r=profile({}); s=r['summary']
        self.assertAlmostEqual(s['cycle_time_s'],s['motion_time_s']+s['dwell_time_s'],places=3)
        self.assertEqual(s['segment_count'],3)
        self.assertAlmostEqual(r['samples'][0]['t_s'],0)
        self.assertAlmostEqual(r['samples'][-1]['t_s'],s['cycle_time_s'],places=3)
        self.assertEqual(r['samples'][-1]['position_m'],r['points_m'][-1])
        self.assertTrue(all(a['t_s']<=b['t_s'] for a,b in zip(r['samples'],r['samples'][1:])))
        self.assertTrue(all(a['speed_mps']<=.450001 for a in r['samples']))
        self.assertTrue(all(abs(a['acceleration_mps2'])<=.800001 for a in r['samples']))
    def test_acceleration_limited_triangle(self):
        r=profile({'points_m':[[0,0,0],[.01,0,0]],'max_velocity_mps':2,'max_acceleration_mps2':.5,'dwell_s':0})
        self.assertEqual(r['segments'][0]['t_cruise_s'],0.)
        self.assertAlmostEqual(r['summary']['cycle_time_s'],2*math.sqrt(.01/.5),places=3)
    def test_speed_overrides_and_dwell(self):
        base=profile({'dwell_s':0})
        fast=profile({'dwell_s':0,'speed_override':1.4})
        slow=profile({'dwell_s':0,'speed_override':.65})
        self.assertLessEqual(fast['summary']['cycle_time_s'],base['summary']['cycle_time_s'])
        self.assertGreaterEqual(slow['summary']['cycle_time_s'],base['summary']['cycle_time_s'])
        a=profile({'dwell_s':2})
        self.assertAlmostEqual(a['summary']['cycle_time_s']-base['summary']['cycle_time_s'],4,places=3)
        self.assertTrue(any(s['phase']=='DWELL' for s in a['samples']))
    def test_bad_parameters_rejected(self):
        for case in ({'max_velocity_mps':0},{'max_acceleration_mps2':-2},{'speed_override':3},
                     {'points_m':[[0,0,0]]},{'points_m':[[0,0,0],[float('nan'),0,0]]}):
            with self.subTest(case=case),self.assertRaises(ValueError):profile(case)
    def test_no_physical_control(self):
        r=profile({});self.assertEqual(r['source'],'SIMULATED_ONLY');self.assertIn('collision',r['warnings'][1].lower())


class EnhancedAnalyticsTests(unittest.TestCase):
    def test_profile_detects_missing_and_duplicates(self):
        rows=[{'timestamp_s':i,'x':i if i%5 else None,'y':float(i)} for i in range(50)]
        p=dataset_profile(rows);self.assertEqual(p['row_count'],50)
        self.assertEqual(p['columns'][1]['missing'],10)
        self.assertTrue(p['time_sorted'])
    def test_past_only_rolling(self):
        from industrial_twin.analytics_advanced_v016 import transform_dataset
        r=transform_dataset('rolling',{'kind':'dataset','rows':[{'t':i,'x':i} for i in range(50)]},
                              {'column':'x','new_column':'prev_mean','window':3})
        self.assertIsNone(r['rows'][0]['prev_mean'])
        self.assertEqual(r['rows'][3]['prev_mean'],1.0)
        self.assertEqual(r['rows'][5]['prev_mean'],3.0)
    def test_safe_derived_feature(self):
        from industrial_twin.analytics_advanced_v016 import transform_dataset
        rows=[{'x':4,'z':2} for _ in range(50)]
        a=transform_dataset('derive',{'kind':'dataset','rows':rows},
                          {'column':'x','second_column':'z','operation':'ratio','new_column':'ratio'})
        self.assertEqual(a['rows'][0]['ratio'],2.)
        with self.assertRaises(ValueError):transform_dataset('derive',{'kind':'dataset','rows':rows},
                          {'column':'x','second_column':'z','operation':'__import__','new_column':'risk'})
    def test_model_types_and_determinism(self):
        base=['source','profile','features','split','impute','scale','forest','evaluate']
        p={'features':{'target':'cycle_time_s','features':['belt_speed_mps','motor_current_a','temperature_c']},
            'forest':{'trees':5,'seed':27,'max_depth':3}}
        g=graph(base,p)
        a=run_graph(g);b=run_graph(g)
        self.assertEqual(a,b)
        self.assertEqual(a['metrics']['n7']['model'],'forest')
        self.assertGreaterEqual(a['metrics']['n7']['metrics']['mae'],0)
        self.assertIn('profile',a['node_results'][1]['details'])
        g['nodes'][6]['type']='tree'
        self.assertEqual(run_graph(g)['metrics']['n7']['model'],'tree')
    def test_two_model_comparison(self):
        g=graph(['source','features','split','ridge','evaluate'],
          {'features':{'target':'cycle_time_s','features':['belt_speed_mps','motor_current_a']}})
        g['nodes']+=[{'id':'f1','type':'forest','x':400,'y':300,'params':{'trees':5}},
                      {'id':'e1','type':'evaluate','x':670,'y':300,'params':{}}]
        g['edges']+=[{'from':'n2','to':'f1'},{'from':'f1','to':'e1'}]
        r=run_graph(g)
        self.assertEqual(len(r['model_comparison']['ranked']),2)
        self.assertEqual(r['model_comparison']['best_by_mae'],r['model_comparison']['ranked'][0]['node_id'])
    def test_reject_future_leakage_via_feature(self):
        from industrial_twin.analytics_advanced_v016 import transform_dataset
        rows=[{'x':1,'target':20} for _ in range(40)]
        trans=transform_dataset('rolling',{'kind':'dataset','rows':rows},{'column':'target','new_column':'target_lag','window':3})
        self.assertIsNone(trans['rows'][0]['target_lag'])


class MotionHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.temp.name)/'test.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=2);cls.rt.close();cls.temp.cleanup()
    def fetch(self,path,doc=None):
        data=json.dumps(doc).encode() if doc is not None else None
        with urlopen(Request(self.base+path,data=data,headers={'Content-Type':'application/json'} if data else {}),timeout=20) as r:
            return r.status,r.read()
    def test_new_pages(self):
        for p in ['/motion-studio','/motion_studio.js','/motion_studio.css','/analytics-studio','/workbench']:
            with self.subTest(p=p):self.assertEqual(self.fetch(p)[0],200)
    def test_motion_endpoint(self):
        status,body=self.fetch('/api/v1/motion/profile',{'max_velocity_mps':.3})
        self.assertEqual(status,200);self.assertGreater(json.loads(body)['summary']['cycle_time_s'],0)
    def test_analytics_profile_endpoint(self):
        status,body=self.fetch('/api/v1/analytics/studio/profile',{})
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['row_count'],240)
    def test_validate_endpoint(self):
        g=graph(['source','features','split','ridge','evaluate'],
            {'features':{'target':'cycle_time_s','features':['belt_speed_mps','motor_current_a']}})
        self.assertTrue(json.loads(self.fetch('/api/v1/analytics/studio/validate',{'graph':g})[1])['valid'])
    def test_invalid_motion_http_rejected(self):
        with self.assertRaises(HTTPError) as e:self.fetch('/api/v1/motion/profile',{'dwell_s':-5})
        self.assertEqual(e.exception.code,400)

if __name__=='__main__':unittest.main()
