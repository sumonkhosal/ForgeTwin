"""Release workspaces over real simulation evidence, not physical plant certification."""
from copy import deepcopy
from statistics import mean, stdev
import math
from .plm import digest
from .lifecycle import carrier
from .industry_catalog import duration as scenario_duration


def build(report,n,enterprise):
    c=report['config']; end=c['days']*1440; assumptions=[]; issues=[]
    # Deterministic virtual storage lanes. One modeled kit position per cell;
    # coordinate units are logical cells, not metres or verified floor space.
    zones=[];paths=[]; routing=[]; equipment=[]; workforce=[]; energy=[]
    for plant in n.PLANTS:
        stores=sorted(b for b in report['capacities'] if n.BUFFERS[b]['plant']==plant)
        for i,b in enumerate(stores):
            cap=report['capacities'][b];last=report['snapshots'][-1];stock=last['stock'][b];res=last['reserved'].get(b,0)
            zones.append({'plant':plant,'buffer':b,'lane':i+1,'columns':10,'rows':(cap+9)//10,'positions':cap,'stock':stock,'reserved':res,'free':cap-stock-res})
            if stock+res>cap:issues.append('Storage lane overcommit '+b)
        # A single virtual aisle links store access nodes. Path length is an abstract index.
        for i,b in enumerate(stores):paths.append({'plant':plant,'buffer':b,'dock_node':0,'store_node':i+1,'logical_edges':i+1})
        workers=max(1,int(n.PLANTS[plant][2]*c['labor_multiplier'])); samples=[s['staff'].get(plant,0) for s in report['snapshots']]
        busy=sum(m.get('staff_min',0) for m in report['stage_metrics'] if m['plant']==plant)
        workforce.append({'plant':plant,'pool':workers,'peak_sample':max(samples),'busy_hours':round(busy/60,2),'calendar_utilization_pct':round(100*busy/(workers*end),2),'qualification':'Generic pool only; no individual certification'})
        if max(samples)>workers:issues.append('Staff overcommit '+plant)
    stage_metrics={m['id']:m for m in report['stage_metrics']}
    for op in enterprise['plm']['revision']['definition']['routing']:
        k=op['stage'];st=n.STAGES[k];m=stage_metrics[k];hours=m.get('busy_machine_min',0)/60
        routing.append({'stage':k,'plant':st['plant'],'process':op['operation'],'inputs':', '.join(x['part']+' × '+str(x['qty']) for x in op['inputs']),'output':op['output'],'equipment_class':st['kind'],'nominal_minutes':st['minutes'],'scenario_minutes':scenario_duration(c,st),'revision':enterprise['plm']['revision']['revision']})
        for slot in range(st['machines']):equipment.append({'asset':f'{k}-{slot+1:02d}','stage':k,'plant':st['plant'],'class':st['kind'],'position':slot,'status':'Virtual installed position','qualification':'No OEM/tool qualification'})
        energy.append({'stage':k,'plant':st['plant'],'active_hours':round(hours,3),'energy_kwh':round(m.get('energy_kwh',0),3),'active_energy_eur':round(m.get('energy_kwh',0)*c['electricity_eur_kwh'],2)})
    # Rolling reviews use actual sampled state and actual order commitments, no lookahead.
    review=[]
    for snap in report['snapshots']:
        t=snap['t']
        if t%1440:continue
        overdue=sum(o['t']+enterprise['mrp']['promise_days']*1440<=t and o.get('delivered_t',end+1)>t for o in report['customer_orders'])
        empty=sum(snap['stock'][b]==0 for b in n.SUPPLIERS); blocked=sum(v=='blocked' for v in snap['reason'].values());starved=sum(v=='starved' for v in snap['reason'].values())
        review.append({'day':t//1440,'ordered':snap['orders'],'delivered':snap['delivered'],'backlog':snap['orders']-snap['delivered'],'overdue_open':overdue,'empty_purchased_stores':empty,'starved_stages':starved,'blocked_stages':blocked,'review':'Investigate shortage/capacity' if overdue or starved else 'Monitor'})
    # Separate investment sensitivity, with explicitly assumed commercial parameters.
    total=report['summary']['cost']['total_modeled_eur']; units=report['summary']['delivered']; finance=[]
    for price in (0,2500,5000,10000):
        revenue=units*price;finance.append({'assumed_price_eur':price,'delivered':units,'scenario_revenue_eur':revenue,'forward_commitments_eur':round(total,2),'difference_eur':round(revenue-total,2)})
    direct=sum(x['direct_eur'] for x in enterprise['operations']['unit_costs'])
    ec=enterprise['plm']['revision']; binding=digest({'definition':ec['sha256'],'configuration':c})
    changes=[{'parameter':k,'baseline':v,'scenario':c.get(k)} for k,v in n.DEFAULT.items() if c.get(k)!=v]+[{'parameter':k,'baseline':None,'scenario':v} for k,v in sorted(c.items()) if k not in n.DEFAULT]
    checks=[]
    for name,errors in [('Material ledger',enterprise['audit']['material_discrepancies']),('Material origin',enterprise['audit']['source_errors']),('Order linkage',enterprise['audit']['order_errors']),('Identity balance',enterprise['audit']['identity_errors']),('Independent event replay',enterprise['acceptance']['errors']),('Product revision',enterprise['plm']['checks']['errors']),('MRP',enterprise['mrp']['errors']),('Lifecycle execution',enterprise['lifecycle']['errors']),('Resource minutes',enterprise['operations']['capacity_diagnostics']['errors']),('Supplier capacity',enterprise['operations']['supplier_schedule_errors']),('Upstream',enterprise['operations']['upstream']['errors']),('Virtual storage and staffing',issues)]:checks.append({'check':name,'errors':len(errors),'result':'Pass' if not errors else 'Fail'})
    return {'schema':'ft-readiness-1','fingerprint':report['fingerprint'],'config_binding':binding,'changes':changes,'review':review,'zones':zones,'paths':paths,'routing':routing,'equipment':equipment,'workforce':workforce,'energy':energy,'finance':finance,'finance_summary':{'forward_commitments_eur':round(total,2),'traced_delivered_direct_eur':round(direct,2),'commitments_per_delivery_eur':round(total/units,2) if units else None,'energy_kwh':round(report['summary']['energy_kwh'],3)},'checks':checks,'errors':issues,'scope':'Logical storage lanes and process/equipment/staff registers; no physical rack geometry, verified OEMs, detailed EBOM, shop certifications, carbon factors, actual revenue, or audited financial statements. Daily review is diagnostic, not a full rolling MRP.'}


def uncertainty(config,n,seeds):
    if not isinstance(seeds,list) or not 2<=len(seeds)<=5 or any(type(x) is not int or not 0<=x<=2**31-1 for x in seeds) or len(set(seeds))!=len(seeds):raise ValueError('Provide 2–5 distinct integer seeds')
    c=n.validate(config); rows=[]
    for seed in seeds:
        for label,changes in [('Buy-only MRP',{'mrp_execution':True,'production_execution':False}),('Planned execution',{'mrp_execution':True,'production_execution':True})]:
            cfg=n.validate({**deepcopy(c),**changes,'seed':seed});r=n.simulate(cfg);s=r['summary'];rows.append({'seed':seed,'policy':label,'fingerprint':r['fingerprint'],'delivered':s['delivered'],'backlog':s['backlog'],'cost_eur':round(s['cost']['total_modeled_eur'],2),'energy_kwh':round(s['energy_kwh'],3),'identity_errors':s['identity_balance_errors']})
    groups=[]
    for label in ('Buy-only MRP','Planned execution'):
        group=[x for x in rows if x['policy']==label];vals=[x['delivered'] for x in group];groups.append({'policy':label,'mean_delivered':mean(vals),'sample_sd_delivered':round(stdev(vals),3),'min_delivered':min(vals),'max_delivered':max(vals),'mean_cost_eur':round(mean(x['cost_eur'] for x in group),2)})
    return {'rows':rows,'groups':groups,'scope':'Paired finite-seed DES experiment; not a confidence guarantee, global optimization or real-world forecast.'}


def investment(report, assumptions):
    """User-defined sensitivity, based on one run's forward cash commitments.
    These are gross extrapolations, not accounting profits, forecasts or LCA results.
    """
    limits={'price_eur':(0,1e8),'capex_eur':(0,1e12),'fixed_eur_per_period':(0,1e10),'grid_kg_co2e_per_kwh':(0,10),'periods_per_year':(0,366)}
    if not isinstance(assumptions,dict) or set(assumptions)!=set(limits):raise ValueError('Provide all five financial/environment assumptions')
    for k,(lo,hi) in limits.items():
        v=assumptions[k]
        if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi:raise ValueError('Invalid assumption: '+k)
    s=report['summary'];a=assumptions;cost=s['cost']['total_modeled_eur'];revenue=s['delivered']*a['price_eur'];net=revenue-cost-a['fixed_eur_per_period'];annual=net*a['periods_per_year'];emissions=s['energy_kwh']*a['grid_kg_co2e_per_kwh']
    return {'fingerprint':report['fingerprint'],'assumptions':a,'modeled_deliveries':s['delivered'],'period_scenario_revenue_eur':round(revenue,2),'period_forward_commitments_eur':round(cost,2),'period_cash_difference_eur':round(net,2),'annualized_cash_difference_eur':round(annual,2),'simple_payback_years':round(a['capex_eur']/annual,4) if annual>0 else None,'active_energy_kwh':round(s['energy_kwh'],4),'active_electricity_kg_co2e':round(emissions,4),'scope':'Sensitivity only. User-supplied price, investment, fixed cost, carbon factor and repetition rate. Forward commitments include opening stock and ordered material, not matching-period expense. No tax, depreciation, discounting, residual value, service cost, embodied carbon, transport emissions or idle facility utilities.'}
