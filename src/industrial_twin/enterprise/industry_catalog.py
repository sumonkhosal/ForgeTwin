"""Optional industry-specific simulation policies; illustrative, not process instructions."""
import math
from collections import Counter, defaultdict

# Gate names refer to existing simulated operations, not qualified industrial tests.
PROFILES = {
    'classic': {
        'gates': {'E10': ('Machined component inspection', 4, 1), 'G20': ('Gear-set inspection', 5, 1), 'P10': ('Panel inspection', 2, 1), 'B20': ('Body geometry review', 4, 1), 'T30': ('Coating release review', 5, 1)},
        'routes': {'EG': (12, 360), 'GG': (12, 480), 'AG': (12, 360)}},
    'survey': {
        'gates': {'E20': ('Electronics incoming acceptance', 15, 2), 'M20': ('Purchased subsystem acceptance', 20, 2), 'O20': ('Imaging module acceptance', 15, 2), 'C50': ('Environmental record review', 30, 1)},
        'routes': {'EG': (4, 1440), 'EE': (4, 1440), 'MM': (4, 1440), 'OO': (4, 1440)}}
}

def family(schema):
    return 'classic' if 'classic' in schema else 'survey'

def profile(schema):
    p=PROFILES[family(schema)]
    return {'gates': {k: {'extra_min': v[1], 'reject_pct': v[2]} for k,v in p['gates'].items()},
            'routes': {k: {'min_batch': v[0], 'max_wait_min': v[1]} for k,v in p['routes'].items()}}

def validate(c,n):
    if 'industry_policy' not in c:return
    p=c['industry_policy']; allowed=profile(n.SCHEMA)
    if not isinstance(p,dict) or set(p)!={'gates','routes'}:raise ValueError('Invalid industry policy fields')
    for key,fields in [('gates',{'extra_min','reject_pct'}),('routes',{'min_batch','max_wait_min'})]:
        d=p[key]
        if not isinstance(d,dict) or not set(d)<=set(allowed[key]):raise ValueError('Unsupported industry '+key)
        for k,v in d.items():
            if not isinstance(v,dict) or set(v)!=fields:raise ValueError('Invalid industry policy record')
            if key=='gates':
                if type(v['extra_min']) is not int or not 0<=v['extra_min']<=120 or type(v['reject_pct']) not in (float,int) or not 0<=v['reject_pct']<=100:raise ValueError('Invalid inspection duration or probability')
            elif type(v['min_batch']) is not int or not 1<=v['min_batch']<=n.ROUTES[k]['capacity'] or type(v['max_wait_min']) is not int or not 0<=v['max_wait_min']<=10080:raise ValueError('Invalid consolidation bounds')

def gate(c,stage):return c.get('industry_policy',{}).get('gates',{}).get(stage)

def duration(c,s):
    base=max(1,math.ceil(s['minutes']*c['cycle_multiplier'].get(s['id'],1)))
    return base+(gate(c,s['id']) or {}).get('extra_min',0)

def hold(sim,rid,qty,src):
    p=sim.c.get('industry_policy',{}).get('routes',{}).get(rid)
    if not p or not qty or qty>=p['min_batch']:return False
    # On these feeder routes the source tokens are newly created at a local operation.
    # Age includes local handling delay; test only at scheduled dispatch opportunities.
    age=sim.t-sim.tokens[sim.inv[src][0]]['t']
    if age>=p['max_wait_min']:return False
    sim.route_metrics[rid]['consolidation_holds']+=1
    return True

def build(report,n,enterprise):
    c=report['config']; p=PROFILES[family(n.SCHEMA)]; jobs=defaultdict(list); errors=[]
    for j in report['jobs']:jobs[j['stage']].append(j)
    operations=[]; gates=[]
    for k,s in n.STAGES.items():
        js=jobs[k];done=[j for j in js if j['status']!='active'];g=gate(c,k);scrap=sum(j['status']=='scrap' for j in done)
        operations.append({'stage':k,'plant':s['plant'],'operation':s['name'],'equipment':s['kind'],'inputs':', '.join(s['inputs']),'output':s['output'],'scenario_min':duration(c,s),'started':len(js),'completed':len(done),'scrap':scrap,'positions':s['machines']})
        if k not in p['gates']:continue
        for j in js:
            if j['end']-j['start']!=duration(c,s):errors.append('Duration mismatch: '+str(j['id']))
            if g is not None and j.get('industry_gate')!=g:errors.append('Gate binding mismatch: '+str(j['id']))
            if g is not None and j['status']!='active' and bool(j.get('rejected'))!=(j['status']=='scrap'):errors.append('Gate disposition mismatch: '+str(j['id']))
        gates.append({'stage':k,'gate':p['gates'][k][0],'enabled':g is not None,'extra_min':(g or {}).get('extra_min',0),'reject_pct':(g or {}).get('reject_pct',0),'completed':len(done),'rejected':scrap,'inspection_slot_hours':round(len(done)*(g or {}).get('extra_min',0)/60,2)})
    routes=[]
    for k,r in n.ROUTES.items():
        if k not in p['routes']:continue
        m=report['route_metrics'][k];q=c.get('industry_policy',{}).get('routes',{}).get(k,{})
        routes.append({'route':k,'source':r['source'],'destination':r['destination'],'min_batch':q.get('min_batch',1),'max_wait_min':q.get('max_wait_min',0),'dispatches':m.get('departures',0),'units':m.get('units_dispatched',0),'holds':m.get('consolidation_holds',0)})
    # For each delivered unit, independently traverse actual genealogy and extract kit counts.
    nominal=n.nominal_bom()['purchased_kits_per_car' if family(n.SCHEMA)=='classic' else 'purchased_kits_per_unit']; trace=[]; tokens=report['tokens']
    for d in report['deliveries']:
        seen=set();todo=[d['id']];kits=Counter();stages=Counter()
        while todo:
            tid=todo.pop()
            if tid in seen:continue
            seen.add(tid);v=tokens.get(tid)
            if v is None:errors.append('Missing trace identity '+tid);continue
            if v['source'] in n.STAGES:stages[v['source']]+=1
            if not v['parents'] and v['sku'] in n.SUPPLIERS:kits[v['sku']]+=1
            todo.extend(v['parents'])
        match=dict(kits)==nominal
        if not match:errors.append('Delivered kit genealogy mismatch: '+d['id'])
        trace.append({'delivery_id':d['id'],'order':d['order'],'kit_count':sum(kits.values()),'operations':sum(stages.values()),'kit_match':match,'kit_types':dict(kits),'stage_counts':dict(stages)})
    return {'family':family(n.SCHEMA),'fingerprint':report['fingerprint'],'revision_hash':enterprise['plm']['revision']['sha256'],'enabled':'industry_policy' in c,'operations':operations,'gates':gates,'routes':routes,'trace':trace,'errors':errors,'scope':'Fictional inline acceptance and feeder consolidation scenarios; no added physical fabrication, qualified test specifications or hardware control. MRP includes gate duration but not stochastic yield or batch waiting.'}
