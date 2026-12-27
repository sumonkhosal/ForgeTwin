from copy import deepcopy
from pathlib import Path
import hashlib,json,unittest
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_release import engineering_report,release,verify_release,optimize,digest
from industrial_twin.universal_geometry import native_route,capture
from test_universal_project import example

class Universal142(unittest.TestCase):
    def setUp(self):
        self.p=example()
    def test_revision_roundtrip(self):
        p=self.p;p['engineering']={'parts':{'tile':{'revision':'B','make_buy':'make','reference':'drawing-1','note':'assumed'}}};r=release(p,'A','Initial');self.assertEqual(verify_release(r),p);self.assertEqual(r['project_hash'],simulate(p)['project_hash']);r['project']['days']=2
        with self.assertRaises(ValueError):verify_release(r)
    def test_engineering_report(self):
        p=self.p;p['engineering']={'operations':{'form':{'kind':'CAM','reference':'test-report','seconds':1200,'note':'unverified'}}};r=engineering_report(p);self.assertEqual(len(r['recipes']),2);self.assertEqual(r['operations'][0]['declared_seconds'],1200);self.assertEqual(r['operations'][0]['minutes'],10)
    def test_invalid_refs_and_inputs(self):
        for e in ({'parts':{'absent':{}}},{'finance':{'prices':{'tile':-1}}},{'operations':{'form':{'kind':'robot','reference':'x','seconds':float('nan'),'note':''}}}):
            with self.subTest(e=e):
                p=deepcopy(self.p);p['engineering']=e
                with self.assertRaises(ValueError):validate(p)
    def test_finance(self):
        p=self.p;p['engineering']={'finance':{'prices':{'tile':20},'capital_eur':1000,'carbon_kg_kwh':.4}};r=simulate(p);f=r['financial'];self.assertEqual(f['revenue_eur'],200);self.assertEqual(f['unpriced_deliveries'],0);self.assertAlmostEqual(f['modeled_contribution_eur'],200-r['summary']['cost_eur'],places=2);self.assertAlmostEqual(f['electricity_emissions_kg'],r['summary']['energy_kwh']*.4,places=3)
    def test_unpriced(self):
        self.p['engineering']={};f=simulate(self.p)['financial'];self.assertIsNone(f['modeled_contribution_eur']);self.assertEqual(f['unpriced_deliveries'],10)
    def test_grid(self):
        p=self.p;copy=deepcopy(p);r=optimize(p,'form',[1,2],'move',[1,2],2);self.assertEqual(p,copy);self.assertEqual(len(r['scenarios']),4);self.assertEqual([x['seed'] for x in r['scenarios'][0]['runs']],[42,43]);self.assertTrue(any(x['pareto'] for x in r['scenarios']));self.assertTrue(all(x['mean_delivered']==10 for x in r['scenarios']))
        with self.assertRaises(ValueError):optimize(p,'form',[1,2,3],'move',[1,2,3],2)
    def test_detail_timing(self):
        p=self.p;p['detail_playback']=True;r=simulate(p);jobs={x['job']:x for x in r['events'] if x['kind']=='start'};self.assertTrue(jobs)
        for x in r['events']:
            if x['kind']=='finish':self.assertEqual(x['t'],jobs[x['job']]['end_t'])
        self.assertEqual(r['summary'],simulate(example())['summary'])
    def test_route(self):
        p=self.p;r=native_route(p,'mix',[-8,-4],[2,-4],.5,.5);self.assertGreater(r['distance_m'],10);self.assertEqual(r['waypoints'][0],[-8,-4]);self.assertEqual(r['waypoints'][-1],[2,-4]);
        with self.assertRaises(ValueError):native_route(p,'mix',[-4,-4],[2,-4],.5,.5)
    def test_bundled_mesh(self):
        repo=Path(__file__).resolve().parents[1]
        root=repo/'src/industrial_twin/static';rows=json.loads((root/'universal_mesh_catalog_v142.json').read_text());self.assertEqual(len(rows),7)
        for name,row in rows.items():
            with self.subTest(name=name):
                self.assertEqual(row['source_sha256'],hashlib.sha256((repo/row['source']).read_bytes()).hexdigest());a={'id':'mesh','name':name,'type':'custom_mesh','x':0,'z':0,'yaw':0,'params':{k:row[k] for k in ('width','height','depth')},'mesh':row['mesh']};validate(capture(self.p,'mix',[a],{}))
    def test_route_consolidation(self):
        p=self.p;p['route_policies']={'move':{'min_lot':10,'max_wait_min':60}};r=simulate(p);self.assertGreater(r['routes'][0]['deferred_reviews'],0);self.assertLess(r['routes'][0]['trips'],simulate(example())['routes'][0]['trips']);self.assertEqual(r['summary']['delivered'],10);self.assertEqual(r['summary']['audit_errors'],0)
    def test_recovery(self):
        p=self.p;p['stations'][0]['reject_pct']=20;p['buffers'][0]['initial']=0;p['suppliers']=[dict(id='clay',name='Clay',buffer='claybin',lead_min=5,review_min=5,reorder_point=10,target=20,cost_eur=1)];p['execution_policy']='planned';base=simulate(p);p['scrap_recovery']=True;p['traceability']=True;r=simulate(p);self.assertGreater(r['recovery']['authorized'],0);self.assertGreater(r['summary']['delivered'],base['summary']['delivered']);self.assertEqual(r['summary']['audit_errors'],0);self.assertEqual(r['genealogy']['summary']['audit_errors'],0);self.assertTrue(all(x['executed']<=x['planned'] for x in r['execution']))
    def test_hierarchy(self):
        rows=engineering_report(self.p)['hierarchy'];self.assertEqual(rows[0]['material'],'tile');self.assertEqual(rows[-1]['material'],'clay');self.assertEqual(rows[-1]['quantity_per_root'],2);self.assertEqual(rows[-1]['source'],'no source')
    def test_analytics_reconcile(self):
        r=simulate(self.p);a=r['analytics'];self.assertEqual(sum(x['customer_delivered'] for x in a['plants']),r['summary']['delivered']);self.assertEqual(sum(x['delivered'] for x in a['customers']),r['summary']['delivered']);self.assertAlmostEqual(sum(x['active_energy_kwh'] for x in a['plants']),r['summary']['energy_kwh'],places=3)
    def test_import_actual_cam(self):
        from industrial_twin.cam_v013 import run_cam
        from industrial_twin.robot_manufacturing_v032 import demo
        from industrial_twin.universal_release import import_timing
        report=run_cam(demo()['cam_job']);e=import_timing(report,'forge-cam-evidence.json');self.assertEqual(e['seconds'],report['estimated_cycle_s']);self.assertEqual(e['kind'],'CAM');self.assertIn(digest(report),e['reference']);report['validated_for_machine']=True
        with self.assertRaises(ValueError):import_timing(report,'forge-cam-evidence.json')
    def test_import_robot_placement(self):
        from industrial_twin.universal_release import import_timing
        r={'schema_version':'forgetwin-cam-robot-study-evidence-v032','result':{'schema_version':'forgetwin-cam-robot-study-v032-1','simulation_only':True,'hardware_output':False,'placements':[{'completed':True,'status':'NO_FIXTURES_MODELED','ik_targets_solved':4,'ik_targets_required':4,'estimated_total_s':24,'rail_offset_m':0},{'completed':False,'status':'INCOMPLETE_IK','estimated_total_s':None}]}}
        self.assertTrue(import_timing(r,'study.json')['placements'][0]['eligible']);self.assertFalse(import_timing(r,'study.json')['placements'][1]['eligible']);self.assertEqual(import_timing(r,'study.json',0)['seconds'],24)
        with self.assertRaises(ValueError):import_timing(r,'study.json',1)
