import unittest,tempfile,json,threading
from copy import deepcopy
from pathlib import Path
from urllib.request import Request,urlopen
from industrial_twin import multiplant_v065 as car,uav_network_v068 as survey
from industrial_twin.enterprise_plm import definition,build,RevisionStore,verify_revision,make_revision,digest
from industrial_twin.storage import EventStore
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class PlmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs=[(n,n.simulate()) for n in (car,survey)]
    def test_locations_not_parts(self):
        for n,_ in self.runs:
            d=definition(n)
            self.assertEqual(set(d['buffer_to_part']),set(n.BUFFERS))
            for r in n.ROUTES.values():self.assertEqual(d['buffer_to_part'][r['source']],d['buffer_to_part'][r['destination']])
    def test_nominal_bom_leaves(self):
        for n,_ in self.runs:
            d=definition(n);leaves={d['items'][x['part']]['key'] for x in d['bom'] if x['leaf']};self.assertEqual(leaves,set(n.SUPPLIERS))
    def test_full_runs(self):
        for n,r in self.runs:
            b=build(r,n);self.assertEqual(b['checks']['errors'],[]);self.assertEqual(b['checks']['work_orders'],len(r['jobs']));self.assertEqual(b['checks']['shipment_items'],sum(len(s['tokens']) for s in r['shipments']))
    def test_rehashed_routing_edit_is_rejected(self):
        n,r=self.runs[0];rev=make_revision(n);rev['definition']['routing'][0]['nominal_minutes']=1;rev['sha256']=digest({k:v for k,v in rev.items() if k!='sha256'});self.assertTrue(verify_revision(rev));self.assertIn('Invalid or incompatible revision',build(r,n,rev)['checks']['errors'])
    def test_wrong_input_is_rejected(self):
        n,r=self.runs[0];r={**r,'jobs':[deepcopy(r['jobs'][0])]};r['jobs'][0]['inputs']=['invalid'];self.assertTrue(any('input mismatch' in e for e in build(r,n)['checks']['errors']))
    def test_wrong_shipment_is_rejected(self):
        n,r=self.runs[0];r={**r,'shipments':[deepcopy(r['shipments'][0])]};r['shipments'][0]['tokens']=['invalid'];self.assertTrue(any('part mismatch' in e for e in build(r,n)['checks']['errors']))
    def test_revision_history_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'db');store=EventStore(path);s=RevisionStore(store);a=s.current('classic');part=next(iter(a['definition']['items']));b=s.release('classic',1,part,'Changed description','Metadata correction');self.assertEqual(b['previous'],a['sha256']);self.assertEqual(b['revision'],2);self.assertTrue(verify_revision(b));self.assertEqual(s.current('survey')['revision'],1)
            with self.assertRaises(ValueError):s.release('classic',1,part,'Stale','Conflict')
            with self.assertRaises(ValueError):s.release('classic',2,'unknown','Example','Conflict')
            store.close();store=EventStore(path);s=RevisionStore(store);self.assertEqual(s.current('classic'),b);self.assertEqual(len(s.history('classic')['history']),2);store.close()
    def test_version_binding(self):
        n,r=self.runs[0]
        with tempfile.TemporaryDirectory() as tmp:
            store=EventStore(str(Path(tmp)/'db'));s=RevisionStore(store);a=s.current('classic');p=next(iter(a['definition']['items']));b=s.release('classic',1,p,'Alternate label','Rewording only');old=build(r,n,a);new=build(r,n,b);self.assertNotEqual(old['run_binding'],new['run_binding']);self.assertEqual(old['checks'],new['checks']);self.assertEqual(old['revision'],a);store.close()
    def test_http_revision_binding_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt=Runtime(str(Path(tmp)/'db'),auto_start=False);srv=TwinHTTPServer(('127.0.0.1',0),rt,None);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();base=f'http://127.0.0.1:{srv.server_port}'
            def api(path,data=None):
                with urlopen(Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'}),timeout=40) as f:return json.load(f)
            try:
                path='/api/v1/enterprise/product-definition';a=api(path+'?network=classic')['current'];p=next(iter(a['definition']['items']));c=car.validate();c['days']=1;r=api('/api/v1/multiplant/run',{'config':c});bind=r['enterprise']['plm']['run_binding'];api('/api/v1/enterprise/archive',{'network':'classic','fingerprint':r['fingerprint'],'product_binding':bind});b=api(path,{'network':'classic','expected_revision':1,'part':p,'description':'Updated metadata','note':'Record review'});self.assertEqual(b['revision'],2);old=api('/api/v1/enterprise/archive?network=classic');self.assertEqual(old['enterprise']['plm']['revision']['revision'],1);new=api('/api/v1/multiplant/run',{'config':c});self.assertEqual(new['enterprise']['plm']['revision']['revision'],2);self.assertEqual(r['fingerprint'],new['fingerprint']);self.assertNotEqual(bind,new['enterprise']['plm']['run_binding'])
            finally:srv.shutdown();srv.server_close();th.join(3);rt.close()
