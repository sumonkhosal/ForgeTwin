"""Generic commercial transport between abstract supply service hubs.

A lot may be split into vehicle loads. Each vehicle is unavailable until its
round trip ends. All loads must arrive before the next service pool can start.
No physical production recipe, route geography or actual carrier data is used.
"""
from collections import defaultdict

ROUTES = ('source_to_consolidation', 'consolidation_to_dispatch')
DEFAULT = {r: {'fleet': 3, 'load_capacity': 60, 'transit_min': 180} for r in ROUTES}


def validate(policy):
    if not isinstance(policy, dict) or set(policy) != set(ROUTES):
        raise ValueError('Upstream transport requires both routes')
    for r, p in policy.items():
        if not isinstance(p, dict) or set(p) != {'fleet','load_capacity','transit_min'}:
            raise ValueError('Invalid upstream transport route fields')
        for key, lo, hi in [('fleet',1,16), ('load_capacity',1,500), ('transit_min',1,2880)]:
            if type(p[key]) is not int or not lo <= p[key] <= hi:
                raise ValueError(f'Invalid upstream transport {r}: {key}')
    return policy


def dispatch(sim, route, qty, ready):
    policy = sim.c.get('upstream_transport_policy')
    if not policy:
        return ready, []
    p = policy[route]
    if not hasattr(sim, 'upstream_fleet'):
        sim.upstream_fleet = {r:[0]*policy[r]['fleet'] for r in ROUTES}
    fleet = sim.upstream_fleet[route]
    loads = []
    remaining = qty
    while remaining:
        n = min(remaining, p['load_capacity'])
        i = min(range(len(fleet)), key=lambda i:(max(ready,fleet[i]),i))
        departure = max(ready, fleet[i]); arrival = departure + p['transit_min']
        returned = arrival + p['transit_min']; fleet[i] = returned
        loads.append({'route':route,'vehicle':i+1,'qty':n,'ready':ready,
                      'departure':departure,'arrival':arrival,'return':returned})
        remaining -= n
    return max(x['arrival'] for x in loads), loads


def audit_leg(loads, route, qty, ready, p):
    """Validate independently from the scheduler; fail on missing or altered records."""
    errors=[]
    if not isinstance(loads,list) or not loads:
        return ready, ['missing loads']
    required={'route','vehicle','qty','ready','departure','arrival','return'}
    valid=[]
    for x in loads:
        if not isinstance(x,dict) or set(x)!=required or any(type(x[k]) is not int for k in required-{'route'}):
            errors.append('invalid load fields');continue
        valid.append(x)
        if (x['route']!=route or x['ready']!=ready or x['departure']<ready or
            not 1<=x['qty']<=p['load_capacity'] or not 1<=x['vehicle']<=p['fleet'] or
            x['arrival']!=x['departure']+p['transit_min'] or x['return']!=x['arrival']+p['transit_min']):
            errors.append('invalid load timing/capacity')
    if sum(x['qty'] for x in valid)!=qty:errors.append('load quantity mismatch')
    return max((x['arrival'] for x in valid),default=ready),errors


def metrics(records, policy, end):
    output=[]; errors=[]; by_vehicle=defaultdict(list)
    for x in records:by_vehicle[(x['route'],x['vehicle'])].append(x)
    for (r,v), rows in by_vehicle.items():
        prev=0
        for x in sorted(rows,key=lambda a:a['departure']):
            if x['departure']<prev:errors.append(f"{x['ref']} {r} vehicle {v} overlap")
            prev=max(prev,x['return'])
    for route,p in policy.items():
        rows=[x for x in records if x['route']==route]
        busy=sum(max(0,min(end,x['return'])-x['departure']) for x in rows)
        output.append({'route':route,**p,'calendar_occupancy_pct':100*busy/(max(1,end)*p['fleet']),
            'arrived_qty':sum(x['qty'] for x in rows if x['arrival']<=end),
            'in_transit_qty':sum(x['qty'] for x in rows if x['departure']<=end<x['arrival']),
            'queued_qty':sum(x['qty'] for x in rows if x['ready']<=end<x['departure'])})
    return output,errors
