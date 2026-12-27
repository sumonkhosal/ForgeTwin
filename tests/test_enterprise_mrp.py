from collections import Counter
from industrial_twin import multiplant_v065 as car,uav_network_v068 as survey
from industrial_twin.enterprise_mrp import build,capacity,DAY
from industrial_twin.enterprise_plm import build as plm_build,digest,make_revision
import pytest

@pytest.mark.parametrize('n',[car,survey])
def test_mrp(n):
    c=n.validate();c['days']=3;c['demand_schedule']={'1':2};r=n.simulate(c)
    opening=Counter(x['sku'] for x in r['tokens'].values() if x['source']=='opening stock')
    p=plm_build(r,n);m=build(r,n,p,opening)
    assert not m['errors'] and m['run_binding']==p['run_binding']
    assert m['plan_sha256']==digest({k:v for k,v in m.items() if k!='plan_sha256'})
    assert m==build(r,n,p,opening)
    assert sum(x['gross'] for x in m['requirements'] if x['buffer'] in n.TERMINAL)==len(r['customer_orders'])
    assert sum(x['net'] for x in m['requirements'])==sum(x['qty'] for x in m['orders'])
    for b in opening:assert sum(x['opening_used'] for x in m['requirements'] if x['buffer']==b)<=opening[b]
    assert build(r,n,p,{})['summary']['purchase_qty']>=m['summary']['purchase_qty']
    for x in m['orders']:
        assert x['pre_horizon']==(x['release']<0) and x['release']<x['due']
        assert x['part']==p['revision']['definition']['buffer_to_part'][x['buffer']]
    slots={}
    for o in m['capacity']['orders']:
        assert len(o['allocations'])+o['unscheduled_qty']==o['qty']
        assert o['late_qty']==sum(a['end']+o['handling_min']>o['due'] for a in o['allocations'])
        for a in o['allocations']:
            assert a['start']>=max(0,o['release']) and a['end']-a['start']==o['duration_min']
            if n.STAGES[o['stage']]['kind']!='oven' and c['shift_hours']!=24:
                assert a['start']%DAY>=360 and a['end']-a['start']//DAY*DAY<=min(DAY,360+c['shift_hours']*60)
            slots.setdefault((o['stage'],a['position']),[]).append((a['start'],a['end']))
    for a in slots.values():
        a.sort();assert all(x[1]<=y[0] for x,y in zip(a,a[1:]))
    rev=make_revision(n,2,p['revision']['sha256'],{next(iter(p['revision']['definition']['items'])):'New label'},'Test')
    other=build(r,n,plm_build(r,n,rev),opening)
    assert m['plan_sha256']!=other['plan_sha256'] and m['summary']==other['summary']

def test_zero():
    c=car.validate();c.update(days=1,demand_per_day=0);r=car.simulate(c);m=build(r,car,plm_build(r,car),{})
    assert not m['orders'] and not m['requirements'] and not m['errors']

def test_outage():
    c=car.validate();c.update(days=1,shift_hours=8,outages=[{'stage':'E10','start_h':6,'duration_h':3}]);o={'id':'P','kind':'Make','stage':'E10','release':360,'due':500,'qty':4,'duration_min':24,'handling_min':4}
    m=capacity([o],c,car)['orders'][0];assert m['first_start']>=540 and m['late_qty']==4
    assert capacity([{**o,'duration_min':481}],c,car)['orders'][0]['unscheduled_qty']==4
