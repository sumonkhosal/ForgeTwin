"""Portable project engineering registers and bounded scenario studies.
All evidence is user declared; no CAD/CAM safety certification is implied.
"""
from copy import deepcopy
from collections import defaultdict
from statistics import mean
import hashlib, json
from .project import validate, simulate, num


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def validate_engineering(p,m):
    e=p.get('engineering',{})
    if not isinstance(e,dict) or set(e)-{'parts','operations','finance'}:raise ValueError('Invalid engineering register')
    for section,table,fields in [('parts','materials',{'revision','make_buy','reference','note'}),('operations','stations',{'kind','reference','seconds','note'})]:
        rows=e.get(section,{})
        if not isinstance(rows,dict):raise ValueError('Invalid '+section+' register')
        for k,r in rows.items():
            if k not in m[table] or not isinstance(r,dict) or set(r)!=fields:raise ValueError('Invalid '+section+' entry '+str(k))
            for key,v in r.items():
                if key=='seconds':
                    if not num(v,0,604800):raise ValueError('Invalid evidence duration')
                elif not isinstance(v,str) or len(v)>500:raise ValueError('Invalid evidence text')
            if section=='parts' and (not r['revision'].strip() or r['make_buy'] not in ('make','buy','mixed','unspecified')):raise ValueError('Part revision and make/buy required')
            if section=='operations' and r['kind'] not in ('estimate','CAM','robot','measurement','manual'):raise ValueError('Invalid operation evidence type')
    f=e.get('finance',{})
    if not isinstance(f,dict) or set(f)-{'carbon_kg_kwh','capital_eur','prices'}:raise ValueError('Invalid finance register')
    for k in ('carbon_kg_kwh','capital_eur'):
        if not num(f.get(k,0),0,1e12):raise ValueError('Invalid '+k)
    prices=f.get('prices',{})
    if not isinstance(prices,dict) or any(k not in m['materials'] or not num(v,0,1e9) for k,v in prices.items()):raise ValueError('Invalid material price')


def engineering_report(p):
    m=validate(p); e=p.get('engineering',{}); parts=e.get('parts',{}); ops=e.get('operations',{})
    rows=[]; recipes=[]; evidence=[]
    for k,r in m['materials'].items():
        make=sum(m['buffers'][s['output']]['material']==k for s in p['stations']);buy=sum(m['buffers'][s['buffer']]['material']==k for s in p['suppliers']); declared=parts.get(k,{})
        rows.append({'material':k,'name':r['name'],'revision':declared.get('revision','unassigned'),'make_buy':declared.get('make_buy','unspecified'),'make_sources':make,'buy_sources':buy,'reference':declared.get('reference',''),'note':declared.get('note','')})
    for s in p['stations']:
        out=m['buffers'][s['output']]['material'];ev=ops.get(s['id'],{})
        for b,q in s['inputs'].items():recipes.append({'operation':s['id'],'parent':out,'component':m['buffers'][b]['material'],'qty':q,'input_buffer':b})
        evidence.append({'operation':s['id'],'minutes':s['minutes'],'evidence_kind':ev.get('kind','unassigned'),'reference':ev.get('reference',''),'declared_seconds':ev.get('seconds',0),'note':ev.get('note','')})
    return {'project_hash':digest(p),'parts':rows,'recipes':recipes,'operations':evidence,'hierarchy':hierarchy(p,m),'limits':'Process-derived BOM, including alternative/rework recipes; not a certified physical assembly BOM. References and timing are user declarations, not imported or validated toolpaths.'}


def release(p,revision,note):
    validate(p)
    if not isinstance(revision,str) or not 1<=len(revision.strip())<=64 or not isinstance(note,str) or len(note)>1000:raise ValueError('Revision (1–64 characters) and note (max 1000) required')
    body={'format':'forgetwin-release-1','revision':revision.strip(),'note':note,'project':deepcopy(p),'project_hash':digest(p)}
    return {**body,'release_hash':digest(body)}


def verify_release(r):
    if not isinstance(r,dict) or set(r)!={'format','revision','note','project','project_hash','release_hash'} or r['format']!='forgetwin-release-1':raise ValueError('Invalid release package')
    expected=release(r['project'],r['revision'],r['note'])
    if expected!=r:raise ValueError('Release checksum mismatch')
    return deepcopy(r['project'])


