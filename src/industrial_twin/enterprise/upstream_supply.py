"""Shared upstream commercial lot-flow model; not fabrication, OEM data or aircraft design.

Three shared, nonpreemptive service pools allocate/forward a whole abstract lot.
Each lot retains its identity and quantity, and its predicted arrival drives the
existing event engine's actual purchase receipt. No physical conversion or mass
balance is assumed. All times are integer simulation minutes.
"""
from collections import defaultdict
import math
from . import upstream_transport as transport

POOLS = ('source_allocation', 'consolidation', 'dispatch_release')
LABELS = {'source_allocation':'Tier 3 / source allocation',
          'consolidation':'Tier 2 / consolidation',
          'dispatch_release':'Tier 1 / dispatch release'}
DEFAULT_POLICY = {p: {'daily_capacity': 1000, 'slots': 2} for p in POOLS}


def validate(policy):
    if not isinstance(policy, dict) or set(policy) != set(POOLS):
        raise ValueError('Upstream policy requires all three commercial pools')
    for v in policy.values():
        if not isinstance(v, dict) or set(v) != {'daily_capacity','slots'}:
            raise ValueError('Invalid upstream pool fields')
        if type(v['daily_capacity']) is not int or not 1 <= v['daily_capacity'] <= 10000:
            raise ValueError('Upstream daily capacity must be 1–10000')
        if type(v['slots']) is not int or not 1 <= v['slots'] <= 8:
            raise ValueError('Upstream slots must be 1–8')
    return policy


def advance(sim, key, qty, ready):
    policy = sim.c.get('upstream_policy')
    if policy is None:
        return ready, []
    states = getattr(sim, 'upstream_lanes', None)
    if states is None:
        states = sim.upstream_lanes = {p:[0]*policy[p]['slots'] for p in POOLS}
    rows = []
    for index, pool in enumerate(POOLS):
        free = states[pool]
        lane = min(range(len(free)), key=lambda i:(max(free[i],ready),i))
        start = max(ready,free[lane])
        finish = start + math.ceil(qty*1440/policy[pool]['daily_capacity'])
        free[lane] = finish
        rows.append({'pool':pool,'material':key,'qty':qty,'lane':lane+1,
                     'ready':ready,'start':start,'finish':finish,'queue_min':start-ready})
        ready = finish
        if index < len(transport.ROUTES) and sim.c.get("upstream_transport_policy"):
            ready, loads = transport.dispatch(sim, transport.ROUTES[index], qty, finish)
            rows[-1]["transport"] = loads
    return ready, rows


def report(purchases, config):
    policy = config.get('upstream_policy')
    end = config['days']*1440
    records=[]; errors=[]; lanes=defaultdict(list)
    transport_policy=config.get("upstream_transport_policy",{}); loads=[]
    for p in purchases:
        chain=p.get('upstream_lot',[]); ref=f"PO-{p['id']:05d}"
        if not policy:
            if chain: errors.append(ref+' unexpected upstream chain')
            continue
        if [x.get('pool') for x in chain] != list(POOLS):
            errors.append(ref+' pool sequence'); continue
        ready=p['ordered']
        for index,row in enumerate(chain):
            pool=row['pool']; params=policy[pool]
            if (row['ready']!=ready or row['start']<ready or row['queue_min']!=row['start']-ready
                or row['finish']-row['start']!=math.ceil(p['qty']*1440/params['daily_capacity'])
                or not 1<=row['lane']<=params['slots'] or row['qty']!=p['qty'] or row['material']!=p['buffer']):
                errors.append(ref+' invalid '+pool)
            ready=row['finish']
            record={**row,'ref':ref,'lot':f"LOT-{p['id']:05d}", 'label':LABELS[pool]}
            records.append(record);lanes[(pool,row['lane'])].append(record)
            if transport_policy and index<len(transport.ROUTES):
                route=transport.ROUTES[index]
                ready, errs=transport.audit_leg(row.get('transport'),route,p['qty'],ready,transport_policy[route])
                errors.extend(ref+' '+e for e in errs)
                if not errs:
                    loads.extend({**x,'ref':ref,'lot':record['lot'],'material':p['buffer']} for x in row['transport'])
            elif row.get('transport'):
                errors.append(ref+' unexpected transport')
        if p['arrival']<ready or p.get('supplier_release',ready)<ready:
            errors.append(ref+' premature receiving or supplier release')
    for k, rows in lanes.items():
        prev=0
        for row in sorted(rows,key=lambda x:x['start']):
            if row['start']<prev: errors.append(row['ref']+' lane overlap')
            prev=row['finish']
    metrics=[]
    if policy:
        for pool in POOLS:
            rows=[r for r in records if r['pool']==pool]
            busy=sum(max(0,min(end,r['finish'])-r['start']) for r in rows)
            completed=sum(r['qty'] for r in rows if r['finish']<=end)
            queued=sum(r['qty'] for r in rows if r['ready']<=end<r['start'])
            active=sum(r['qty'] for r in rows if r['start']<=end<r['finish'])
            metrics.append({'pool':pool,'label':LABELS[pool], 'slots':policy[pool]['slots'],
                'busy_min':busy,'occupancy_pct':100*busy/(end*policy[pool]['slots']),
                'completed_qty':completed,'queued_qty':queued,'active_qty':active})
    fleet_metrics,fleet_errors=transport.metrics(loads,transport_policy,end)
    errors.extend(fleet_errors)
    return {'transport':{'enabled':bool(transport_policy),'loads':loads,'metrics':fleet_metrics},'enabled':bool(policy),'records':records,'metrics':metrics,'errors':errors,
            'scope':'Commercial lot allocation and forwarding only. Opening stock external; no physical supplier fabrication or verified OEM data.'}
