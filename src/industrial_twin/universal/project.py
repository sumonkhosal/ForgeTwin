"""User-authored, data-only manufacturing projects. Generic minute-based DES.
No product-specific routing, identifiers, or dependencies in the execution engine.
"""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import hashlib, heapq, json, math, random

SCHEMA='forgetwin-universal-project-1'
# Field declarations shared with the form editor. Integer quantities, metres, minutes, EUR.
TABLES={
 'plants': {'id':'id','name':'text','workers':'int','shift_hours':'int','width':'num','depth':'num'},
 'materials': {'id':'id','name':'text'},
 'buffers': {'id':'id','plant':'plants','material':'materials','capacity':'int','initial':'int'},
 'stations': {'id':'id','name':'text','plant':'plants','kind':'text','inputs':'quantities','output':'buffers','minutes':'int','positions':'int','workers':'int','kw':'num','continuous':'bool','reject_pct':'num','reject_to':'optional_buffer','x':'num','z':'num','width':'num','depth':'num','height':'num'},
 'suppliers': {'id':'id','name':'text','buffer':'buffers','lead_min':'int','review_min':'int','reorder_point':'int','target':'int','cost_eur':'num'},
 'routes': {'id':'id','name':'text','source':'buffers','destination':'buffers','lead_min':'int','interval_min':'int','capacity':'int','fleet':'int','cost_eur':'num'},
 'demand': {'id':'id','buffer':'buffers','daily':'int'},
}
DEFAULTS={
 'plants':['plant','New plant',8,16,40,30], 'materials':['part','New material'], 'buffers':['store','','',100,0],
 'stations':['station','New station','','bench',{},'',30,1,1,3,False,0,'',5,5,2,2,2],
 'suppliers':['supplier','New supplier','',1440,720,10,30,5], 'routes':['route','New route','','',60,60,10,1,10], 'demand':['customer','',5]}

def blank():
    return {'schema':SCHEMA,'name':'Untitled project','days':3,'seed':42,'electricity_eur_kwh':0.2,'labor_eur_hour':30,**{k:[] for k in TABLES}}

def schema():
    return {'tables':TABLES,'defaults':{k:dict(zip(TABLES[k],v)) for k,v in DEFAULTS.items()},'blank':blank()}

def num(v,lo,hi,integer=False):
    return type(v) in ((int,) if integer else (int,float)) and math.isfinite(v) and lo<=v<=hi

def validate(p):
    def require(ok,msg):
        if not ok: raise ValueError(msg)
    require(isinstance(p,dict) and set(p)-{'geometry','planning_sources','execution_policy','traceability','engineering','detail_playback','route_policies','scrap_recovery','spatial_routes','station_outages','demand_release','machine_slots','buffer_access','local_handling','route_demand','motion_profiles','playback_event_limit','assembly_links','material_visuals','detailed_scene','handling_routes','worker_rosters','lab_evidence','layout_policies','layout_paths','worker_walk_visuals','workforce_travel','traffic_control','mixed_crossings','workcell_motion','workcell_handoffs','workcell_ports','workcell_coordination','workcell_sequences','conveyor_lines'}==set(blank()) and p.get('schema')==SCHEMA,'Unknown project format or fields')
    require(isinstance(p['name'],str) and 0<len(p['name'])<=150,'Project name required (max 150 characters)')
    require(num(p['days'],1,84,True) and num(p['seed'],0,2**31-1,True),'Days 1–84; integer seed 0–2147483647')
    for k in ('electricity_eur_kwh','labor_eur_hour'):require(num(p[k],0,100000),k+' invalid')
    maps={}
    for k,fields in TABLES.items():
        rows=p[k];require(isinstance(rows,list) and len(rows)<=250,k+': maximum 250 entries')
        ids={};maps[k]=ids
        for r in rows:
            require(isinstance(r,dict) and set(r)==set(fields),k+': incorrect fields')
            i=r['id'];require(isinstance(i,str) and 0<len(i)<=64 and all(c.isalnum() or c in '_-.' for c in i) and i not in ids,k+': invalid or duplicate ID '+str(i));ids[i]=r
            for f,t in fields.items():
                v=r[f];label=f'{k}/{i}/{f}'
                if t=='text':require(isinstance(v,str) and 0<len(v)<=150,label+': text required')
                elif t=='int':require(num(v,0,100000,True),label+': nonnegative integer required')
                elif t=='num':require(num(v,0,1000000),label+': nonnegative finite number required')
                elif t=='bool':require(type(v) is bool,label+': boolean required')
                elif t=='quantities':require(isinstance(v,dict) and 0<len(v)<=40 and all(isinstance(a,str) and num(b,1,1000,True) for a,b in v.items()),label+': select at least one input buffer with quantity')
                elif t in TABLES or t=='optional_buffer':require(isinstance(v,str),label+': reference must be text')
    for k,rows in maps.items():
        for i,r in rows.items():
            for f,t in TABLES[k].items():
                v=r[f];require(t not in maps or v in maps[t],f'{k}/{i}/{f}: unknown reference {v}')
            if k=='plants':require(1<=r['workers']<=1000 and (1<=r['shift_hours']<=18 or r['shift_hours']==24) and r['width']>0 and r['depth']>0,f'{i}: invalid plant capacity/size')
            if k=='buffers':require(1<=r['capacity']<=10000 and r['initial']<=r['capacity'],f'{i}: initial stock exceeds capacity or invalid capacity')
            if k=='stations':
                b=maps['buffers'];plant=maps['plants'][r['plant']];require(all(x in b for x in r['inputs']),f'{i}: unknown input buffer')
                require(not r['reject_to'] or r['reject_to'] in b,f'{i}: unknown reject destination')
                for x in [*r['inputs'],r['output']]+([r['reject_to']] if r['reject_to'] else []):require(b[x]['plant']==r['plant'],f'{i}: input/output must be in the same plant; use a route')
                require(r['output'] not in r['inputs'] and r['reject_to'] not in r['inputs'] and r['reject_to']!=r['output'],f'{i}: input and output buffers must be distinct')
                require(1<=r['minutes']<=10080 and 1<=r['positions']<=100 and r['workers']<=plant['workers'] and 0<=r['reject_pct']<=100,f'{i}: invalid processing capacity or rejection rate')
                require(r['continuous'] or r['minutes']<=plant['shift_hours']*60,f'{i}: operation cannot fit within shift')
                require(all(r[x]>0 for x in ('width','depth','height')) and r['x']+r['width']<=plant['width'] and r['z']+r['depth']<=plant['depth'],f'{i}: equipment footprint outside plant')
                require(all(q<=b[x]['capacity'] for x,q in r['inputs'].items()),f'{i}: required input exceeds buffer capacity')
            if k=='suppliers':require(1<=r['lead_min']<=120960 and 1<=r['review_min'] and r['reorder_point']<=r['target']<=maps['buffers'][r['buffer']]['capacity'] and r['target']>0,f'{i}: invalid supplier policy')
            if k=='routes':
                b=maps['buffers'];require(r['source']!=r['destination'] and b[r['source']]['material']==b[r['destination']]['material'],f'{i}: route must preserve material identity between distinct buffers')
                require(all(r[x]>0 for x in ('lead_min','interval_min','capacity','fleet')),f'{i}: invalid route capacity/timing')
            if k=='demand':require(r['daily']<=5000,f'{i}: daily demand exceeds 5000')
    require(len(maps['plants'])>0 and len(maps['demand'])>0,'Create at least one plant and customer demand before running')
    require(len({r['buffer'] for r in p['suppliers']})==len(p['suppliers']),'Only one supplier policy per buffer in this release')
    require(len({r['buffer'] for r in p['demand']})==len(p['demand']),'Only one customer demand per buffer in this release')
    if 'planning_sources' in p:
        choices=p['planning_sources']
        require(isinstance(choices,dict) and len(choices)<=250 and all(isinstance(k,str) and isinstance(v,str) for k,v in choices.items()),'Invalid planning source selections')
    require(type(p.get('traceability',False)) is bool,'Traceability must be boolean')
    require(p.get('execution_policy','push') in ('push','planned'),'Unknown execution policy')
    if 'geometry' in p:
        from .geometry import validate_geometry
        validate_geometry(p)
    from .motion import validate_motion_profiles
    validate_motion_profiles(p)
    from .assembly import validate_assemblies
    validate_assemblies(p)
    from .material_visuals import validate_material_visuals
    validate_material_visuals(p,maps)
    from .detail import validate_detail
    validate_detail(p,maps)
    require(type(p.get('detail_playback',False)) is bool,'Detail playback must be boolean')
    require(type(p.get('playback_event_limit',20000)) is int and p.get('playback_event_limit',20000) in (20000,100000,200000),'Playback event limit must be 20000, 100000 or 200000')
    if 'engineering' in p:
        from .release import validate_engineering
        validate_engineering(p,maps)
    require(type(p.get('scrap_recovery',False)) is bool,'Scrap recovery must be boolean')
    require(not p.get('scrap_recovery') or p.get('execution_policy')=='planned','Scrap recovery requires planned execution')
    rp=p.get('route_policies',{})
    require(isinstance(rp,dict),'Invalid route policies')
    for k,r in rp.items():
        require(k in maps['routes'] and isinstance(r,dict) and set(r)=={'min_lot','max_wait_min'},'Invalid route policy '+str(k))
        require(num(r['min_lot'],1,maps['routes'][k]['capacity'],True) and num(r['max_wait_min'],0,10080,True),'Invalid consolidation lot or wait')
    outages=p.get('station_outages',{})
    require(isinstance(outages,dict) and len(outages)<=250,'Invalid station outage register')
    for sid,windows in outages.items():
        require(sid in maps['stations'] and isinstance(windows,list) and len(windows)<=30,'Invalid station outage list')
        for window in windows:
            require(isinstance(window,list) and len(window)==2 and all(num(x,0,p['days']*1440,True) for x in window) and window[0]<window[1],f'{sid}: invalid outage window (minutes)')
    release=p.get('demand_release',{})
    require(isinstance(release,dict) and len(release)<=250,'Invalid demand release policies')
    for sid,q in release.items():
        require(sid in maps['stations'] and isinstance(q,dict) and set(q) in ({'customers','allowance'},{'customers','allowance','scrap_sources'}) and isinstance(q['customers'],list) and 1<=len(q['customers'])<=250 and all(isinstance(x,str) and x in maps['demand'] for x in q['customers']) and len(set(q['customers']))==len(q['customers']) and num(q['allowance'],0,100000,True),f'{sid}: invalid demand release policy')
        sources=q.get('scrap_sources',[sid]);require(isinstance(sources,list) and len(sources)<=250 and all(isinstance(k,str) and k in maps['stations'] for k in sources) and len(sources)==len(set(sources)),f'{sid}: invalid demand release scrap credits')
    allocation=p.get('route_demand',{});require(isinstance(allocation,dict) and len(allocation)<=250,'Invalid route demand register')
    for rid,cid in allocation.items():
        require(rid in maps['routes'] and isinstance(cid,str) and cid in maps['demand'],f'{rid}: invalid demand allocation')
    require(len(set(allocation.values()))==len(allocation),'One allocation route per customer; avoid double counting')
    from .layout_audit import validate_layout
    validate_layout(p)
    from .lab_evidence import validate_links
    validate_links(p,maps)
    from .workcell_motion import validate_motion
    validate_motion(p,maps)
    from .handoffs import validate_handoffs
    validate_handoffs(p,maps)
    from .ports import validate_ports
    validate_ports(p,maps)
    from .coordination import validate_coordination
    validate_coordination(p,maps)
    from .sequence import validate_sequences
    validate_sequences(p,maps)
    from .resources import validate_resources
    validate_resources(p,maps)
    from .traffic import validate_traffic
    validate_traffic(p,maps)
    from .traffic import validate_mixed_crossings
    validate_mixed_crossings(p,maps)
    from .conveyors import validate_conveyors
    validate_conveyors(p,maps)
    from .spatial import validate_spatial
    validate_spatial(p,maps)
    return maps

