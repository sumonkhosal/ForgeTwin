"""Acceptance/regression tests for the classic-car network. All inputs fictional."""
from copy import deepcopy
from collections import Counter,defaultdict
from pathlib import Path
import json,math,tempfile,threading,unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from industrial_twin.multiplant_v065 import DEFAULT,STAGES,ROUTES,PLANTS,SUPPLIERS,TERMINAL,simulate,validate,compare,nominal_bom,NetworkWorkspace,engineering_study
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class NetworkModelTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.config=deepcopy(DEFAULT);cls.config['days']=9;cls.r=simulate(cls.config)
 def test_nominal_bom(self):
  b=nominal_bom();self.assertEqual(set(b['purchased_kits_per_car']),set(SUPPLIERS));self.assertTrue(all(v==1 for v in b['purchased_kits_per_car'].values()));self.assertEqual(b['tree']['stage'],'Q10')
 def test_deterministic(self):
  r=simulate(self.config);self.assertEqual(r,self.r)
 def test_identity_and_order_balance(self):
  s=self.r['summary'];self.assertEqual(s['identity_balance_errors'],{});self.assertEqual(s['ordered'],s['delivered']+s['backlog']);self.assertEqual(s['backlog'],s['allocated_in_flight']+s['unallocated']);self.assertEqual(s['token_balance']['created'],s['token_balance']['consumed']+s['token_balance']['live']);self.assertGreater(s['delivered'],0)
 def test_buffer_reservations_every_snapshot(self):
  for snap in self.r['snapshots']:
   for k,v in snap['stock'].items():self.assertGreaterEqual(v,0);self.assertLessEqual(v+snap['reserved'].get(k,0),self.r['capacities'][k])
 def test_unique_consumption_and_parent_chronology(self):
  r=self.r;used=Counter();produced=[]
  for j in r['jobs']:
   self.assertEqual(len(j['inputs']),len(STAGES[j['stage']]['inputs']))
   for i in j['inputs']:used[i]+=1;self.assertLessEqual(r['tokens'][i]['t'],j['start'])
   if j['output']:
    produced.append(j['output']);tok=r['tokens'][j['output']];self.assertEqual(tok['parents'],j['inputs']);self.assertEqual(tok['t'],j['end'])
  self.assertTrue(all(n==1 for n in used.values()));self.assertEqual(len(produced),len(set(produced)))
 def test_marriage_and_nominal_genealogy(self):
  r=self.r;t=r['tokens'];d=r['deliveries'][0];seen=set();leaves=Counter();stages=Counter()
  def walk(i):
   self.assertNotIn(i,seen);seen.add(i);node=t[i];stages[node['source']]+=1
   if not node['parents']:leaves[node['sku']]+=1
   for a in node['parents']:walk(a)
  walk(d['id']);self.assertEqual(leaves,Counter(nominal_bom()['purchased_kits_per_car']));self.assertEqual(stages['C40'],1);self.assertEqual(stages['C20'],1);self.assertEqual(stages['C30'],1)
 def test_resource_intervals(self):
  r=self.r;by=defaultdict(list);staff=defaultdict(list);end=self.config['days']*1440
  for j in r['jobs']:
   s=STAGES[j['stage']];by[(j['stage'],j['slot'])].append((j['start'],j['end']));self.assertLess(j['slot'],s['machines']);self.assertGreater(j['end'],j['start'])
   staff[s['plant']]+=[(j['start'],s['workers']),(min(end,j['end']),-s['workers'])]
   if s['kind']!='oven':self.assertGreaterEqual(j['start']%1440,360);self.assertLessEqual(j['start']%1440+j['end']-j['start'],1320)
  for q in by.values():self.assertTrue(all(b[0]>=a[1] for a,b in zip(q,q[1:])))
  for p,events in staff.items():
   n=0
   for t,delta in sorted(events):n+=delta;self.assertLessEqual(n,PLANTS[p][2]);self.assertGreaterEqual(n,0)
 def test_dispatch_and_fleet_constraints(self):
  by=defaultdict(list);r=self.r
  for q in r['shipments']:
   x=ROUTES[q['route']];self.assertEqual(q['departure']%x['interval_min'],0);self.assertEqual(q['arrival']-q['departure'],x['lead_min']);self.assertEqual(q['qty'],len(q['tokens']));self.assertLessEqual(q['qty'],x['capacity']);self.assertTrue(all(r['tokens'][i]['t']<=q['departure'] for i in q['tokens']));by[q['route']]+=[(q['departure'],1),(q['return'],-1)]
  for rid,l in by.items():
   count=0
   for _,d in sorted(l):count+=d;self.assertLessEqual(count,ROUTES[rid]['fleet'])
 def test_local_carrier_constraint_and_inventory_delay(self):
  r=self.r;by=defaultdict(list);seen=set()
  for m in r['local_handling']:
   j=r['jobs'][m['job']];self.assertEqual(m['token'],j['output']);self.assertEqual(m['queued'],j['end']);self.assertGreaterEqual(m['departure'],m['queued']);self.assertGreater(m['arrival'],m['departure']);self.assertNotIn(m['token'],seen);seen.add(m['token']);by[m['plant']]+=[(m['departure'],1),(m['arrival'],-1)]
   if m['status']=='arrived':self.assertEqual(j['ready_t'],m['arrival'])
  for p,l in by.items():
   n=0
   for _,d in sorted(l):n+=d;self.assertLessEqual(n,4 if p=='assembly' else 2)
  ready={m['token']:m['arrival'] for m in r['local_handling']};arrivals=defaultdict(list)
  for s in r['shipments']:
   for i in s['tokens']:arrivals[i].append(s['arrival']);self.assertGreaterEqual(s['departure'],ready.get(i,0))
  for j in r['jobs']:
   for i in j['inputs']:self.assertGreaterEqual(j['start'],max([ready.get(i,0),*arrivals.get(i,[])]))
 def test_metrics_reconcile_machine_calendar(self):
  for m in self.r['stage_metrics']:
   self.assertAlmostEqual(sum(v for k,v in m.items() if k.endswith('_machine_min')),self.config['days']*1440*STAGES[m['id']]['machines']);self.assertGreaterEqual(m['utilization_pct'],0);self.assertLessEqual(m['utilization_pct'],100)
 def test_no_demand_pull_vs_stock(self):
  c=deepcopy(DEFAULT);c.update(days=3,demand_per_day=0,finished_target=0);r=simulate(c);self.assertEqual(r['summary']['made'],0);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(next(x for x in r['stage_metrics'] if x['id']=='C40').get('started',0),0);c['planning_mode']='stock';self.assertGreater(simulate(c)['summary']['made'],0)
 def test_no_component_no_marriage(self):
  c=deepcopy(DEFAULT);c.update(days=2,initial_kits=0,outages=[{'stage':'E10','start_h':0,'duration_h':48}]);r=simulate(c);self.assertFalse(any(x['stage']=='C40' for x in r['jobs']));self.assertEqual(r['summary']['delivered'],0)
 def test_all_failed_reworked_and_scrapped(self):
  c=deepcopy(DEFAULT);c.update(days=4,quality_fail_pct=100,retest_fail_pct=100);r=simulate(c);self.assertGreater(r['summary']['rework'],0);self.assertGreater(r['summary']['scrap'],0);self.assertEqual(r['summary']['delivered'],0);self.assertEqual(r['summary']['made'],0)
 def test_outage_comparison_changes_outcome(self):
  c=deepcopy(DEFAULT);c.update(days=14,outages=[{'stage':'E10','start_h':24,'duration_h':168}]);r=compare(c);self.assertLess(r['scenario']['delivered'],r['base']['delivered']);self.assertEqual(r['base']['ordered'],r['scenario']['ordered']);self.assertNotEqual(r['base_fingerprint'],r['scenario_fingerprint'])
 def test_zero_hours_and_bad_values_rejected(self):
  for update in ({'days':0},{'seed':True},{'shift_hours':19},{'reorder_target':2},{'buffer_multiplier':float('nan')},{'finished_target':-1},{'route_multiplier':{'FAKE':1}},{'cycle_multiplier':{'E10':0}},{'planning_mode':'unknown'},{'outages':[{'stage':'X','start_h':1,'duration_h':2}]}):
   with self.subTest(update=update):
    c=deepcopy(DEFAULT);c.update(update)
    with self.assertRaises(ValueError):validate(c)
 def test_reference_engine_calls(self):
  cam=engineering_study('cam');robot=engineering_study('robot');self.assertGreater(cam['duration_s'],0);self.assertFalse(cam['evidence']['machine_ready']);self.assertGreater(len(cam['evidence']['toolpath']),0);self.assertEqual(robot['evidence']['status'],'PREVIEWED');self.assertFalse(robot['evidence']['hardware_output']);self.assertEqual(robot['evidence']['errors'],[])
 def test_asset_manifest_and_glb_headers(self):
  p=Path(__file__).resolve().parents[1];manifest=json.loads((p/'src/industrial_twin/static/classic_assets.json').read_text());self.assertEqual(len(manifest['assets']),23)
  for k,a in manifest['assets'].items():
   self.assertGreater(a['faces'],0);self.assertTrue((p/'assets/cad/multiplant'/a['file']).read_bytes().startswith(b'glTF'));self.assertEqual(sum(len(x['triangles'])//18 for x in a['parts']),a['faces']);self.assertTrue(all(math.isfinite(v) for x in a['parts'] for v in x['triangles']))
 def test_workspace_revisions(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'pilot.sqlite3';w=NetworkWorkspace(p);r=w.get();c=r['config'];c['days']=5;d2=w.save(c,r['revision'],'Network A');self.assertEqual(d2['revision'],2);self.assertEqual(NetworkWorkspace(p).get(),d2)
   with self.assertRaises(ValueError):w.save(c,1,'Conflicting')

class NetworkHTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.tmp.name)/'net.sqlite3'),auto_start=False);cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.thread.join(3);cls.rt.close();cls.tmp.cleanup()
 def req(self,path,body=None):
  req=Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'},method='POST' if body is not None else 'GET');return urlopen(req,timeout=30).read()
 def test_pages_and_shell(self):
  for p,text in [('/app',b'FT Classic 1600'),('/suite.js',b'network/classic1600'),('/multiplant',b'Vehicle genealogy'),('/multiplant_v065.js',b'drawHandling'),('/multiplant_renderer.js',b'renderGL')]:
   with self.subTest(p=p):self.assertIn(text,self.req(p))
 def test_model_run_validation_save(self):
  m=json.loads(self.req('/api/v1/multiplant/model'));self.assertEqual(len(m['plants']),11);self.assertEqual(len(m['stages']),25);c=m['config'];c['days']=2
  r=json.loads(self.req('/api/v1/multiplant/run',{'config':c}));self.assertEqual(r['summary']['ordered'],128);self.assertEqual(r['summary']['identity_balance_errors'],{})
  r=json.loads(self.req('/api/v1/multiplant/save',{'config':c,'expected_revision':m['project']['revision'],'name':'Classic test'}));self.assertEqual(r['name'],'Classic test');self.assertEqual(json.loads(self.req('/api/v1/multiplant/project'))['config']['days'],2)
  c['days']=0
  for route,body in [('/api/v1/multiplant/validate-config',{'config':c}),('/api/v1/multiplant/run',{'config':c})]:
   with self.assertRaises(HTTPError) as e:self.req(route,body)
   self.assertEqual(e.exception.code,400)
  with self.assertRaises(HTTPError) as e:self.req('/api/v1/multiplant/hardware',{'start':True})
  self.assertEqual(e.exception.code,404)
 def test_compare_and_study_endpoint(self):
  c=deepcopy(DEFAULT);c['days']=2;c['initial_kits']=0;r=json.loads(self.req('/api/v1/multiplant/compare',{'config':c}));self.assertEqual(r['base']['ordered'],r['scenario']['ordered']);self.assertEqual(r['scope'][:12],'Same horizon');r=json.loads(self.req('/api/v1/multiplant/study',{'kind':'robot'}));self.assertFalse(r['evidence']['hardware_output'])

if __name__=='__main__':unittest.main()
