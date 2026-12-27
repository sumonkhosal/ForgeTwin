import pytest
from industrial_twin import multiplant_v065 as car,uav_network_v068 as survey
from industrial_twin.enterprise_v100 import build
from industrial_twin.enterprise_lifecycle import optimize,service

@pytest.mark.parametrize('n',[car,survey])
def test_mrp_purchase_and_carrier(n):
    cfg=n.validate();p=next(iter(n.PLANTS));cfg.update(days=4,initial_kits=0,mrp_execution=True,carrier_policy={p:{'positions':3,'move_min':8}},demand_schedule={'1':3})
    r=n.simulate(cfg);e=build(r,n);lc=e['lifecycle']
    assert not lc['errors'] and not e['audit']['material_discrepancies'] and not e['acceptance']['errors']
    assert r['purchases'] and all(x['planned_order'] for x in r['purchases'])
    assert sum(x['released'] for x in lc['release']['rows'])==sum(x['qty'] for x in r['purchases'])
    assert next(x for x in lc['warehouse']['handling'] if x['plant']==p)['positions']==3
    assert all(x['arrival']-x['departure']==8 for x in r['local_handling'] if x['plant']==p)
    c=n.validate();c.update(days=2,mrp_execution=True,demand_per_day=0,initial_kits=0);assert not n.simulate(c)['purchases']
    for bad in [{'mrp_execution':1},{'carrier_policy':{p:{'positions':0,'move_min':4}}}]:
        with pytest.raises(ValueError):n.validate({**cfg,**bad})

@pytest.mark.parametrize('n',[car,survey])
def test_optimizer(n):
    c=n.validate();c.update(days=2,initial_kits=0);o=optimize(c,n);assert len(o['rows'])==4 and any(x['pareto'] for x in o['rows']);assert all(not x['identity_errors'] for x in o['rows']);assert o['rows'][0]['config']==c
    assert o==optimize(c,n)

@pytest.mark.parametrize('n',[car,survey])
def test_service(n):
    r={'config':{'days':70,'seed':42},'deliveries':[{'id':str(i),'order':'O'+str(i),'delivered_t':i} for i in range(1000)]}
    s=service(r,n);assert s==service(r,n) and not s['errors'] and s['purchases'];a=s['summary'];assert a['end_spares']==a['opening_spares']+a['received_spares']-a['issued_spares'];assert a['closed']<=a['opened'];assert a['repaired_returned']+a['retired']==a['closed']
    for slot in [1,2]:
        cases=sorted([x for x in s['cases'] if x.get('bay')==slot],key=lambda x:x['repair_start']);assert all(x['repair_end']<=y['repair_start'] for x,y in zip(cases,cases[1:]))