def financial(p,result):
    f=p.get('engineering',{}).get('finance',{});prices=f.get('prices',{});buffers={b['id']:b['material'] for b in p['buffers']}; revenue=0; unpriced=0
    for row in result['ledger']:
        q=row['delivered'];mat=buffers[row['buffer']]
        if mat in prices:revenue+=q*prices[mat]
        else:unpriced+=q
    s=result['summary'];cost=s['cost_eur'];cap=f.get('capital_eur',0)
    return {'revenue_eur':round(revenue,2),'unpriced_deliveries':unpriced,'direct_cost_eur':cost,'modeled_contribution_eur':round(revenue-cost,2) if not unpriced else None,'capital_eur':cap,'electricity_emissions_kg':round(s['energy_kwh']*f['carbon_kg_kwh'],3) if 'carbon_kg_kwh' in f else None,'direct_cost_per_delivery_eur':round(cost/s['delivered'],2) if s['delivered'] else None,'limits':'Scenario horizon only; no depreciation, taxes, overhead or embodied emissions. Revenue excludes unpriced items.'}


def optimize(p,station,positions,route,fleets,seeds):
    m=validate(p)
    if station not in m['stations'] or route not in m['routes'] or not num(seeds,1,3,True) or p['seed']+seeds-1>2**31-1:raise ValueError('Select existing operation and route and 1–3 seeds')
    for xs,hi in ((positions,100),(fleets,100)):
        if not isinstance(xs,list) or not 1<=len(xs)<=3 or not all(num(x,1,hi,True) for x in xs):raise ValueError('Enter 1–3 distinct positive capacities (max 100)')
    base=(m['stations'][station]['positions'],m['routes'][route]['fleet'])
    if station in p.get('machine_slots',{}) and any(a!=base[0] for a in positions):raise ValueError('Clear explicit machine slots before varying operation position count')
    combinations=list(dict.fromkeys([base]+[(a,b) for a in positions for b in fleets]))
    if len(combinations)*seeds>12:raise ValueError('Maximum 12 simulation runs per study including baseline')
    rows=[]
    for i,(a,b) in enumerate(combinations):
        runs=[]
        for seed in range(seeds):
            q=deepcopy(p);q['seed']+=seed
            next(s for s in q['stations'] if s['id']==station)['positions']=a
            next(s for s in q['routes'] if s['id']==route)['fleet']=b
            r=simulate(q);runs.append({'seed':q['seed'],'project_hash':r['project_hash'],**r['summary']})
        rows.append({'scenario':('baseline' if i==0 else 'candidate-'+str(i)),'positions':a,'fleet':b,'mean_delivered':mean(r['delivered'] for r in runs),'mean_cost_eur':round(mean(r['cost_eur'] for r in runs),2),'mean_backlog':mean(r['backlog'] for r in runs),'runs':runs})
    for a in rows:a['pareto']=not any(b['mean_delivered']>=a['mean_delivered'] and b['mean_cost_eur']<=a['mean_cost_eur'] and (b['mean_delivered']>a['mean_delivered'] or b['mean_cost_eur']<a['mean_cost_eur']) for b in rows)
    return {'station':station,'route':route,'scenarios':rows,'limits':'Bounded exhaustive grid; paired seeds; maximize deliveries, minimize direct cost. Capital and facility constraints not included. Not global continuous optimization.'}


def hierarchy(p,m):
    """Demand-rooted production recipe tree. Never silently choose alternative suppliers."""
    sources=defaultdict(list)
    for r in p['stations']:sources[r['output']].append(('make',r['id'],r['inputs']))
    for r in p['routes']:sources[r['destination']].append(('transfer',r['id'],{r['source']:1}))
    for r in p['suppliers']:sources[r['buffer']].append(('buy',r['id'],{}))
    rows=[];limit=10000
    def visit(root,b,q,level,path):
        if len(rows)>=limit:raise ValueError('Recipe hierarchy exceeds 10000 rows; simplify project')
        if q>10**12:raise ValueError('Recipe hierarchy quantity exceeds limit')
        ss=sources[b];choice=p.get('planning_sources',{}).get(b)
        if choice:ss=[a for a in ss if a[0]+':'+a[1]==choice]
        status='cycle' if b in path else 'ambiguous source' if len(ss)>1 else 'no source' if len(ss)==0 else ss[0][0]
        row={'demand':root,'depth':level,'buffer':b,'material':m['buffers'][b]['material'],'quantity_per_root':q,'source':status,'source_id':ss[0][1] if len(ss)==1 else '', 'alternatives':', '.join(a[0]+':'+a[1] for a in ss) if len(ss)>1 else ''}
        rows.append(row)
        if b in path or len(ss)!=1:return
        for upstream,n in ss[0][2].items():visit(root,upstream,q*n,level+1,path|{b})
    for r in p['demand']:visit(r['id'],r['buffer'],1,0,set())
    return rows


