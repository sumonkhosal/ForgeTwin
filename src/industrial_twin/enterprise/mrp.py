"""Revision-bound time-phased planning and finite workstation-position proposals.
Independent scenario plan; never modifies executed orders or sends commercial orders.
"""
from collections import Counter, defaultdict
import heapq
import math
from .plm import digest
from .industry_catalog import duration as scenario_duration
from .operations import maintenance_windows

DAY = 1440
PROMISE_DAYS = 7


def build(report, network, plm, opening):
    c = report['config']; rev = plm['revision']; d = rev['definition']
    # The released virtual definition is the planning graph; store identity is retained.
    rules = {}
    for op in d['routing']:
        if op['stage'] == 'Q30' or op['output_buffer'] in ('rework','repaired'):
            continue  # nominal first-pass production, not quality recovery
        b = op['output_buffer']; st = network.STAGES[op['stage']]
        duration = scenario_duration(c,st)
        handling = 0 if b in network.TERMINAL else c.get('carrier_policy',{}).get(op['plant'],{}).get('move_min',6 if op['plant'] in ('assembly','body','paint') else 4)
        rules[b] = dict(kind='Make', ref=op['stage'], lead=duration+handling,
                        duration=duration, handling=handling, inputs={x['buffer']:x['qty'] for x in op['inputs']})
    for r in network.ROUTES.values():
        rules[r['destination']] = dict(kind='Transfer',ref=r['id'],lead=max(1,round(r['lead_min']*c['route_multiplier'].get(r['id'],1))),inputs={r['source']:1})
    for b,s in network.SUPPLIERS.items():
        rules[b] = dict(kind='Buy',ref=s['supplier'],lead=round(s['lead_h']*60),inputs={})
    # Traverse all terminal branches before netting shared upstream requirements.
    visited=set(); visiting=set(); post=[]
    def visit(b):
        if b in visiting: raise ValueError('Planning graph cycle')
        if b in visited:return
        if b not in rules:raise ValueError('Missing planning source: '+b)
        visiting.add(b)
        for k in rules[b]['inputs']:visit(k)
        visiting.remove(b);visited.add(b);post.append(b)
    for b in sorted(network.TERMINAL):visit(b)
    req=defaultdict(Counter)
    for order in report['customer_orders']:
        # Order channel identifies the destination. This scenario calendar is known
        # upfront; it is not a prediction or a historical as-of stock forecast.
        b='delivered_eu' if order['channel']=='EU' else 'delivered_ex'
        req[b][order['t']+PROMISE_DAYS*DAY]+=1
    rows=[]; orders=[]; errors=[]
    for b in reversed(post):
        rule=rules[b]; stock=opening.get(b,0)
        for due,gross in sorted(req[b].items()):
            # Opening inventory exists at minute zero, not at negative times.
            used=min(stock,gross) if due>=0 else 0; stock-=used
            net=gross-used; release=due-rule['lead']; part=d['buffer_to_part'][b]
            row=dict(part=part,buffer=b,plant=network.BUFFERS[b]['plant'],due=due,gross=gross,opening_used=used,net=net,opening_remaining=stock,kind=rule['kind'],ref=rule['ref'],release=release if net else None)
            rows.append(row)
            if not net:continue
            order=dict(id=f"PLAN-{len(orders)+1:06d}",part=part,buffer=b,plant=row['plant'],kind=rule['kind'],ref=rule['ref'],qty=net,release=release,due=due,pre_horizon=release<0,revision=rev['revision'])
            if rule['kind']=='Buy':order['estimated_eur']=round(net*network.SUPPLIERS[b]['cost_eur'],2)
            if rule['kind']=='Make':order['stage']=rule['ref'];order['duration_min']=rule['duration'];order['handling_min']=rule['handling']
            orders.append(order)
            for k,q in rule['inputs'].items():req[k][release]+=q*net
    # Deterministic independent reconciliation, including explosion at transfers.
    actual=Counter()
    expected=Counter()
    for order in report['customer_orders']:
        b='delivered_eu' if order['channel']=='EU' else 'delivered_ex';expected[b,order['t']+PROMISE_DAYS*DAY]+=1
    for o in orders:
        for b,q in rules[o['buffer']]['inputs'].items():expected[b,o['release']]+=q*o['qty']
    for x in rows:
        actual[x['buffer'],x['due']]+=x['gross']
        if x['gross']!=x['opening_used']+x['net'] or x['opening_remaining']<0:errors.append('Netting mismatch: '+x['buffer'])
    if actual!=expected:errors.append('Dependent requirement mismatch')
    sched=capacity(orders,c,network)
    summary={'customer_demand':len(report['customer_orders']),'proposals':len(orders),'purchase_qty':sum(o['qty'] for o in orders if o['kind']=='Buy'),'purchase_eur':sum(o.get('estimated_eur',0) for o in orders),'pre_horizon_proposals':sum(o['pre_horizon'] for o in orders),'pre_horizon_qty':sum(o['qty'] for o in orders if o['pre_horizon']),'make_late_qty':sum(o['late_qty'] for o in sched['orders']),'make_unscheduled_qty':sum(o['unscheduled_qty'] for o in sched['orders'])}
    result={'schema':'ft-mrp-1','run_binding':plm['run_binding'],'definition_sha256':rev['sha256'],'promise_days':PROMISE_DAYS,'requirements':rows,'orders':orders,'capacity':sched,'summary':summary,'errors':errors+sched['errors'],'limitations':['Scenario demand is known upfront; due date is order creation + 7 calendar days (assumed). The plan includes demand beyond the execution horizon.','Opening inventory only; no actual future PO receipts, safety stock, quality losses or reorder-point orders are included. Negative dates flag infeasible pre-horizon requirements.','Lot-for-lot nominal supply; fixed supplier and transfer lead offsets, no supplier queue, route dispatch or transport capacity.','Position schedule respects machine shifts and outages but not shared workers, material availability, buffer space or inter-stage precedence after rescheduling. It is not a feasible end-to-end dispatch schedule.','Make and transfer proposals remain advisory. Optional MRP procurement releases buy proposals through the existing discrete-event engine.']}
    result['plan_sha256']=digest(result);return result


