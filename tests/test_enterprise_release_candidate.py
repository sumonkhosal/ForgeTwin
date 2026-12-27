import pytest
from industrial_twin import multiplant_v065 as car,uav_network_v068 as survey
from industrial_twin.enterprise_v100 import build
from industrial_twin.enterprise_readiness import uncertainty
from industrial_twin.enterprise_release import audit
from copy import deepcopy

@pytest.mark.parametrize('n',[car,survey])
def test_actual_order_execution(n):
    c=n.validate();c.update(days=12,demand_per_day=3,export_pct=0,initial_kits=20,production_execution=True,mrp_execution=True,quality_fail_pct=30,retest_fail_pct=50)
    r=n.simulate(c);e=build(r,n);p=e['lifecycle']['production'];assert p['enabled'] and r['summary']['delivered']>0 and p['recoveries'];assert all(x['result']=='Pass' for x in e['readiness']['checks']);assert any(x['released']>0 for x in p['rows'] if x['kind']=='Transfer');assert any(x['released']>0 for x in p['rows'] if x['kind']=='Make');assert all(x['remaining']>=0 for x in p['rows']);assert all(z['positions']==z['stock']+z['reserved']+z['free'] for z in e['readiness']['zones'])
    bad=deepcopy(r);next(j for j in bad['jobs'] if j.get('plan_bindings'))['plan_bindings']=[];assert audit(bad,n,e['mrp'])['errors']
    no=n.validate();no.update(days=3,demand_per_day=0,initial_kits=20,mrp_execution=True,production_execution=True);rr=n.simulate(no);assert not rr['jobs'] and not rr['shipments'] and not rr['purchases']
    with pytest.raises(ValueError):n.validate({**n.validate(),'production_execution':True})

@pytest.mark.parametrize('n',[car,survey])
def test_paired_experiment(n):
    c=n.validate();c.update(days=2,demand_per_day=2,initial_kits=0);r=uncertainty(c,n,[4,5]);assert len(r['rows'])==4 and len(r['groups'])==2;assert not any(x['identity_errors'] for x in r['rows'])
    assert r==uncertainty(c,n,[4,5]);assert {x['policy'] for x in r['rows']}=={'Buy-only MRP','Planned execution'}
    for s in ([1,1],[[] ,2],[1],['1',2]):
        with pytest.raises(ValueError):uncertainty(c,n,s)

def test_revision_chain(tmp_path):
    from industrial_twin.storage import EventStore
    from industrial_twin.enterprise_plm import RevisionStore
    from industrial_twin.enterprise_changes import ChangeStore
    f=tmp_path/'db';store=EventStore(f);p=RevisionStore(store);e=ChangeStore(store,p);h=e.history('classic');assert not h['history'];c=car.validate();c['days']=3
    a=e.release('classic',0,h['product_sha256'],c,'First simulated configuration');assert a['revision']==1
    with pytest.raises(ValueError):e.release('classic',0,h['product_sha256'],c,'Stale revision')
    with pytest.raises(ValueError):e.release('classic',1,'invalid',c,'Stale product')
    c['days']=4;b=e.release('classic',1,h['product_sha256'],c,'Extended horizon');assert b['previous']==a['sha256'];assert b['changes']==[{'key':'days','before':3,'after':4}]
    assert not e.history('survey')['history'];store.db.close();store=EventStore(f);e=ChangeStore(store,RevisionStore(store));assert e.history('classic')['history']==[a,b];store.db.close()

def test_immutable_archive_history(tmp_path):
    from industrial_twin.storage import EventStore
    from industrial_twin.enterprise_v100 import Archive
    s=EventStore(tmp_path/'archive');a=Archive(s);ids=[]
    for days in [2,3]:
        cfg=car.validate();cfg.update(days=days,demand_per_day=2,initial_kits=0);r=car.simulate(cfg);r['enterprise']=build(r,car);a.remember('classic',r);saved=a.save('classic',r['fingerprint'],r['enterprise']['plm']['run_binding']);ids.append(saved['archive_id']);assert a.save('classic',r['fingerprint'])['archive_id']==ids[-1]
    assert [x['archive_id'] for x in a.history('classic')]==ids[::-1];assert a.load('classic',ids[0])['config']['days']==2;assert a.load('classic')['config']['days']==3;assert not a.history('survey');s.db.close()

def test_investment_assumptions():
    from industrial_twin.enterprise_readiness import investment
    r={'fingerprint':'sample','summary':{'delivered':10,'cost':{'total_modeled_eur':100},'energy_kwh':30}}
    a={'price_eur':50,'capex_eur':600,'fixed_eur_per_period':100,'grid_kg_co2e_per_kwh':.5,'periods_per_year':2};e=investment(r,a)
    assert e['annualized_cash_difference_eur']==600 and e['simple_payback_years']==1 and e['active_electricity_kg_co2e']==15
    assert investment(r,{**a,'price_eur':0})['simple_payback_years'] is None
    with pytest.raises(ValueError):investment(r,{**a,'grid_kg_co2e_per_kwh':float('nan')})
