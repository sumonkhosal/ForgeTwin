"""Independent identity-level material location replay for fictional enterprise runs."""
from collections import Counter, defaultdict


def audit(report, network):
    end=report['config']['days']*1440
    tokens=report['tokens']; events=[]; seq=0; errors=[]; counts=Counter()
    def err(ref,why): errors.append({'ref':str(ref),'reason':why})
    def ev(t,priority,tid,source,dest,ref):
        nonlocal seq
        seq+=1
        if not isinstance(t,int) or not 0<=t<=end:err(ref,'event outside horizon');return
        events.append((t,priority,seq,tid,source,dest,ref))
    po={f"PO-{p['id']:05d}":p for p in report['purchases']}
    receipt_count=Counter()
    for tid,t in tokens.items():
        if t['source']=='opening stock':
            if t['parents'] or t['t']!=0 or t['sku'] not in network.SUPPLIERS:err(tid,'invalid opening identity')
            ev(t['t'],0,tid,None,t['sku'],'OPEN')
        elif t['source'] in po:
            p=po[t['source']];receipt_count[t['source']]+=1
            if p['status']!='received' or t['sku']!=p['buffer'] or t['t']!=p['arrival'] or t['parents']:err(tid,'invalid purchased identity')
            ev(t['t'],0,tid,None,t['sku'],t['source'])
    for ref,p in po.items():
        if receipt_count[ref]!=(p['qty'] if p['status']=='received' else 0):err(ref,'receipt count differs from PO quantity')
    output_owner={}; inputs_used=Counter(); job_ids=set()
    terminal=set(network.TERMINAL)
    for j in report['jobs']:
        ref=f"WO-{j['id']:06d}"; stage=network.STAGES[j['stage']]
        if j['id'] in job_ids:err(ref,'duplicate work order')
        job_ids.add(j['id'])
        if len(stage['inputs'])!=len(j['inputs']) or j['start']>=j['end']:err(ref,'invalid work order inputs or interval')
        for b,tid in zip(stage['inputs'],j['inputs']):
            inputs_used[tid]+=1;ev(j['start'],4,tid,b,'WIP:'+ref,ref)
            if j['status']!='active':ev(j['end'],0,tid,'WIP:'+ref,'consumed',ref)
        if j['status']=='active':
            if j['output'] is not None or j['end']<=end:err(ref,'invalid active work order')
            continue
        if j['status']=='scrap':
            if j['output'] is not None:err(ref,'scrap produced identity')
            continue
        tid=j['output'];t=tokens.get(tid)
        if not t or t['parents']!=j['inputs'] or t['source']!=j['stage'] or t['t']!=j['end'] or t['sku']!=j['out_buffer']:
            err(ref,'output does not match work order')
        if tid in output_owner:err(ref,'duplicate output identity')
        output_owner[tid]=ref
        ev(j['end'],0,tid,None,'delivered' if j['out_buffer'] in terminal else 'WAIT:'+ref,ref)
    for tid,t in tokens.items():
        if t['source']!='opening stock' and t['source'] not in po and tid not in output_owner:err(tid,'no source operation')
    for tid,n in inputs_used.items():
        if n>1:err(tid,'identity issued to multiple work orders')
    # Completion -> local carrier -> store. Waiting outputs remain in WAIT until dispatched.
    for h in report['local_handling']:
        ref=f"WO-{h['job']:06d}"; carrier=f"LOCAL-{h['id']:06d}"
        j=report['jobs'][h['job']]
        if j['output']!=h['token'] or j['out_buffer']!=h['buffer'] or not j['end']<=h['departure']<h['arrival']:err(carrier,'invalid local move')
        ev(h['departure'],3,h['token'],'WAIT:'+ref,carrier,carrier)
        if h['status']=='arrived':ev(h['arrival'],1,h['token'],carrier,h['buffer'],carrier)
    for s in report['shipments']:
        ref=f"SH-{s['id']:06d}";route=network.ROUTES[s['route']]
        if s['qty']!=len(s['tokens']) or s['qty']>route['capacity'] or not s['departure']<s['arrival']<=s['return']:err(ref,'invalid shipment interval or load')
        for tid in s['tokens']:
            ev(s['departure'],2,tid,route['source'],ref,ref)
            if s['status']=='arrived':ev(s['arrival'],1,tid,ref,route['destination'],ref)
    pos={};idx=0;events.sort();snapshot_checks=0;store_totals=Counter()
    def apply(e):
        t,_,_,tid,src,dst,ref=e
        if tid not in tokens or pos.get(tid)!=src:err(ref,f'{tid}: expected {src}, found {pos.get(tid)}')
        old=pos.get(tid)
        if old in report['capacities']:store_totals[old]-=1
        pos[tid]=dst
        if dst in report['capacities']:store_totals[dst]+=1
        counts['identity_events']+=1
    for snap in report['snapshots']:
        while idx<len(events) and events[idx][0]<=snap['t']:
            apply(events[idx]);idx+=1
        for k,q in snap['stock'].items():
            snapshot_checks+=1
            if store_totals[k]!=q:err(f"{snap['t']}:{k}",'identity replay inventory mismatch')
    while idx<len(events):apply(events[idx]);idx+=1
    # Each delivered identity must have a final acceptance ancestor and terminal job.
    for d in report['deliveries']:
        tid=d['id']; ancestry=set(); todo=[tid]; quality=False
        while todo:
            i=todo.pop()
            if i in ancestry:continue
            ancestry.add(i);v=tokens.get(i)
            if v is None:err(tid,'missing ancestor');continue
            if v['source'] in ('Q10','Q30') and v['sku']=='finished':quality=True
            for parent in v['parents']:
                if parent in tokens and tokens[parent]['t']>v['t']:err(i,'parent created after output')
                todo.append(parent)
        if not quality or pos.get(tid)!='delivered' or tid not in output_owner or tokens[tid]['t']!=d['delivered_t']:err(tid,'missing final quality gate or terminal record')
        counts['delivered_genealogies']+=1
    return {'identity_events':counts['identity_events'],'snapshot_checks':snapshot_checks,
            'delivered_genealogies':counts['delivered_genealogies'],'errors':errors,
            'scope':'Identity locations and modeled acceptance records only; not physical or regulatory certification.'}
