"""Data-driven planning preview and paired scenario analysis; no legacy network imports."""
from collections import Counter, defaultdict
from copy import deepcopy
from statistics import mean
from .project import validate, simulate, num


def plan(project,_spatial=None):
    m = validate(project)
    from .spatial import resolve_spatial
    spatial=resolve_spatial(project,m) if _spatial is None else _spatial
    sources = defaultdict(list)
    for r in project['stations']:
        h=project.get('local_handling',{}).get(r['plant'],{});lead=r['minutes']+(h['minutes'] if r['id'] in h.get('stations',[]) else 0)
        sources[r['output']].append(('make', r, r['inputs'], lead))
    for r in project['routes']:
        sources[r['destination']].append(('transfer', r, {r['source']: 1}, spatial.get(r['id'],r)['lead_min']))
    for r in project['suppliers']:
        sources[r['buffer']].append(('buy', r, {}, r['lead_min']))
    choices=project.get('planning_sources',{})
    for b,choice in choices.items():
        matched=[s for s in sources.get(b,[]) if s[0]+':'+s[1]['id']==choice]
        if not matched:raise ValueError(f'{b}: selected planning source no longer exists; update selection')
        sources[b]=matched
    # Follow only normal production paths; reject/rework loops are not planned as nominal yield.
    seen, active, order, errors = set(), set(), [], []
    def visit(b):
        if b in active:
            errors.append(f'Nominal replenishment cycle at {b}'); return
        if b in seen: return
        active.add(b)
        ss = sources[b]
        if len(ss)>1: errors.append(f'{b}: multiple replenishment sources; allocation not modeled')
        elif ss:
            for upstream in ss[0][2]: visit(upstream)
        active.remove(b); seen.add(b); order.append(b)
    for r in project['demand']: visit(r['buffer'])
    recipes = [{'operation':r['id'], 'output_material':m['buffers'][r['output']]['material'],
                'input_buffer':b,'input_material':m['buffers'][b]['material'],'quantity':q}
               for r in project['stations'] for b,q in r['inputs'].items()]
    if errors: return {'status':'blocked','issues':sorted(set(errors)),'recipes':recipes,'orders':[],'netting':[]}
    needs=defaultdict(Counter)
    for r in project['demand']:
        for day in range(project['days']): needs[r['buffer']][day*1440+360]+=r['daily']
    orders=[]; netting=[]; shortages=[]
    for b in reversed(order):
        opening=m['buffers'][b]['initial']; available=opening
        gross=sum(needs[b].values()); covered=0; net=0
        for due,q in sorted(needs[b].items()):
            used=min(available,q); available-=used; covered+=used; q-=used
            if not q: continue
            net+=q
            if not sources[b]: shortages.append({'buffer':b,'due_min':due,'qty':q});continue
            kind,r,inputs,lead=sources[b][0]; release=due-lead
            orders.append({'kind':kind,'source':r['id'],'buffer':b,'material':m['buffers'][b]['material'],'due_min':due,'release_min':release,'qty':q,'pre_horizon':release<0})
            if len(orders)>40000: raise ValueError('Planning order budget exceeded')
            for upstream,n in inputs.items():needs[upstream][release]+=q*n
        netting.append({'buffer':b,'gross':gross,'opening':opening,'stock_allocated':covered,'net':net,'remaining_opening':available})
    return {'status':'preview','issues':[], 'recipes':recipes,'orders':sorted(orders,key=lambda x:(x['release_min'],x['source'])),'netting':netting,'shortages':shortages,
            'summary':{'proposals':len(orders),'pre_horizon':sum(x['pre_horizon'] for x in orders),'uncovered_qty':sum(x['qty'] for x in shortages),'purchase_qty':sum(x['qty'] for x in orders if x['kind']=='buy')},
            'limits':'Nominal lot-for-lot, single-source, integer-unit, opening-stock netting. No finite capacity, reject yield, order lot, working calendar or execution linkage. Negative release times are exceptions, not executed orders.'}


def compare(project, station, positions, seeds):
    m=validate(project)
    if station not in m['stations'] or not num(positions,1,100,True) or not num(seeds,1,3,True): raise ValueError('Select an operation, 1–100 positions and 1–3 seeds')
    if project['seed']+seeds-1>2**31-1: raise ValueError('Seed range exceeds maximum')
    if station in project.get('machine_slots',{}) and positions!=m['stations'][station]['positions']:raise ValueError('Clear explicit machine slots before varying operation position count')
    candidate=deepcopy(project)
    next(r for r in candidate['stations'] if r['id']==station)['positions']=positions
    results=[]
    for name,p in [('baseline',project),('candidate',candidate)]:
        runs=[]
        for i in range(seeds):
            trial=deepcopy(p); trial['seed']+=i; r=simulate(trial)
            runs.append({'seed':trial['seed'], 'project_hash':r['project_hash'], **r['summary']})
        results.append({'scenario':name,'positions':next(r for r in p['stations'] if r['id']==station)['positions'],'mean_delivered':mean(x['delivered'] for x in runs),'mean_cost_eur':round(mean(x['cost_eur'] for x in runs),2),'mean_backlog':mean(x['backlog'] for x in runs),'runs':runs})
    for a in results:
        a['pareto']=not any(b['mean_delivered']>=a['mean_delivered'] and b['mean_cost_eur']<=a['mean_cost_eur'] and (b['mean_delivered']>a['mean_delivered'] or b['mean_cost_eur']<a['mean_cost_eur']) for b in results)
    return {'station':station,'scenarios':results,'limits':'Paired seeds; two alternatives only. Direct modeled costs exclude capital, depreciation and other overhead. Not an optimizer or an industrial capacity study.'}
