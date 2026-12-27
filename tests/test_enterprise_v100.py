"""Enterprise projection regression and HTTP delivery; no physical claims."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_v100 import build
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class EnterpriseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs=[(n,n.simulate()) for n in (survey,car)]
        cls.results=[(n,r,build(r,n)) for n,r in cls.runs]
    def test_material_ledger_all_snapshots(self):
        for n,r,e in self.results:
            with self.subTest(network=n.SCHEMA):
                a=e['audit'];self.assertGreater(a['snapshot_checks'],1000)
                self.assertEqual(a['material_discrepancies'],[])
                self.assertEqual(a['source_errors'],[]);self.assertEqual(a['identity_errors'],{})
    def test_customer_order_count_and_times(self):
        for n,r,e in self.results:
            with self.subTest(network=n.SCHEMA):
                orders=e['customer_orders'];self.assertEqual(len(orders),r['summary']['ordered']);self.assertEqual(sum('delivery_id' in o for o in orders),r['summary']['delivered'])
                self.assertEqual(sum('allocated_t' in o and 'delivery_id' not in o for o in orders),r['summary']['allocated_in_flight']);self.assertEqual(e['audit']['order_errors'],[])
    def test_source_and_routing_register(self):
        for n,r,e in self.results:
            with self.subTest(network=n.SCHEMA):
                self.assertEqual({p['buffer'] for p in e['parts']},set(n.BUFFERS));self.assertEqual({p['id'] for p in e['routing']},set(n.STAGES)); ids={p['id'] for p in e['suppliers']}
                self.assertTrue(all(p['supplier_id'] in ids for p in e['purchases']));self.assertTrue(all('Not modeled' in p['upstream'] for p in e['suppliers']))
    def test_service_register_deterministic_and_capacity(self):
        for n,r,e in self.results:
            with self.subTest(network=n.SCHEMA):
                cases=e['service_cases'];self.assertEqual(cases,build(r,n)['service_cases']);self.assertTrue(cases)
                deliveries={d['id']:d for d in r['deliveries']}
                previous=0
                for c in cases:
                    self.assertEqual(c['opened'],deliveries[c['unit']]['delivered_t']+10080);self.assertGreaterEqual(c['start'],max(previous,c['opened']));previous=c['close']
    def test_no_supply(self):
        for n in (survey,car):
            c=n.validate();c.update(days=1,initial_kits=0);r=n.simulate(c);e=build(r,n)
            self.assertEqual(r['summary']['delivered'],0);self.assertFalse(e['audit']['material_discrepancies']);self.assertFalse(e['service_cases'])
    def test_all_rejected_no_delivered(self):
        c=survey.validate();c.update(days=10,quality_fail_pct=100,retest_fail_pct=100);r=survey.simulate(c);e=build(r,survey)
        self.assertEqual(r['summary']['delivered'],0);self.assertFalse(e['audit']['material_discrepancies']);self.assertFalse(e['service_cases'])
    def test_audit_detects_corrupted_snapshot(self):
        n=survey;c=n.validate();c['days']=1;r=n.simulate(c);k=next(iter(r['snapshots'][0]['stock']));r['snapshots'][0]['stock'][k]+=1
        self.assertTrue(build(r,n)['audit']['material_discrepancies'])
    def test_archive_durable_isolated_and_gated(self):
        from industrial_twin.storage import EventStore
        from industrial_twin.enterprise_v100 import Archive
        with tempfile.TemporaryDirectory() as d:
            db=str(Path(d)/'archive.sqlite3');store=EventStore(db);a=Archive(store)
            for key,n in [('survey',survey),('classic',car)]:
                c=n.validate();c['days']=1;r=n.simulate(c);r['enterprise']=build(r,n);a.remember(key,r)
                with self.assertRaises(ValueError):a.save(key,'wrong')
                a.save(key,r['fingerprint']);self.assertEqual(a.load(key)['fingerprint'],r['fingerprint'])
            store.close();store=EventStore(db);a=Archive(store)
            self.assertNotEqual(a.load('survey')['fingerprint'],a.load('classic')['fingerprint']);store.close()

    def test_finance_cost_basis(self):
        for n,r,e in self.results:
            with self.subTest(network=n.SCHEMA):
                cost=r['summary']['cost'];self.assertAlmostEqual(sum(p['cost_eur'] for p in e['purchases']),cost['purchased_eur']);self.assertAlmostEqual(sum(n.SUPPLIERS[k]['cost_eur']*v for k,v in e['opening_stock'].items()),cost['opening_stock_eur'])

class EnterpriseHTTP(unittest.TestCase):
    def test_shared_routes_and_exact_run(self):
        with tempfile.TemporaryDirectory() as d:
            rt=Runtime(str(Path(d)/'db'),auto_start=False);s=TwinHTTPServer(('127.0.0.1',0),rt,None);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();base=f'http://127.0.0.1:{s.server_port}'
            try:
                for route,n in [('uav-network',survey),('multiplant',car)]:
                    with self.subTest(route=route):
                        with urlopen(base+'/'+route) as f: html=f.read().decode()
                        self.assertIn('data-tab="enterprise"',html);self.assertIn('/enterprise_v100.js',html)
                        c=n.validate();c['days']=2
                        with urlopen(Request(base+'/api/v1/'+route+'/run',data=json.dumps({'config':c}).encode(),headers={'Content-Type':'application/json'}),timeout=30) as f:r=json.load(f)
                        self.assertEqual(r['fingerprint'],r['enterprise']['fingerprint']);self.assertEqual(r['enterprise']['audit']['material_discrepancies'],[])
                with urlopen(base+'/enterprise_v100.js') as f:self.assertIn('const enterpriseView',f.read().decode())
            finally:s.shutdown();s.server_close();t.join(3);rt.close()
