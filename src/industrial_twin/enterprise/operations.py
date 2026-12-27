"""Generic commercial order fulfilment and accounting studies, simulation only.
Supplier operations are abstract service slots, not physical fabrication routings.
"""
from collections import defaultdict, Counter
import math


def validate_policy(policy, suppliers):
    if not isinstance(policy, dict) or set(policy)-set(suppliers):
        raise ValueError('Unknown supplier policy material')
    for p in policy.values():
        if not isinstance(p,dict) or set(p)!={'daily_capacity','slots','hold_days'}:
            raise ValueError('Supplier policy requires daily_capacity, slots and hold_days')
        for k,lo,hi in [('daily_capacity',1,500),('slots',1,8),('hold_days',0,60)]:
            if type(p[k]) is not int or not lo<=p[k]<=hi:raise ValueError('Invalid supplier '+k)
    return policy


def validate_calendar(config, stages, demand_max):
    if 'upstream_policy' in config:
        from .upstream_supply import validate
        validate(config['upstream_policy'])
    if 'upstream_transport_policy' in config:
        if 'upstream_policy' not in config:raise ValueError('Upstream transport requires shared upstream pools')
        from .upstream_transport import validate as validate_transport
        validate_transport(config['upstream_transport_policy'])
    policies=config.get('maintenance_policy',{})
    if not isinstance(policies,dict) or set(policies)-set(stages):raise ValueError('Unknown maintenance stage')
    for p in policies.values():
        if not isinstance(p,dict) or set(p)!={'interval_days','duration_h','first_day'}:raise ValueError('Invalid maintenance policy fields')
        for k,lo,hi in [('interval_days',1,84),('duration_h',1,24),('first_day',0,83)]:
            if type(p[k]) is not int or not lo<=p[k]<=hi:raise ValueError('Invalid maintenance '+k)
    changes=config.get('demand_schedule',{})
    if not isinstance(changes,dict):raise ValueError('Invalid demand schedule')
    for d,n in changes.items():
        if type(d) is not str or not d.isascii() or not d.isdigit() or str(int(d))!=d or not 0<=int(d)<84 or type(n) is not int or not 0<=n<=demand_max:raise ValueError('Invalid demand override')


def demand_at(config,day):
    return config.get('demand_schedule',{}).get(str(day),config['demand_per_day'])


def maintenance_windows(config):
    for p in config['outages']:
        yield {'stage':p['stage'],'start':round(p['start_h']*60),'end':round((p['start_h']+p['duration_h'])*60),'kind':'Declared outage'}
    for stage,p in sorted(config.get('maintenance_policy',{}).items()):
        for day in range(p['first_day'],config['days'],p['interval_days']):
            yield {'stage':stage,'start':day*1440,'end':day*1440+p['duration_h']*60,'kind':'Recurring preventive maintenance (assumed)'}

def schedule(sim, key, supplier, qty):
    """Nonpreemptive commercial fulfillment, per-material parallel lanes.
    Baseline remains original fixed lead when no policy is set. Hold is a per-order
    administrative delay, not a fabrication operation or breakdown distribution.
    """
    from .upstream_supply import advance
    ready,chain=advance(sim,key,qty,sim.t)
    extra={'upstream_lot':chain} if chain else {}
    p=sim.c.get('supplier_policy',{}).get(key)
    if p is None:return {'arrival':ready+round(supplier['lead_h']*60),'fulfilment_mode':'multi-tier lot flow' if chain else 'fixed lead',**extra}
    if not hasattr(sim,'supplier_lanes'):sim.supplier_lanes={}
    free=sim.supplier_lanes.setdefault(key,[0]*p['slots'])
    lane=min(range(len(free)),key=lambda i:(free[i],i))
    released=ready+p['hold_days']*1440
    start=max(released,free[lane]); finish=start+math.ceil(qty*1440/p['daily_capacity']);free[lane]=finish
    arrival=finish+round(supplier['lead_h']*60)
    return {'arrival':arrival,'fulfilment_mode':'finite commercial fulfilment','supplier_lane':lane+1,'supplier_start':start,'supplier_finish':finish,'supplier_release':released,'queue_min':start-released,'transit_min':arrival-finish,**extra}


