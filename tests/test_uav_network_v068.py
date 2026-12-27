"""Acceptance tests for the aggregate civilian inspection product example."""
import json
from copy import deepcopy
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from industrial_twin import uav_network_v068 as u
from industrial_twin import multiplant_v065 as car
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class SurveyModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=u.simulate()
    def test_network_and_conservation(self):
        r=self.report; summary=r['summary']; self.assertEqual(len(u.PLANTS),8);self.assertEqual(len(u.STAGES),16)
        self.assertGreater(summary['delivered'],0); self.assertEqual(summary['ordered'],summary['delivered']+summary['backlog'])
        self.assertFalse(summary['identity_balance_errors']); b=summary['token_balance'];self.assertEqual(b['created'],b['consumed']+b['live'])
        self.assertEqual(summary['orders_by_channel']['PE'],84)
    def test_independent_from_car(self):
        self.assertNotEqual(u.SCHEMA,car.SCHEMA)
        with self.assertRaises(ValueError):u.validate(car.DEFAULT)
        with self.assertRaises(ValueError):car.validate(u.DEFAULT)
    def test_finite_buffers(self):
        r=self.report
        for s in r['snapshots']:
            for k,v in s['stock'].items():self.assertLessEqual(v+s['reserved'].get(k,0),r['capacities'][k])
    def test_trace_complete(self):
        r=self.report;tokens=r['tokens'];bom=u.nominal_bom()['purchased_kits_per_unit']
        def visit(i):
            t=tokens[i];return [t['sku']] if not t['parents'] else [v for p in t['parents'] for v in visit(p)]
        for d in r['deliveries'][:20]:self.assertEqual(sorted(visit(d['id'])),sorted(bom))
    def test_shipping_and_local_handling(self):
        for s in self.report['shipments']:self.assertLess(s['departure'],s['arrival']);self.assertLess(s['arrival'],s['return'])
        for h in self.report['local_handling']:self.assertLess(h['departure'],h['arrival'])
    def test_empty_supply(self):
        c=u.validate();c.update(days=3,initial_kits=0);r=u.simulate(c);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['made'],0)
    def test_all_final_rejected(self):
        c=u.validate();c.update(days=10,quality_fail_pct=100,retest_fail_pct=100);r=u.simulate(c);self.assertEqual(r['summary']['delivered'],0);self.assertGreater(r['summary']['scrap'],0)
    def test_save_isolation_and_revision(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'db');a=u.NetworkWorkspace(path);b=car.NetworkWorkspace(path);a.save(u.validate(),1,'Survey changed');self.assertEqual(b.get()['revision'],1);self.assertEqual(u.NetworkWorkspace(path).get()['name'],'Survey changed')
            with self.assertRaises(ValueError):a.save(u.validate(),1,'Stale')
    def test_deterministic(self):
        self.assertEqual(self.report['summary'],u.simulate()['summary'])

class SurveyHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.runtime=Runtime(str(Path(cls.tmp.name)/'test.sqlite3'),auto_start=False);cls.server=TwinHTTPServer(('127.0.0.1',0),cls.runtime,None);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.base='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(3);cls.runtime.close();cls.tmp.cleanup()
    def get(self,p):
        with urlopen(self.base+p,timeout=10) as f:return f.read().decode()
    def post(self,p,v):
        with urlopen(Request(self.base+p,data=json.dumps(v).encode(),headers={'Content-Type':'application/json'}),timeout=15) as f:return json.load(f)
    def test_routes(self):
        self.assertIn('FT Survey UAV',self.get('/uav-network'));self.assertIn('network/survey-uav',self.get('/suite.js'));self.assertIn('network/classic1600',self.get('/suite.js'));self.assertTrue(json.loads(self.get('/uav_assets.json'))['assets']);m=json.loads(self.get('/api/v1/uav-network/model'));self.assertEqual(m['schema'],u.SCHEMA)
    def test_run_and_validate(self):
        c=u.validate();c['days']=7;r=self.post('/api/v1/uav-network/run',{'config':c});self.assertEqual(r['schema'],u.SCHEMA);self.assertFalse(r['summary']['identity_balance_errors']);self.assertEqual(c,self.post('/api/v1/uav-network/validate-config',{'config':c}))
        with self.assertRaises(HTTPError):self.post('/api/v1/uav-network/run',{'config':car.DEFAULT})
    def test_comparison_and_save(self):
        c=u.validate();c['days']=7;r=self.post('/api/v1/uav-network/compare',{'config':c});self.assertEqual(r['delivered_delta'],0);self.post('/api/v1/uav-network/save',{'config':c,'name':'Survey acceptance','expected_revision':1});self.assertEqual(json.loads(self.get('/api/v1/multiplant/project'))['revision'],1)
