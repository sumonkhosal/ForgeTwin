import pytest
from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey, industry_v120 as i
from industrial_twin.enterprise_v100 import build

@pytest.mark.parametrize('n',[car,survey])
def test_default_compatibility(n):
    c=n.validate();c['days']=8
    r=n.simulate(c);e=build(r,n)
    assert not e['industry120']['enabled'] and not e['industry120']['errors']
    assert not e['acceptance']['errors']
    assert all('industry_gate' not in j for j in r['jobs'])
    assert len(e['industry120']['trace'])==r['summary']['delivered']

@pytest.mark.parametrize('n',[car,survey])
@pytest.mark.parametrize('planned',[False,True])
def test_profile(n,planned):
    c=n.validate();c['days']=8;c['industry_policy']=i.profile(n.SCHEMA)
    c['mrp_execution']=planned;c['production_execution']=planned
    r=n.simulate(c);e=build(r,n);a=e['industry120']
    assert a['enabled'] and not a['errors']
    assert not e['acceptance']['errors'] and not e['lifecycle']['errors'] and not e['mrp']['errors']
    assert not e['audit']['material_discrepancies']
    assert any(g['completed'] for g in a['gates'])
    assert all(j['end']-j['start']==i.duration(c,n.STAGES[j['stage']]) for j in r['jobs'])
    assert all(x['kit_match'] for x in a['trace'])

@pytest.mark.parametrize('n',[car,survey])
def test_forced_rejection(n):
    c=n.validate();c['days']=3;g=next(iter(i.profile(n.SCHEMA)['gates']));c['industry_policy']={'gates':{g:{'extra_min':7,'reject_pct':100}},'routes':{}}
    r=n.simulate(c);e=build(r,n);done=[j for j in r['jobs'] if j['stage']==g and j['status']!='active']
    assert done and all(j['status']=='scrap' and j['output'] is None for j in done)
    assert not e['industry120']['errors'] and not e['acceptance']['errors']

@pytest.mark.parametrize('n',[car,survey])
def test_bad_policy(n):
    c=n.validate();c['industry_policy']=i.profile(n.SCHEMA);k=next(iter(c['industry_policy']['gates']));c['industry_policy']['gates'][k]['reject_pct']=101
    with pytest.raises(ValueError):n.validate(c)

@pytest.mark.parametrize('n',[car,survey])
def test_hold(n):
    from types import SimpleNamespace
    from collections import deque,Counter
    c=n.validate();p=i.profile(n.SCHEMA);c['industry_policy']=p;k=next(iter(p['routes']));src=n.ROUTES[k]['source']
    sim=SimpleNamespace(c=c,t=1,tokens={'a':{'t':0}},inv={src:deque(['a'])},route_metrics={k:Counter()})
    assert i.hold(sim,k,1,src);assert sim.route_metrics[k]['consolidation_holds']==1
    sim.t=p['routes'][k]['max_wait_min'];assert not i.hold(sim,k,1,src)
    sim.t=1;assert not i.hold(sim,k,p['routes'][k]['min_batch'],src)