def planning(report, network):
    """Daily nominal purchasing projection, at each observed daily stock snapshot.
    Excludes hypothetical orders from executed simulation. Forecast consumes only
    nominal demand; outstanding real POs may add stock on due dates.
    """
    c=report['config']; bom=network.nominal_bom(); req=bom.get('purchased_kits_per_unit',bom.get('purchased_kits_per_car',{})); out=[]
    for snap in report['snapshots']:
        t=snap['t']
        if t%1440 or t>=c['days']*1440:continue
        for sku,s in network.SUPPLIERS.items():
            rate=demand_at(c,t//1440)*req.get(sku,0); balance=snap['stock'][sku]; first=None; projected=balance; receipts=Counter()
            for p in report['purchases']:
                if p['buffer']==sku and p['ordered']<=t<p['arrival']:receipts[math.ceil((p['arrival']-t)/1440)]+=p['qty']
            horizon=min(14,c['days']-t//1440)
            for d in range(1,horizon+1):
                projected+=receipts[d]-demand_at(c,t//1440+d-1)*req.get(sku,0)
                if projected<0 and first is None:first=t+d*1440
            out.append({'as_of':t,'material':sku,'daily_nominal_demand':rate,'opening_on_hand':balance,'scheduled_receipts':sum(q for d,q in receipts.items() if d<=horizon),'horizon_days':horizon,'projected_balance':projected,'first_shortage':first,'uncovered_at_horizon':max(0,-projected),'nominal_release_by':None if first is None else first-round(s['lead_h']*60)})
    return out


def cost_trace(report, network):
    """Trace purchased input value and active processing plus allocated dispatch cost.
    A token is consumed at most once; transport costs attach to the existing token.
    No overhead, scrap absorption, purchase commitment or lifecycle costs.
    """
    c=report['config']; values={}; shipments=defaultdict(float); jobs={j['output']:j for j in report['jobs'] if j.get('output')}
    for s in report['shipments']:
        if s['qty'] and s['status']=='arrived':
            amount=network.ROUTES[s['route']]['cost_eur']/s['qty']
            for token in s['tokens']:shipments[token]+=amount
    for token,part in sorted(report['tokens'].items(),key=lambda kv:int(kv[0].split('-')[-1])):
        parents=part['parents']; material=labor=energy=transport=0.
        if not parents:material=network.SUPPLIERS[part['sku']]['cost_eur']
        else:
            for parent in parents:
                m,l,e,tr=values[parent];material+=m;labor+=l;energy+=e;transport+=tr
            j=jobs[token];st=network.STAGES[j['stage']];h=(j['end']-j['start'])/60
            labor+=h*st['workers']*c['labor_eur_hour'];energy+=h*st['kw']*c['electricity_eur_kwh']
        values[token]=(material,labor,energy,transport+shipments[token])
    out=[]
    for d in report['deliveries']:
        x=values[d['id']];out.append({'unit':d['id'],'order':d['order'],'delivered_t':d['delivered_t'],'material_eur':round(x[0],2),'labor_eur':round(x[1],2),'energy_eur':round(x[2],2),'transport_eur':round(x[3],2),'direct_eur':round(sum(x),2)})
    return out


def build(report,network):
    fulfillment=[{'po':f"PO-{p['id']:05d}",**p} for p in report['purchases']]
    # Audit intervals by material/lane, including scheduled orders beyond run horizon.
    lanes=defaultdict(list);errors=[]
    for p in fulfillment:
        if p.get('fulfilment_mode')!='finite commercial fulfilment':continue
        if not p['ordered']<=p['supplier_release']<=p['supplier_start']<p['supplier_finish']<=p['arrival']:errors.append(p['po'])
        lanes[(p['buffer'],p['supplier_lane'])].append(p)
    for records in lanes.values():
        prev=0
        for p in sorted(records,key=lambda p:p['supplier_start']):
            if p['supplier_start']<prev:errors.append(p['po'])
            prev=p['supplier_finish']
    maintenance=list(maintenance_windows(report['config']))
    from .upstream_supply import report as upstream_report
    upstream=upstream_report(report['purchases'],report['config'])
    from .capacity import resource_report
    return {'capacity_diagnostics':resource_report(report,network),'fulfilment':fulfillment,'planning':planning(report,network),'unit_costs':cost_trace(report,network),'maintenance':maintenance,'supplier_schedule_errors':errors,'upstream':upstream}