def capacity(orders,c,network):
    """Earliest available individual position, nonpreemptive, with a bounded horizon."""
    windows=defaultdict(list)
    # Extend recurring outages across the planning due date horizon.
    max_due=max((o['due'] for o in orders),default=0)
    horizon=max(c['days']*DAY,max_due)+30*DAY
    extended={**c,'days':math.ceil(horizon/DAY)}
    for w in maintenance_windows(extended):windows[w['stage']].append((w['start'],w['end']))
    for v in windows.values():v.sort()
    schedules=[]; stats=[]; errors=[]
    grouped=defaultdict(list)
    for o in orders:
        if o['kind']=='Make':grouped[o['stage']].append(o)
    for stage, proposals in sorted(grouped.items()):
        st=network.STAGES[stage]; slots=[(0,i) for i in range(st['machines'])];heapq.heapify(slots)
        continuous=st['kind']=='oven' or c['shift_hours']==24
        shift_end=min(DAY,360+c['shift_hours']*60)
        def find(t,duration):
            if not continuous and duration>shift_end-360:return None
            while t+duration<=horizon:
                if not continuous:
                    base=t//DAY*DAY;t=max(t,base+360)
                    if t+duration>base+shift_end:t=base+DAY+360;continue
                collision=next((b for a,b in windows[stage] if t<b and t+duration>a),None)
                if collision is None:return t
                t=collision
            return None
        position_end=Counter(); busy=late=unscheduled=0
        for o in sorted(proposals,key=lambda x:(x['release'],x['due'],x['id'])):
            first=None; last=None; late_qty=0; un=0; counts=Counter(); allocations=[]
            for _ in range(o['qty']):
                free,slot=heapq.heappop(slots);start=find(max(free,0,o['release']),o['duration_min'])
                if start is None:
                    heapq.heappush(slots,(free,slot));un+=1;continue
                end=start+o['duration_min'];heapq.heappush(slots,(end,slot))
                if start<position_end[slot] or any(start<b and end>a for a,b in windows[stage]):errors.append('Position overlap: '+stage)
                position_end[slot]=end;busy+=o['duration_min'];counts[slot+1]+=1
                first=start if first is None else min(first,start);last=end if last is None else max(last,end)
                ready=end+o['handling_min'];late_qty+=int(ready>o['due'])
                allocations.append({'position':slot+1,'start':start,'end':end})
            late+=late_qty;unscheduled+=un
            schedules.append({**o,'first_start':first,'last_finish':last,'late_qty':late_qty,'unscheduled_qty':un,'position_counts':dict(counts),'allocations':allocations})
        stats.append({'stage':stage,'positions':st['machines'],'requested_qty':sum(o['qty'] for o in proposals),'busy_minutes':busy,'late_qty':late,'unscheduled_qty':unscheduled,'last_finish':max(position_end.values(),default=0)})
    return {'orders':schedules,'stages':stats,'errors':errors,'schedule_limit_min':horizon}
