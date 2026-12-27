import unittest
from types import SimpleNamespace
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_operations import schedule,validate_policy,planning,cost_trace,build
from industrial_twin.enterprise_v100 import build as enterprise

class OperationsTests(unittest.TestCase):
    def test_finite_parallel_lanes(self):
        s=SimpleNamespace(c={'supplier_policy':{'x':{'daily_capacity':10,'slots':2,'hold_days':1}}},t=0)
        a,b,c=[schedule(s,'x',{'lead_h':1},10) for _ in range(3)]
        self.assertEqual([a['supplier_lane'],b['supplier_lane'],c['supplier_lane']],[1,2,1]); self.assertEqual(a['arrival'],2940); self.assertEqual(c['queue_min'],1440)
    def test_validation(self):
        for bad in ({'missing':{}},{'x':{'daily_capacity':0,'slots':1,'hold_days':0}},{'x':{'daily_capacity':1,'slots':True,'hold_days':0}},{'x':{'daily_capacity':1,'slots':1,'hold_days':61}}):
            with self.assertRaises(ValueError):validate_policy(bad,{'x':{}})
    def test_baseline_results_retained(self):
        for n,count in [(car,785),(survey,309)]:
            with self.subTest(network=n.SCHEMA):
                r=n.simulate();self.assertEqual(r['summary']['delivered'],count);op=build(r,n);self.assertEqual(len(op['unit_costs']),count);self.assertTrue(all(x['direct_eur']>0 for x in op['unit_costs']));self.assertFalse(op['supplier_schedule_errors'])
    def test_supplier_constraint_changes_output(self):
        for n,expected in [(car,72),(survey,180)]:
            with self.subTest(network=n.SCHEMA):
                c=n.validate();k=next(iter(n.SUPPLIERS));c['supplier_policy']={k:{'daily_capacity':1,'slots':1,'hold_days':7}};r=n.simulate(c);e=enterprise(r,n);self.assertEqual(r['summary']['delivered'],expected);self.assertFalse(e['audit']['material_discrepancies']);self.assertFalse(e['operations']['supplier_schedule_errors']);self.assertFalse(e['audit']['identity_errors']);self.assertFalse(e['audit']['source_errors'])
    def test_forecast_no_future_receipt_leakage(self):
        c=survey.validate();c.update(days=3,initial_kits=0);r=survey.simulate(c);rows=planning(r,survey);self.assertTrue(rows);self.assertTrue(all(p['scheduled_receipts']==0 and p['projected_balance']<0 and p['first_shortage']>p['as_of'] for p in rows))
    def test_schedule_audit_detects_invalid_interval(self):
        c=survey.validate();c['days']=2;c['initial_kits']=0;k=next(iter(survey.SUPPLIERS));c['supplier_policy']={k:{'daily_capacity':1,'slots':1,'hold_days':0}};r=survey.simulate(c);p=next(p for p in r['purchases'] if p['buffer']==k);p['supplier_finish']=p['supplier_start'];self.assertTrue(build(r,survey)['supplier_schedule_errors'])
    def test_cost_from_hand_calculated_chain(self):
        n=SimpleNamespace(SUPPLIERS={'raw':{'cost_eur':10}},STAGES={'A':{'workers':2,'kw':3}},ROUTES={'R':{'cost_eur':8}})
        r={'config':{'labor_eur_hour':5,'electricity_eur_kwh':2},'tokens':{'FT-0000001':{'sku':'raw','parents':[]},'FT-0000002':{'sku':'done','parents':['FT-0000001']}},'jobs':[{'output':'FT-0000002','stage':'A','start':0,'end':60}],'shipments':[{'qty':1,'status':'arrived','route':'R','tokens':['FT-0000001']}],'deliveries':[{'id':'FT-0000002','order':'O1','delivered_t':60}]};self.assertEqual(cost_trace(r,n)[0]['direct_eur'],34)
    def test_calendar_enforces_maintenance_and_demand(self):
        for n in (car,survey):
            with self.subTest(network=n.SCHEMA):
                c=n.validate();c.update(days=5, demand_schedule={'0':0,'1':2});k=next(iter(n.STAGES));c['maintenance_policy']={k:{'first_day':1,'interval_days':2,'duration_h':24}};r=n.simulate(c);e=enterprise(r,n)
                self.assertEqual(r['summary']['ordered'],2+3*c['demand_per_day']);self.assertEqual(len(e['operations']['maintenance']),2);self.assertEqual(e['audit']['material_discrepancies'],[])
                for j in r['jobs']:
                    if j['stage']==k:
                        self.assertTrue(all(j['end']<=w['start'] or j['start']>=w['end'] for w in e['operations']['maintenance']))
                self.assertEqual(n.compare(c)['base']['ordered'],r['summary']['ordered'])
    def test_calendar_validation(self):
        for n in (car,survey):
            for patch in [{'demand_schedule':{'-1':2}},{'demand_schedule':{'0':1000}},{'maintenance_policy':{'unknown':{}}}]:
                c=n.validate();c.update(patch)
                with self.assertRaises(ValueError):n.validate(c)