def operational_metrics(p,r):
    """Reconciled plant and customer metrics from actual simulated ledgers/counters."""
    stations={x['id']:x for x in r['stations']};ledgers={x['buffer']:x for x in r['ledger']};byplant=[];customers=[]
    for pl in p['plants']:
        ss=[s for s in p['stations'] if s['plant']==pl['id']];bb=[b for b in p['buffers'] if b['plant']==pl['id']];rows=[stations[s['id']] for s in ss]
        busy=sum(x.get('busy_min',0) for x in rows);position_min=sum(s['positions']*p['days']*1440 for s in ss);lmin=sum(stations[s['id']].get('busy_min',0)*s['workers'] for s in ss)
        byplant.append({'plant':pl['id'],'started_jobs':sum(x.get('started',0) for x in rows),'completed_jobs':sum(x.get('completed',0) for x in rows),'rejected_jobs':sum(x.get('rejected',0) for x in rows),'position_utilization_pct':round(100*busy/position_min,3) if position_min else None,'labor_hours':round(lmin/60,4),'active_energy_kwh':round(sum(stations[s['id']].get('busy_min',0)*s['kw']/60 for s in ss),4),'closing_units':sum(ledgers[b['id']]['closing'] for b in bb),'reserved_units':sum(ledgers[b['id']]['reserved'] for b in bb),'customer_delivered':sum(ledgers[b['id']]['delivered'] for b in bb)})
    for d in p['demand']:
        qty=d['daily']*p['days'];done=ledgers[d['buffer']]['delivered'];customers.append({'customer':d['id'],'buffer':d['buffer'],'ordered':qty,'delivered':done,'backlog':qty-done,'fill_pct':round(100*done/qty,3) if qty else None})
    return {'plants':byplant,'customers':customers,'limits':'Utilization over full calendar horizon; mixed part quantities are unit counts, not mass. Energy and labor only during active modeled operations.'}


def import_timing(report,filename,placement=None):
    """Import known ForgeTwin evidence exports. Hash is integrity/provenance, not authenticity."""
    if not isinstance(report,dict) or not isinstance(filename,str) or not 1<=len(filename)<=200:raise ValueError('Select a supported evidence JSON file')
    schema=report.get('schema_version');kind='CAM';status='unverified CAM preview'
    if schema=='forgetwin-cam-1':
        if report.get('validated_for_machine') is not False or not isinstance(report.get('toolpath'),list) or not report['toolpath']:raise ValueError('Expected unverified ForgeTwin CAM report with toolpath')
        seconds=report.get('estimated_cycle_s')
    elif schema=='forgetwin-cam-robot-study-evidence-v032':
        kind='robot';r=report.get('result')
        if not isinstance(r,dict) or r.get('schema_version')!='forgetwin-cam-robot-study-v032-1' or r.get('simulation_only') is not True or r.get('hardware_output') is not False:raise ValueError('Expected simulation-only robot study')
        candidates=r.get('placements')
        if not isinstance(candidates,list) or not candidates:raise ValueError('No robot placement results')
        if placement is None:
            return {'requires_placement':True,'placements':[{'index':i,'offset_m':x.get('rail_offset_m'),'status':x.get('status'),'seconds':x.get('estimated_total_s'),'eligible':x.get('completed') is True and x.get('status') in ('SAMPLED_CLEAR_PROXY','NO_FIXTURES_MODELED')} for i,x in enumerate(candidates) if isinstance(x,dict)]}
        if not num(placement,0,len(candidates)-1,True):raise ValueError('Select a report placement')
        x=candidates[placement]
        if not isinstance(x,dict) or x.get('completed') is not True or x.get('status') not in ('SAMPLED_CLEAR_PROXY','NO_FIXTURES_MODELED') or x.get('ik_targets_solved')!=x.get('ik_targets_required'):raise ValueError('Placement incomplete or reports proxy contact; cannot import timing')
        seconds=x.get('estimated_total_s');status='robot placement '+str(placement)+' '+str(x['status'])+'; no real collision/process validation'
    else:raise ValueError('Unsupported evidence: use legacy CAM evidence or v0.32 robot manufacturing study export')
    if not num(seconds,.001,604800):raise ValueError('Invalid or missing cycle estimate')
    return {'requires_placement':False,'kind':kind,'seconds':seconds,'reference':filename+' SHA256 '+digest(report),'note':status+'; user must explicitly apply timing. File structure checked, no independent program or machine validation.'}