def simulate(p):
    m=validate(p)
    from .spatial import resolve_spatial
    spatial=resolve_spatial(p,m)
    for rid,q in spatial.items():m['routes'][rid]={**m['routes'][rid],'lead_min':q['lead_min'],'cost_eur':q['cost_eur']}
    planned=p.get('execution_policy','push')=='planned'; auth=Counter(); actual=Counter(); schedule=Counter(); planned_rows=[]
    if planned:
        from .enterprise import plan
        proposal=plan(p,_spatial=spatial)
        if proposal['status']!='preview':raise ValueError('Resolve nominal planning sources before planned execution: '+'; '.join(proposal['issues']))
        planned_rows=proposal['orders']
    outages=p.get('station_outages',{});demand_release=p.get('demand_release',{});
    slots=p.get('machine_slots',{}); occupied=defaultdict(set); job_slots={}; slot_stats=defaultdict(Counter)
    handling=p.get('local_handling',{}); handling_routes=p.get('handling_routes',{}); vehicle_available={pid:deque(f'{pid}-carrier-{i+1}' for i in range(h['carriers'])) for pid,h in handling.items()}; handling_vehicle_trips=Counter(); handling_stations={sid for h in handling.values() for sid in h['stations']}; handling_queue=defaultdict(deque); handling_pending={}; handling_active=Counter(); handling_stats=defaultdict(Counter)
    rosters=p.get('worker_rosters',{});worker_busy={};worker_job={};worker_util=Counter();worker_claims=Counter()
    from .traffic import distance as travel_distance, path_for_worker, traffic_keys, pedestrian_crossing_keys, vehicle_crossing_keys
    travel_policy=p.get('workforce_travel',{});traffic=p.get('traffic_control',{});mixed_crossings=p.get('mixed_crossings',{});path_map={r['id']:r for r in p.get('layout_paths',[])}
    handoffs=p.get('workcell_handoffs',{})
    ports=p.get('workcell_ports',{})
    coordination=p.get('workcell_coordination',{})
    sequences=p.get('workcell_sequences',{})
    from .conveyors import distance as conveyor_distance, duration as conveyor_duration
    conveyors={r['id']:r for r in p.get('conveyor_lines',[])}
    conveyor_inflight=Counter();conveyor_stats=defaultdict(Counter)
    sequence_stats=defaultdict(Counter)
    custody_states={}  # virtual ownership of ONE job output, never an inventory substitute
    coord_stats=defaultdict(Counter)
    coordinated_jobs={}
    staging_until={}  # (plant, staging ID) -> end of exclusive LOAD phase
    staging_metrics=defaultdict(Counter)
    handoff_stats=defaultdict(Counter)
    def cycle(r):
        h=handoffs.get(r['id'])
        seq=sequences.get(r['id'])
        return r['minutes']+(h['load_min']+h['unload_min'] if h else 0)+(seq['fixture_confirm_min']+seq['release_check_min'] if seq else 0)
    worker_station={wid:station for pid,q in travel_policy.items() for wid,station in q['home_stations'].items()}
    worker_path_cache={}
    def worker_path(pid,start,end):
        key=(pid,start,end)
        if key not in worker_path_cache:
            worker_path_cache[key]=path_for_worker(travel_policy[pid],path_map,start,end,include_links=True)
        return worker_path_cache[key]
    travel_stats=defaultdict(Counter);worker_travel_stats=defaultdict(Counter);traffic_stats=defaultdict(Counter);lane_until={};traffic_blocked={};pedestrian_blocked={};mixed_stats=defaultdict(Counter)
    route_demand=p.get('route_demand',{});allocated=Counter()
    recovery=p.get('scrap_recovery',False);recovery_rows=[];recovery_total=0;recovery_uncovered=Counter();consolidation=p.get('route_policies',{});route_wait={}
    recovery_sources={}
    if recovery:
        sources=defaultdict(list)
        for r in p['stations']:sources[r['output']].append(('make',r['id'],r['inputs']))
        for r in p['suppliers']:sources[r['buffer']].append(('buy',r['id'],{}))
        for r in p['routes']:sources[r['destination']].append(('transfer',r['id'],{r['source']:1}))
        for b,ss in sources.items():
            choice=p.get('planning_sources',{}).get(b)
            if choice:ss=[x for x in ss if x[0]+':'+x[1]==choice]
            if len(ss)==1:recovery_sources[b]=ss[0]
    end=p['days']*1440;t=0;seq=0;heap=[];count=0
    stock=Counter({k:r['initial'] for k,r in m['buffers'].items()});initial=stock.copy();reserved=Counter();busy=Counter();staff=Counter();fleet=Counter();pending=Counter();ordered=Counter();delivered=Counter();incoming=Counter();made=Counter();used=Counter();sent=Counter();received=Counter();scrap=Counter();removed=Counter();maxstock=stock.copy();metrics=defaultdict(Counter);cost=Counter();route_stats=defaultdict(Counter);purch=defaultdict(Counter);samples=[];events=[];jobs={};moves={};nextjob=0;nextmove=0
    trace=None
    if p.get('traceability'):
        from .trace import Trace
        trace=Trace(m['buffers'],detailed=bool(p.get('detail_playback')))
    rng={k:random.Random(p['seed']+i*100003) for i,k in enumerate(m['stations'])}
    def push(at,kind,data=None):
        nonlocal seq
        if at<=end:
            seq+=1;heapq.heappush(heap,(at,seq,kind,data))
    def free(k):return m['buffers'][k]['capacity']-stock[k]-reserved[k]
    event_limit=p.get('playback_event_limit',20000) if p.get('detail_playback') else 20000
    truncated=False
    def event(kind,**data):
        nonlocal truncated
        if len(events)<event_limit:events.append({'t':t,'kind':kind,**data})
        else:truncated=True
    def recover(r):
        # Gross replacement of rejected-to-scrap jobs only. Supplier/route reviews still apply.
        # Do not recurse through ambiguous/cyclic branches; report uncovered requirements.
        nonlocal recovery_total
        increments=Counter();uncovered=Counter()
        def visit(b,q,path):
            if b in path or b not in recovery_sources:
                uncovered[b]+=q;return
            kind,key,inputs=recovery_sources[b];increments[kind,key]+=q
            if q>100000 or sum(increments.values())>100000:raise ValueError('Scrap recovery budget exceeded')
            for upstream,n in inputs.items():visit(upstream,q*n,path|{b})
        increments['make',r['id']]+=1
        for b,q in r['inputs'].items():visit(b,q,{r['output']})
        recovery_total+=sum(increments.values())
        if recovery_total>100000:raise ValueError('Scrap recovery budget exceeded')
        for k,q in increments.items():schedule[k]+=q;auth[k]+=q
        recovery_uncovered.update(uncovered)
        if len(recovery_rows)<10000:recovery_rows.append({'t':t,'station':r['id'],'authorized':sum(increments.values()),'uncovered_qty':sum(uncovered.values())})
        event('scrap_recovery',station=r['id'],authorized=sum(increments.values()),uncovered_qty=sum(uncovered.values()))
    def available_slot(r):
        return next((i for i,row in enumerate(slots[r['id']]) if i not in occupied[r['id']] and not any(t<b and t+cycle(r)>a for a,b in row['outages'])),None)
    def reason(r):
        k=r['id'];pl=m['plants'][r['plant']];shift=pl['shift_hours']*60
        if planned and auth[('make',k)]<=0:return 'no_authorization'
        if busy[k]>=r['positions']:return 'busy'
        if any(t<b and t+cycle(r)>a for a,b in outages.get(k,())):return 'outage'
        if k in slots and available_slot(r) is None:return 'outage'
        if k in demand_release:
            rule=demand_release[k];limit=rule['allowance']+sum(ordered[m['demand'][cid]['buffer']] for cid in rule['customers'])
            if metrics[k]['started']-sum(scrap[sid] for sid in rule.get('scrap_sources',[k]))>=limit:return 'demand_release_wait'
        if not r['continuous'] and shift<1440 and (t%1440+cycle(r)>min(1440,360+shift) or t%1440<360):return 'shift'
        if staff[r['plant']]+r['workers']>pl['workers']:return 'labor'
        # For opt-in travel, do not send people to stations without usable stock/capacity.
        if r['plant'] in travel_policy:
            if any(stock[b]<q for b,q in r['inputs'].items()):return 'starved'
            if free(r['output'])<1 or (r['reject_to'] and free(r['reject_to'])<1):return 'blocked'
        if r['plant'] in rosters:
            candidates=[w['id'] for w in rosters[r['plant']] if w['id'] not in worker_busy and ('*' in w['skills'] or k in w['skills'])]
            if r['plant'] in travel_policy:
                onsite=[wid for wid in candidates if worker_station[wid]==k]
                if len(onsite)<r['workers']:
                    remote=[wid for wid in candidates if worker_station[wid]!=k and math.isfinite(worker_path(r['plant'],worker_station[wid],k)[1])]
                    return 'worker_travel_wait' if remote else 'worker_skill_wait'
            elif len(candidates)<r['workers']:return 'worker_skill_wait'
        if any(stock[b]<q for b,q in r['inputs'].items()):return 'starved'
        if free(r['output'])<1 or (r['reject_to'] and free(r['reject_to'])<1):return 'blocked'
        if k in ports:
            port=ports[k]; key=(port['plant'],port['shared_staging_id'])
            if staging_until.get(key,0)>t:return 'staging_busy'
        return 'ready'
    for row in planned_rows:
        k=(row['kind'],row['source']);schedule[k]+=row['qty'];push(max(0,row['release_min']),'release',(k,row['qty']))
    for d in range(p['days']):
        base=d*1440;push(base+360,'demand')
        for pl in p['plants']:
            if pl['shift_hours']<24:
                push(base+360,'clock');push(base+min(1440,360+pl['shift_hours']*60),'clock')
                for r in p['stations']:
                    if r['plant']==pl['id'] and not r['continuous']:push(base+max(360,min(1440,360+pl['shift_hours']*60)-cycle(r)+1),'clock')
    for sid,windows in outages.items():
        for a,b in windows:
            for when in (max(0,a-m['stations'][sid]['minutes']+1),a,b):push(when,'clock')
    for sid,rows in slots.items():
        for row in rows:
            for a,b in row['outages']:
                for when in (max(0,a-m['stations'][sid]['minutes']+1),a,b):push(when,'clock')
    for t0 in range(0,end+1,60):push(t0,'snapshot')
    for r in p['suppliers']:push(0,'purchase',r['id'])
    for r in p['routes']:push(0,'route',r['id'])
    for cid in conveyors:push(0,'conveyor',cid)
    while heap:
        at=heap[0][0];delta=at-t
        for r in p['stations']:
            k=r['id'];q=busy[k];metrics[k]['busy_min']+=q*delta;metrics[k][reason(r)+'_idle_min']+=(r['positions']-q)*delta;cost['energy_kwh']+=q*delta*r['kw']/60;cost['labor_eur']+=q*delta*r['workers']*p['labor_eur_hour']/60
        for pid in handling:handling_stats[pid]['busy_min']+=handling_active[pid]*delta
        t=at;batch=[]
        while heap and heap[0][0]==t:batch.append(heapq.heappop(heap))
        count+=len(batch)
        if count>350000:raise ValueError('Simulation event budget exceeded; reduce horizon or network size')
        priority={'finish':0,'handling_return':0,'handling_arrive':0,'worker_travel_arrive':0,'workcell_fixture_confirm_start':0,'workcell_process_start':0,'workcell_unload_start':0,'workcell_unload_acquired':0,'workcell_release_check_start':0,'traffic_clock':0,'receipt':0,'arrival':0,'conveyor_arrival':0,'return':0,'release':1,'demand':1,'purchase':2,'route':3,'conveyor':3,'clock':4,'snapshot':5}
        for _,_,kind,data in sorted(batch,key=lambda e:(priority[e[2]],e[1])):
            if kind=='finish':
                k,out,bad=jobs.pop(data);r=m['stations'][k];busy[k]-=1;staff[r['plant']]-=r['workers'];metrics[k]['completed']+=1
                if k in coordination:
                    assert coordinated_jobs[data]['state']==('release_check' if k in sequences else 'unloading')
                    coordinated_jobs[data]['state']='completed'
                    coord_stats[k]['completed']+=1
                    event('workcell_state',station=k,job=data,state='completed',
                          material_state='output_awaiting_carrier' if out and k in handling_stations else ('output_ready' if out else 'scrapped'),
                          source='reviewed_v216_scheduling_not_sensor_evidence')
                if k in sequences:
                    state=custody_states[data]
                    assert state=='pending_release', 'output must pass virtual release check before finishing'
                    custody_states[data]=('carrier_pending' if out and k in handling_stations else 'output_buffer' if out else 'scrap')
                    sequence_stats[k]['jobs_completed']+=1
                    event('workcell_custody',station=k,job=data,state=custody_states[data],
                          output_buffer=out,physical_transfer_verified=False,
                          source='virtual_v217_ledger_linked_not_sensor_evidence')
                names=worker_job.pop(data,[])
                for wid in names:worker_busy.pop(wid,None)
                if k in coordination:
                    extension=max(0,t-coordinated_jobs[data]['nominal_end'])
                    for wid in names:worker_util[wid]+=extension if t<=end else 0
                if names:event('worker_released',station=k,job=data,worker_ids=names)
                deferred=bool(out and k in handling_stations)
                if deferred:
                    pid=r['plant'];handling_pending[data]=(k,out,bad);handling_queue[pid].append((data,t));event('handling_queued',station=k,job=data,buffer=out)
                elif out:reserved[out]-=1;stock[out]+=1;made[out]+=1
                else:scrap[k]+=1
                if trace:
                    trace.completed(data,t,out,bad)
                    if not deferred:trace.finish(data,k,out,bad,t)
                if k in ports:
                    port=ports[k]
                    event('spatial_dropoff_declaration',station=k,job=data,
                          point_xy=port['dropoff_xy'],output_buffer=out,
                          material_status='ledger_authoritative_after_finish_and_optional_carrier')
                if k in handoffs:
                    handoff_stats[k]['jobs_completed']+=1
                    event('workcell_unload_complete',station=k,job=data,
                          output_buffer=out,rejected=bad,mode=handoffs[k]['mode'])
                if bad:metrics[k]['rejected']+=1
                if bad and not out and recovery and t<end:recover(r)
                slot=job_slots.pop(data,None)
                if slot is not None:
                    occupied[k].remove(slot);slot_stats[k,slot]['completed']+=1;slot_stats[k,slot]['rejected']+=int(bad)
                    if k in coordination:slot_stats[k,slot]['busy_min']+=max(0,t-coordinated_jobs[data]['nominal_end'])
                event('finish',station=k,job=data,output=out,rejected=bad,**({'slot':slot,'asset':slots[k][slot]['asset']} if slot is not None else {}))
            elif kind=='workcell_fixture_confirm_start':
                sid,jid=data
                assert sid in sequences and coordinated_jobs[jid]['state']=='loading'
                coordinated_jobs[jid]['state']='securing_fixture'
                assert custody_states[jid]=='loading'
                custody_states[jid]='fixture_pending'
                event('workcell_fixture_confirm_start',station=sid,job=jid,
                      duration_min=sequences[sid]['fixture_confirm_min'],physical_feedback_verified=False)
                event('workcell_state',station=sid,job=jid,state='securing_fixture',
                      material_state='inputs_committed_virtual_fixture_check',
                      source='reviewed_v217_not_measured')
                event('workcell_custody',station=sid,job=jid,state='fixture_pending',
                      virtual_door='closing',virtual_fixture='confirmation_pending',
                      physical_transfer_verified=False)
            elif kind=='workcell_process_start':
                sid,jid=data
                if sid in ports:
                    port=ports[sid];event('spatial_pickup_release',station=sid,job=jid,
                        shared_staging_id=port['shared_staging_id'],point_xy=port['pickup_xy'])
                event('workcell_process_start',station=sid,job=jid,
                      process_duration_min=m['stations'][sid]['minutes'])
                if sid in coordination:
                    assert coordinated_jobs[jid]['state']==('securing_fixture' if sid in sequences else 'loading')
                    coordinated_jobs[jid]['state']='processing'
                    event('workcell_state',station=sid,job=jid,state='processing',
                          material_state='inputs_committed_output_reserved',
                          source='reviewed_v216_scheduling_not_sensor_evidence')
                if sid in sequences:
                    assert custody_states[jid]=='fixture_pending'
                    custody_states[jid]='in_fixture_processing'
                    event('workcell_custody',station=sid,job=jid,state='in_fixture_processing',
                          virtual_door='closed',virtual_fixture='confirmed_by_simulation',
                          physical_transfer_verified=False)
            elif kind=='workcell_unload_start':
                sid,jid=data
                if sid in coordination:
                    assert coordinated_jobs[jid]['state']=='processing'
                    if sid in sequences:
                        assert custody_states[jid]=='in_fixture_processing'
                        custody_states[jid]='processed_pending_unload'
                        event('workcell_custody',station=sid,job=jid,state='processed_pending_unload',
                              virtual_fixture='release_pending',physical_transfer_verified=False)
                    port=ports[sid];key=(port['plant'],port['shared_staging_id'])
                    enter=max(t,staging_until.get(key,t));wait=enter-t
                    duration=handoffs[sid]['unload_min'];release=enter+duration
                    staging_until[key]=release
                    staging_metrics[key]['unload_reservations']+=1
                    staging_metrics[key]['reserved_unload_min']+=duration
                    coord_stats[sid]['unload_reservations']+=1
                    coord_stats[sid]['unload_wait_min']+=wait
                    if wait:
                        coord_stats[sid]['blocked_unloads']+=1
                        coordinated_jobs[jid]['state']='waiting_for_unload'
                        event('workcell_state',station=sid,job=jid,state='waiting_for_unload',
                              material_state='output_reserved_inside_workcell',
                              source='reviewed_v216_scheduling_not_sensor_evidence')
                        event('workcell_unload_wait',station=sid,job=jid,
                              shared_staging_id=port['shared_staging_id'],wait_min=wait,
                              reserved_from=enter,reserved_until=release,
                              physical_interlock_verified=False)
                    push(enter,'workcell_unload_acquired',(sid,jid,release))
                    if sid in sequences:push(release,'workcell_release_check_start',(sid,jid))
                    else:push(release,'finish',jid)
                else:
                    event('workcell_unload_start',station=sid,job=jid,
                          duration_min=handoffs[sid]['unload_min'],
                          output_buffer=jobs.get(jid, (None, None, None))[1])
            elif kind=='workcell_unload_acquired':
                sid,jid,release=data
                assert coordinated_jobs[jid]['state'] in ('processing','waiting_for_unload')
                coordinated_jobs[jid]['state']='unloading'
                port=ports[sid]
                event('workcell_unload_start',station=sid,job=jid,
                      duration_min=handoffs[sid]['unload_min'],
                      output_buffer=jobs.get(jid,(None,None,None))[1])
                event('spatial_unload_claim',station=sid,job=jid,
                      shared_staging_id=port['shared_staging_id'],
                      point_xy=port['dropoff_xy'],release_t=release,
                      physical_transfer_verified=False)
                event('workcell_state',station=sid,job=jid,state='unloading',
                      material_state='output_reserved_inside_workcell',
                      source='reviewed_v216_scheduling_not_sensor_evidence')
                if sid in sequences:
                    assert custody_states[jid]=='processed_pending_unload'
                    custody_states[jid]='unloading'
                    event('workcell_custody',station=sid,job=jid,state='unloading',
                          virtual_door='open',virtual_fixture='unclamped_by_simulation',
                          physical_transfer_verified=False)
            elif kind=='workcell_release_check_start':
                sid,jid=data
                assert sid in sequences and coordinated_jobs[jid]['state']=='unloading'
                assert custody_states[jid]=='unloading'
                coordinated_jobs[jid]['state']='release_check'
                custody_states[jid]='pending_release'
                sequence_stats[sid]['release_checks']+=1
                event('workcell_release_check_start',station=sid,job=jid,
                      duration_min=sequences[sid]['release_check_min'],physical_feedback_verified=False)
                event('workcell_state',station=sid,job=jid,state='release_check',
                      material_state='output_reserved_pending_virtual_release',
                      source='reviewed_v217_not_measured')
                event('workcell_custody',station=sid,job=jid,state='pending_release',
                      virtual_door='open',virtual_fixture='released_by_simulation',
                      physical_transfer_verified=False)
                push(t+sequences[sid]['release_check_min'],'finish',jid)
            elif kind=='worker_travel_arrive':
                wid,pid,from_station,to_station=data
                worker_busy.pop(wid,None);worker_station[wid]=to_station
                event('worker_travel_arrival',plant=pid,worker=wid,from_station=from_station,to_station=to_station)
            elif kind=='traffic_clock':
                pass  # Wake scheduling when an occupied lane/headway expires.
            elif kind=='handling_arrive':
                job,vehicle,route_enabled=data if isinstance(data,tuple) else (data,None,False)
                k,out,bad=handling_pending.pop(job);pid=m['stations'][k]['plant'];handling_stats[pid]['arrived']+=1;reserved[out]-=1;stock[out]+=1;made[out]+=1
                if not route_enabled:
                    handling_active[pid]-=1
                    if vehicle:vehicle_available[pid].append(vehicle)
                if trace:trace.finish(job,k,out,bad,t)
                if k in sequences:
                    assert custody_states[job]=='carrier_in_transit'
                    custody_states[job]='output_buffer'
                    event('workcell_custody',station=k,job=job,state='output_buffer',
                          output_buffer=out,source='v217_carrier_arrival_ledger_linked',
                          physical_transfer_verified=False)
                event('handling_arrival',station=k,job=job,buffer=out,**({'vehicle':vehicle} if vehicle else {}))
            elif kind=='handling_return':
                pid,vehicle,job=data;handling_active[pid]-=1;vehicle_available[pid].append(vehicle);handling_stats[pid]['returned']+=1;event('handling_return',plant=pid,vehicle=vehicle,job=job)
            elif kind=='receipt':
                k,q=data;reserved[k]-=q;stock[k]+=q;incoming[k]+=q
                if trace:trace.create(k,q,t,'purchase',source=k)
                event('receipt',buffer=k,qty=q)
            elif kind=='conveyor_arrival':
                cid,move_id,qty=data
                row=conveyors[cid];destination=row['destination']
                rid,actual_qty=moves.pop(move_id)
                assert rid=='conveyor:'+cid and qty==actual_qty
                reserved[destination]-=qty;stock[destination]+=qty;received[destination]+=qty
                conveyor_inflight[cid]-=qty;conveyor_stats[cid]['arrived']+=qty
                if trace:trace.arrive(move_id,destination,t)
                event('conveyor_arrival',conveyor=cid,move=move_id,
                      source_buffer=row['source'],destination_buffer=destination,qty=qty)
            elif kind=='arrival':
                rid,q=moves.pop(data);r=m['routes'][rid];b=r['destination'];reserved[b]-=q;stock[b]+=q;received[b]+=q;route_stats[rid]['arrived']+=q
                if trace:trace.arrive(data,b,t)
                event('arrival',route=rid,qty=q)
            elif kind=='return':fleet[data]-=1
            elif kind=='release':
                k,q=data;auth[k]+=q;event('authorization',order_kind=k[0],source=k[1],qty=q)
            elif kind=='demand':
                for r in p['demand']:pending[r['buffer']]+=r['daily'];ordered[r['buffer']]+=r['daily']
            elif kind=='purchase' and t<end:
                r=m['suppliers'][data];k=r['buffer'];position=stock[k]+reserved[k];q=min(free(k),r['target']-position) if position<=r['reorder_point'] else 0
                if planned:q=min(free(k),auth[('buy',data)])
                if q>0 and planned:auth[('buy',data)]-=q;actual[('buy',data)]+=q
                if q>0:reserved[k]+=q;purch[data]['ordered']+=q;cost['purchase_eur']+=q*r['cost_eur'];push(t+r['lead_min'],'receipt',(k,q));event('purchase',supplier=data,qty=q)
                push(t+r['review_min'],'purchase',data)
            elif kind=='conveyor' and t<end:
                row=conveyors[data];src=row['source'];dst=row['destination']
                qty=min(stock[src],free(dst),row['batch_units'],
                        row['capacity_units']-conveyor_inflight[data])
                if qty>0:
                    stock[src]-=qty;sent[src]+=qty;reserved[dst]+=qty
                    conveyor_inflight[data]+=qty
                    nextmove+=1;moves[nextmove]=('conveyor:'+data,qty)
                    arrival=t+conveyor_duration(row)
                    push(arrival,'conveyor_arrival',(data,nextmove,qty))
                    conveyor_stats[data]['departed']+=qty;conveyor_stats[data]['batches']+=1
                    if trace:trace.depart(nextmove,'conveyor:'+data,src,dst,qty,t)
                    event('conveyor_departure',conveyor=data,move=nextmove,
                          plant=row['plant'],source_buffer=src,destination_buffer=dst,
                          qty=qty,arrival=arrival,waypoints=row['waypoints'],
                          length_m=round(conveyor_distance(row),3),source='user_declared_fixed_conveyor')
                elif stock[src]>0 and (free(dst)<=0 or conveyor_inflight[data]>=row['capacity_units']):
                    conveyor_stats[data]['blocked_reviews']+=1
                push(t+row['interval_min'],'conveyor',data)
            elif kind=='route' and t<end:
                r=m['routes'][data];a,b=r['source'],r['destination'];q=min(stock[a],free(b),r['capacity']) if fleet[data]<r['fleet'] else 0
                if data in route_demand:
                    cid=route_demand[data];q=min(q,max(0,ordered[m['demand'][cid]['buffer']]-allocated[cid]))
                if planned:q=min(q,auth[('transfer',data)])
                if data in consolidation:
                    policy=consolidation[data]
                    # Age starts when an eligible quantity is observed at a dispatch review.
                    if q<=0:
                        if stock[a]==0 or (planned and auth[('transfer',data)]<=0):route_wait.pop(data,None)
                    else:
                        since=route_wait.setdefault(data,t)
                        if q<policy['min_lot'] and t-since<policy['max_wait_min']:
                            route_stats[data]['deferred_reviews']+=1;q=0
                        else:route_wait.pop(data,None)
                if q>0:
                    if data in route_demand:allocated[route_demand[data]]+=q
                    if planned:auth[('transfer',data)]-=q;actual[('transfer',data)]+=q
                    stock[a]-=q;sent[a]+=q;reserved[b]+=q;fleet[data]+=1;route_stats[data]['departed']+=q;route_stats[data]['trips']+=1;cost['transport_eur']+=r['cost_eur'];nextmove+=1;moves[nextmove]=(data,q);push(t+r['lead_min'],'arrival',nextmove);push(t+2*r['lead_min'],'return',data)
                    if trace:trace.depart(nextmove,data,a,b,q,t)
                    event('departure',route=data,qty=q,**({'trip':nextmove,'arrival':t+r['lead_min'],'return_t':t+2*r['lead_min']} if p.get('detail_playback') else {}))
                push(t+r['interval_min'],'route',data)
        for k in pending:
            q=min(stock[k],pending[k]);stock[k]-=q;pending[k]-=q;delivered[k]+=q;removed[k]+=q
            if q and trace:trace.deliver(k,q,t)
            if q:event('delivery',buffer=k,qty=q)
        if t<end:
            for pid,h in handling.items():
                q=handling_queue[pid]
                while q and vehicle_available[pid]:
                    job,queued=q[0];sid,out,_=handling_pending[job];cfg=handling_routes.get(sid)
                    control=traffic.get(pid);keys=traffic_keys(control,sid) if control else ()
                    mixed_keys=vehicle_crossing_keys(mixed_crossings,control['station_paths'].get(sid),pid) if control else ()
                    keys+=mixed_keys
                    if any(lane_until.get(key,0)>t for key in keys):
                        if job not in traffic_blocked:
                            traffic_blocked[job]=t;traffic_stats[pid]['blocked_dispatches']+=1
                            if mixed_keys and any(lane_until.get(key,0)>t for key in mixed_keys):mixed_stats[pid]['carrier_blocks']+=1
                            event('traffic_wait',plant=pid,station=sid,job=job,reason='exclusive corridor/crossing occupied')
                        break  # Strict FIFO: no passing the queued head without a reviewed overtaking model.
                    if job in traffic_blocked:traffic_stats[pid]['traffic_wait_min']+=t-traffic_blocked.pop(job)
                    q.popleft();vehicle=vehicle_available[pid].popleft();handling_active[pid]+=1;handling_stats[pid]['dispatched']+=1;handling_stats[pid]['queue_min']+=t-queued;handling_vehicle_trips[vehicle]+=1
                    if sid in sequences:
                        assert custody_states[job]=='carrier_pending'
                        custody_states[job]='carrier_in_transit'
                        event('workcell_custody',station=sid,job=job,state='carrier_in_transit',
                              vehicle=vehicle,source='v217_scheduled_handling_dispatch',physical_transfer_verified=False)
                    if cfg:
                        points=cfg['waypoints'];distance=sum(math.hypot(b[0]-a[0],b[1]-a[1]) for a,b in zip(points,points[1:]));travel=max(1,math.ceil(distance/cfg['speed_m_min']));arrival=t+cfg['load_min']+travel+cfg['unload_min'];return_t=arrival+travel
                        push(arrival,'handling_arrive',(job,vehicle,True));push(return_t,'handling_return',(pid,vehicle,job))
                        event('handling_departure',plant=pid,job=job,vehicle=vehicle,arrival=arrival,return_t=return_t,station=sid,buffer=out,waypoints=points,distance_m=round(distance,4),load_min=cfg['load_min'],travel_min=travel,unload_min=cfg['unload_min'],source='reviewed_waypoints')
                    else:
                        arrival=t+h['minutes'];push(arrival,'handling_arrive',(job,vehicle,False));event('handling_departure',plant=pid,job=job,vehicle=vehicle,arrival=arrival,station=sid,buffer=out,source='fixed_duration')
                    if keys:
                        # Conservative, nonpassing exclusivity for the entire outbound+return
                        # mission and the declared headway, not physical collision control.
                        until=(return_t if cfg else arrival)+control['headway_min']
                        for key in keys:lane_until[key]=until
                        if until<=end:push(until,'traffic_clock')
                        if mixed_keys:mixed_stats[pid]['carrier_reservations']+=1
                        traffic_stats[pid]['regulated_trips']+=1
                        event('traffic_reserved',plant=pid,station=sid,vehicle=vehicle,job=job,
                              path_id=control['station_paths'][sid],resources=list(keys),until=until)
                    if trace:trace.handling_depart(job,t,arrival)
            for r in reversed(p['stations']):
                if reason(r)=='worker_travel_wait':
                    pid=r['plant'];policy=travel_policy[pid];needed=r['workers']-sum(
                        w['id'] not in worker_busy and worker_station[w['id']]==r['id'] and
                        ('*' in w['skills'] or r['id'] in w['skills']) for w in rosters[pid])
                    for w in rosters[pid]:
                        wid=w['id']
                        if needed<=0:break
                        if wid in worker_busy or worker_station[wid]==r['id'] or not ('*' in w['skills'] or r['id'] in w['skills']):continue
                        pts,length,route_ids=worker_path(pid,worker_station[wid],r['id'])
                        if not math.isfinite(length):continue
                        mixed_keys=pedestrian_crossing_keys(mixed_crossings,route_ids,pid)
                        wait_key=(wid,r['id'])
                        if any(lane_until.get(key,0)>t for key in mixed_keys):
                            if wait_key not in pedestrian_blocked:
                                pedestrian_blocked[wait_key]=t;mixed_stats[pid]['pedestrian_blocks']+=1
                                event('pedestrian_crossing_wait',plant=pid,worker=wid,to_station=r['id'],resources=list(mixed_keys))
                            continue
                        if wait_key in pedestrian_blocked:
                            delay=t-pedestrian_blocked.pop(wait_key)
                            mixed_stats[pid]['pedestrian_wait_min']+=delay
                            event('pedestrian_crossing_wait_end',plant=pid,worker=wid,to_station=r['id'],wait_min=delay)
                        trip_min=max(1,math.ceil(length/policy['speed_m_min']))
                        start=worker_station[wid];worker_busy[wid]=('transit',r['id'])
                        push(t+trip_min,'worker_travel_arrive',(wid,pid,start,r['id']))
                        for key in mixed_keys:
                            name=key.rsplit(':',1)[-1]
                            entry=next(row for row in mixed_crossings[pid] if row['id']==name)
                            until=t+trip_min+entry['headway_min']
                            lane_until[key]=until
                            if until<=end:push(until,'traffic_clock')
                            mixed_stats[pid]['pedestrian_reservations']+=1
                            event('pedestrian_crossing_reserved',plant=pid,worker=wid,to_station=r['id'],crossing_id=name,until=until)
                        travel_stats[pid]['trips']+=1;travel_stats[pid]['distance_m']+=length
                        travel_stats[pid]['travel_min']+=min(trip_min,end-t)
                        worker_travel_stats[wid]['trips']+=1;worker_travel_stats[wid]['travel_min']+=min(trip_min,end-t)
                        cost['labor_travel_eur']+=min(trip_min,end-t)*p['labor_eur_hour']/60
                        event('worker_travel_departure',plant=pid,worker=wid,from_station=start,
                              to_station=r['id'],arrival=t+trip_min,distance_m=round(length,3),
                              duration_min=trip_min,waypoints=pts,source='user_reviewed_pedestrian_links')
                        needed-=1
                k=r['id']
                while reason(r)=='ready':
                    if planned:auth[('make',k)]-=1;actual[('make',k)]+=1
                    bad=rng[k].random()<r['reject_pct']/100;out=(r['reject_to'] or None) if bad else r['output']
                    for b,q in r['inputs'].items():stock[b]-=q;used[b]+=q
                    if out:reserved[out]+=1
                    busy[k]+=1;staff[r['plant']]+=r['workers'];nextjob+=1;jobs[nextjob]=(k,out,bad)
                    if k in coordination:
                        coordinated_jobs[nextjob]={'state':'loading','station':k,'nominal_end':t+cycle(r)}
                        coord_stats[k]['started']+=1
                        event('workcell_state',station=k,job=nextjob,state='loading',
                              material_state='inputs_committed_output_reserved',
                              source='reviewed_v216_scheduling_not_sensor_evidence')
                    if k in sequences:
                        custody_states[nextjob]='loading'
                        sequence_stats[k]['jobs_started']+=1
                        event('workcell_custody',station=k,job=nextjob,state='loading',
                              input_buffers=dict(r['inputs']),
                              virtual_door='open',virtual_fixture='unconfirmed',
                              physical_transfer_verified=False,
                              source='v217_inputs_consumed_in_DES_ledger')
                    names=[]
                    if r['plant'] in rosters:
                        names=[w['id'] for w in rosters[r['plant']] if w['id'] not in worker_busy and ('*' in w['skills'] or k in w['skills']) and (r['plant'] not in travel_policy or worker_station[w['id']]==k)][:r['workers']]
                        assert len(names)==r['workers']
                        for wid in names:worker_busy[wid]=nextjob;worker_claims[wid]+=1;worker_util[wid]+=min(cycle(r),end-t)
                        worker_job[nextjob]=names
                        if names:event('worker_assigned',station=k,job=nextjob,worker_ids=names,assignment_end=t+cycle(r))
                    slot=available_slot(r) if k in slots else None
                    if k in slots:
                        assert slot is not None
                        occupied[k].add(slot);job_slots[nextjob]=slot;slot_stats[k,slot]['started']+=1;slot_stats[k,slot]['busy_min']+=min(cycle(r),end-t)
                    if trace:trace.start(nextjob,r['inputs'],t=t,station=k,asset=slots[k][slot]['asset'] if slot is not None else None,slot=slot,end_t=t+cycle(r))
                    if k in ports:
                        port=ports[k];key=(port['plant'],port['shared_staging_id'])
                        assert staging_until.get(key,0)<=t
                        load_duration=handoffs[k]['load_min']
                        staging_until[key]=t+load_duration
                        staging_metrics[key]['reservations']+=1
                        staging_metrics[key]['reserved_load_min']+=load_duration
                        event('spatial_pickup_claim',station=k,job=nextjob,
                              shared_staging_id=port['shared_staging_id'],
                              point_xy=port['pickup_xy'],release_t=t+load_duration,
                              physical_transfer_verified=False)
                    if k in handoffs:
                        h=handoffs[k];handoff_stats[k]['jobs_started']+=1
                        handoff_stats[k]['load_min']+=h['load_min']
                        handoff_stats[k]['unload_min']+=h['unload_min']
                        event('workcell_load_start',station=k,job=nextjob,mode=h['mode'],
                              input_buffers=sorted(r['inputs']),duration_min=h['load_min'],
                              source='declared_reviewed_handoff')
                        if k in sequences:
                            seqcfg=sequences[k]
                            push(t+h['load_min'],'workcell_fixture_confirm_start',(k,nextjob))
                            process_at=t+h['load_min']+seqcfg['fixture_confirm_min']
                        else:process_at=t+h['load_min']
                        push(process_at,'workcell_process_start',(k,nextjob))
                        push(process_at+r['minutes'],'workcell_unload_start',(k,nextjob))
                    metrics[k]['started']+=1
                    if k not in coordination:push(t+cycle(r),'finish',nextjob)
                    event('start',station=k,job=nextjob,**({'worker_ids':names} if names else {}),**({'end_t':t+cycle(r)} if p.get('detail_playback') else {}),**({'slot':slot,'asset':slots[k][slot]['asset']} if slot is not None else {}))
                    if nextjob>150000:raise ValueError('Work order budget exceeded')
        for k in stock:
            maxstock[k]=max(maxstock[k],stock[k]);assert 0<=stock[k]+reserved[k]<=m['buffers'][k]['capacity'] and stock[k]>=0 and reserved[k]>=0
        if any(e[2]=='snapshot' for e in batch):samples.append({'t':t,'stock':dict(stock),'busy':dict(busy),'delivered':sum(delivered.values()),'ordered':sum(ordered.values()),**({'busy_slots':{k:sorted(v) for k,v in occupied.items() if v}} if slots else {})})
    # Close observation-only utilization at the simulation horizon for jobs
    # still holding a station after their nominal end. This does not finish
    # or release jobs, stock, workers or reserved buffers at the horizon.
    for jid, info in coordinated_jobs.items():
        if info['state']=='completed':continue
        overtime_observed=max(0,end-info['nominal_end'])
        if overtime_observed:
            for wid in worker_job.get(jid,[]):worker_util[wid]+=overtime_observed
            slot=job_slots.get(jid)
            if slot is not None:slot_stats[info['station'],slot]['busy_min']+=overtime_observed
    ledger=[{'buffer':k,'initial':initial[k],'purchased':incoming[k],'produced':made[k],'transferred_in':received[k],'consumed':used[k],'transferred_out':sent[k],'delivered':removed[k],'closing':stock[k],'reserved':reserved[k],'max_stock':maxstock[k],'error':initial[k]+incoming[k]+made[k]+received[k]-used[k]-sent[k]-removed[k]-stock[k]} for k in m['buffers']]
    execution=[{'kind':k[0],'source':k[1],'planned':q,'executed':actual[k],'unexecuted':q-actual[k],'released_unused':auth[k]} for k,q in sorted(schedule.items())]
    genealogy=trace.report(stock,delivered,used,sent,received,made,incoming,removed,{**jobs,**handling_pending},moves) if trace else None
    result={'genealogy':genealogy,'execution':execution,'project_hash':hashlib.sha256(json.dumps(p,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'summary':{'ordered':sum(ordered.values()),'delivered':sum(delivered.values()),'backlog':sum(pending.values()),'work_orders':nextjob,'scrap':sum(scrap.values()),'audit_errors':sum(x['error']!=0 for x in ledger),'active_jobs':len(jobs),'in_transit':sum(q for _,q in moves.values()),'energy_kwh':round(cost['energy_kwh'],3),'cost_eur':round(cost['purchase_eur']+cost['labor_eur']+cost['labor_travel_eur']+cost['transport_eur']+cost['energy_kwh']*p['electricity_eur_kwh'],2)},'cost':dict(cost),'stations':[{'id':k,**dict(metrics[k]),'utilization_pct':round(100*metrics[k]['busy_min']/(end*r['positions']),2)} for k,r in m['stations'].items()],'routes':[{'id':k,**dict(route_stats[k])} for k in m['routes']],'suppliers':[{'id':k,**dict(purch[k])} for k in m['suppliers']],'ledger':ledger,'snapshots':samples,'events':events,'event_log_truncated':truncated,'limits':[('Nominal MRP authorizes quantities and earliest release; pre-horizon orders release at zero. Supplier reviews and route intervals still apply. No quality-adjusted recovery, rolling replanning or legacy parity.' if planned else 'Generic push production; reorder-point purchasing; no legacy demand-release equivalence, genealogy, or physical routing.'),'Snapshots hourly; only explicitly configured spatial transport routes affect timing; no certified collision clearance.','Completed operations transform integer quantities into one output unit; not physical mass balance.']}

    if conveyors:
        result['conveyor_lines']=[{'id':cid,'plant':row['plant'],
            'source':row['source'],'destination':row['destination'],
            'travel_distance_m':round(conveyor_distance(row),3),
            'transfer_min':conveyor_duration(row),
            'capacity_units':row['capacity_units'],
            'in_transit_units':conveyor_inflight[cid],
            **{key:conveyor_stats[cid][key] for key in ('departed','arrived','batches','blocked_reviews')}}
            for cid,row in conveyors.items()]
        result['limits'].append('ForgeTwin 3.0 optional conveyor transfers delay downstream stock availability and reserve in-flight capacity. Speeds, points, loading time and dispatch interval are DECLARED assumptions. No measured belt physics, dynamic collision checks, guard validation, jam recovery, motor control or safety PLC. A transfer still in flight at the horizon is not delivered.')
    if route_demand:
        result['demand_allocation']=[{'route':rid,'customer':cid,'ordered':ordered[m['demand'][cid]['buffer']],'allocated':allocated[cid],'unallocated':ordered[m['demand'][cid]['buffer']]-allocated[cid]} for rid,cid in route_demand.items()]
        result['limits'].append('Customer-linked routes cap dispatch by cumulative released orders minus allocated shipments. No serial-level customer assignment or automatic replacement of post-dispatch scrap.')
    if handling:
        result['local_handling']=[{'plant':pid,'carriers':h['carriers'],'minutes':h['minutes'],**{k:handling_stats[pid][k] for k in ('busy_min','dispatched','arrived','queue_min')},'queued':len(handling_queue[pid]),'in_transit':handling_active[pid],'vehicle_trips':{vehicle:handling_vehicle_trips[vehicle] for vehicle in sorted(v for v in handling_vehicle_trips if v.startswith(pid+'-carrier-'))},'route_bound_stations':len([sid for sid in h['stations'] if sid in handling_routes])} for pid,h in handling.items()]
        result['limits'].append('Opt-in shared FIFO local handling: named vehicle allocation and reviewed waypoint route length affect actual output availability; the vehicle is reserved until its return. Unconfigured routes retain fixed move time. No dynamic collision, pedestrian interaction or validated navigation.')
    if handoffs:
        result['workcell_handoffs']=[{'station':sid,'mode':h['mode'],
            'load_min_per_job':h['load_min'], 'unload_min_per_job':h['unload_min'],
            'cycle_min':cycle(m['stations'][sid]),
            'jobs_started':handoff_stats[sid]['jobs_started'],
            'jobs_completed':handoff_stats[sid]['jobs_completed'],
            'scheduled_load_min':handoff_stats[sid]['load_min'],
            'scheduled_unload_min':handoff_stats[sid]['unload_min'],
            'source_motion_review_sha256':h['motion_review_sha256']} for sid,h in sorted(handoffs.items())]
        result['limits'].append('v2.14 opt-in declared load/unload minutes extend total workcell job occupancy and delay output release. Assumptions are not measured or controller-bound; no simulated material pose, gripper, safety interlock or physical handover. Existing buffers and genealogy remain authoritative.')
    if ports:
        result['spatial_handoffs']=[{'plant':pid,'shared_staging_id':dock,
            'reservations':staging_metrics[pid,dock]['reservations'],
            'reserved_load_min':staging_metrics[pid,dock]['reserved_load_min'],
            'unload_reservations':staging_metrics[pid,dock]['unload_reservations'],
            'reserved_unload_min':staging_metrics[pid,dock]['reserved_unload_min'],
            'stations':sorted(sid for sid,port in ports.items()
                              if port['plant']==pid and port['shared_staging_id']==dock)}
            for pid,dock in sorted({(port['plant'],port['shared_staging_id']) for port in ports.values()})]
        result['limits'].append('v2.15 shared staging serializes DECLARED load phases for workcells using one reviewed pickup point; non-FIFO readiness ordering, no unload reservation, pathfinding, measured transfer time, material pose or safety interlock. Dropoff marker is observational; inventory ledger remains authoritative.')
    if coordination:
        result['workcell_coordination']=[{'station':sid,'shared_staging_id':ports[sid]['shared_staging_id'],
            'jobs_started':coord_stats[sid]['started'],
            'jobs_completed':coord_stats[sid]['completed'],
            'unload_reservations':coord_stats[sid]['unload_reservations'],
            'blocked_unloads':coord_stats[sid]['blocked_unloads'],
            'unload_wait_min':coord_stats[sid]['unload_wait_min'],
            'still_in_progress':sum(j['state']!='completed' and j['station']==sid for j in coordinated_jobs.values())}
            for sid in sorted(coordination)]
        result['limits'].append('v2.16 reviewed bidirectional staging reserves both LOAD and UNLOAD intervals. A blocked unload extends station and worker occupancy and delays inventory release. States are DES events only: no door, gripper, sensor, robot collision or safety-rated interlock validation. No real-world FIFO or shift/overtime assurance.')
    if sequences:
        result['workcell_sequences']=[{'station':sid,'mode':q['mode'],
            'fixture_confirm_min':q['fixture_confirm_min'],
            'release_check_min':q['release_check_min'],
            'jobs_started':sequence_stats[sid]['jobs_started'],
            'release_checks':sequence_stats[sid]['release_checks'],
            'jobs_completed':sequence_stats[sid]['jobs_completed'],
            'active_jobs':sum(j['station']==sid and j['state']!='completed'
                              for j in coordinated_jobs.values()),
            'custody_open':sum(jid in custody_states and state not in
                ('output_buffer','scrap') for jid,state in custody_states.items()
                if coordinated_jobs[jid]['station']==sid)}
            for sid,q in sorted(sequences.items())]
        result['limits'].append('v2.17 virtual fixture-confirmation and release-check times extend station/worker occupation, and output availability follows the release check and optional carrier. Custody events are ledger-linked SIMULATED labels: no actual material identity scan, door, gripper, fixture, controller or safety interlock evidence.')
    if p.get('workcell_motion'):
        result['workcell_motion'] = [{'station':sid, 'kind':v['kind'], 'source_sha256':v['source_sha256'], 'review_sha256':v['review_sha256']} for sid,v in sorted(p['workcell_motion'].items())]
        result['limits'].append('Workcell motion v2.13 is SOURCE-BOUND VIEW-ONLY. Sampled joint DH and CAM feed-based cutter overlays are uncalibrated and never command machines or change DES cycle times.')
    if p.get('lab_evidence'):
        result['lab_evidence']=[{'station':sid,'slot':rec['slot'],'asset':rec['asset'],'kind':rec['kind'],'source_sha256':rec['source_sha256'],'revision':rec['revision'],'evidence_sha256':rec['evidence_sha256'],'duration_s':rec['duration_s'],'timing_match':rec['timing']['matches']} for sid,rec in sorted(p['lab_evidence'].items())]
        result['limits'].append('Lab evidence is an opt-in overlay on existing recorded jobs. Imported robot TCP samples are simulated and CNC information is an unverified preview. The operation timing, stock, capacity, and manufacturing sequence remain authoritative and unchanged; no live motion or physical safety validation.')
    if rosters:
        result['worker_rosters']=[{'plant':pid,'worker':w['id'],'role':w['role'],'skills':w['skills'],'jobs_assigned':worker_claims[w['id']],'claimed_job_minutes':worker_util[w['id']],'travel_minutes':worker_travel_stats[w['id']]['travel_min'],'travel_trips':worker_travel_stats[w['id']]['trips']} for pid,rows in rosters.items() for w in rows]
        result['limits'].append('Opt-in named worker roster: station skills and exclusive assignment affect job starts. No walking, fatigue, breaks, individual work study or human safety scheduling. The existing plant shift window still applies.')
    if travel_policy:
        result['workforce_travel']=[{'plant':pid,'workers':len(policy['home_stations']),
            'trips':travel_stats[pid]['trips'],'travel_min':travel_stats[pid]['travel_min'],
            'distance_m':round(travel_stats[pid]['distance_m'],3)} for pid,policy in travel_policy.items()]
        result['limits'].append('v2.11 opt-in workforce travel reserves named workers for user-assumed route durations between stations; station changes can delay job starts. Distances, path associations and speeds are declared, not observed or safety validated. No work breaks, fatigue or passage safety. Travel is billed at stated labor rate.')
    if traffic:
        result['traffic_control']=[{'plant':pid,'regulated_trips':traffic_stats[pid]['regulated_trips'],
            'blocked_dispatches':traffic_stats[pid]['blocked_dispatches'],
            'traffic_wait_min':traffic_stats[pid]['traffic_wait_min'],
            'headway_min':policy['headway_min']} for pid,policy in traffic.items()]
        result['limits'].append('v2.11 optional exclusive, FIFO, single-lane corridor/crossing occupancy reserves each declared path/group for a whole carrier mission plus headway. This is a conservative DES capacity assumption, not dynamic collision avoidance, control-ready AGV routing or certified segregation.')
    if mixed_crossings:
        result['mixed_crossings']=[{'plant':pid,'crossings':len(rows),
            'pedestrian_blocks':mixed_stats[pid]['pedestrian_blocks'],
            'pedestrian_wait_min':mixed_stats[pid]['pedestrian_wait_min'],
            'carrier_blocks':mixed_stats[pid]['carrier_blocks'],
            'pedestrian_reservations':mixed_stats[pid]['pedestrian_reservations'],
            'carrier_reservations':mixed_stats[pid]['carrier_reservations']} for pid,rows in mixed_crossings.items()]
        result['limits'].append('v2.12 explicit pedestrian/vehicle crossing locks affect simulated dispatch and worker availability. Whole-route reservations and vehicle-first scheduling at the same simulated minute are conservative assumptions; NO collision, turning, risk, signalling, emergency-stop, or industrial safety certification is provided.')
    if slots:
        result['machine_slots']=[{'station':sid,'slot':i,'asset':row['asset'],**{k:slot_stats[sid,i][k] for k in ('started','completed','rejected','busy_min')},'utilization_pct':round(100*slot_stats[sid,i]['busy_min']/end,2)} for sid,rows in slots.items() for i,row in enumerate(rows)]
        result['limits'].append('Explicit machine slots share operation recipe, cycle time and labor; per-slot outages prevent starts, without interruptions. MRP remains nominal. Unassigned slots still contribute logical capacity.')
    if p.get('buffer_access'):
        result['buffer_access']=[{'buffer':bid,**e,'closing':stock[bid],'capacity':m['buffers'][bid]['capacity']} for bid,e in p['buffer_access'].items()]
    if outages:result['limits'].append('Planned station outages block starts that would overlap an outage; no interruption of active jobs.')
    if demand_release:result['limits'].append('Explicit station demand caps assume one started unit per customer unit, with explicitly configured scrap credit sources; no automatic downstream allocation.')
    if spatial:
        result['spatial_routes']=list(spatial.values())
        result['limits'].append('Configured same-hall routes use recalculated static aisle distance, travel speed and handling time; other geometry remains visual-only.')
    if recovery:
        result['recovery']={'events':recovery_rows,'authorized':recovery_total,'uncovered':dict(recovery_uncovered),'limits':'Gross replacement of actual scrap only; no inventory netting, rework replacement or rolling MRP. Bounded to 100000 additional authorizations.'}
        result['limits'].append(result['recovery']['limits'])
    if consolidation:result['limits'].append('Route consolidation uses dispatch review age, not exact inventory arrival time.')
    if 'engineering' in p:
        from .release import financial
        result['financial']=financial(p,result)
    from .cost_basis import cost_basis
    result['cost_basis']=cost_basis(p,result)
    from .release import operational_metrics
    result['analytics']=operational_metrics(p,result)
    return result
