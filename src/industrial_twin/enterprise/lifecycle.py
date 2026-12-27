"""v0.82–0.85: bounded simulation experiments, warehouse evidence and service flow.
All parameters are fictional scenarios; no commercial transactions or physical control.
"""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import heapq
import random
from .mrp import build as build_mrp
from .plm import make_revision, digest
from .operations import demand_at

DAY=1440

def validate_options(c, n):
    if 'mrp_execution' in c and type(c['mrp_execution']) is not bool:
        raise ValueError('mrp_execution must be boolean')
    if 'production_execution' in c and (type(c['production_execution']) is not bool or (c['production_execution'] and not c.get('mrp_execution'))):raise ValueError('Production execution requires MRP purchasing')
    p=c.get('carrier_policy',{})
    if not isinstance(p,dict) or not set(p)<=set(n.PLANTS):raise ValueError('Unknown carrier plant')
    for v in p.values():
        if not isinstance(v,dict) or set(v)!={'positions','move_min'} or type(v['positions']) is not int or not 1<=v['positions']<=12 or type(v['move_min']) is not int or not 1<=v['move_min']<=60:
            raise ValueError('Carrier positions 1–12; move time 1–60 minutes')

def carrier(c,p):
    v=c.get('carrier_policy',{}).get(p,{})
    return v.get('positions',4 if p=='assembly' else 2),v.get('move_min',6 if p in ('assembly','body','paint') else 4)

def prepare(sim,n):
    """Forecast demand is known to the scenario; no hindsight from actual execution."""
    if not sim.c.get('mrp_execution'):return
    orders=[];prior=0
    for day in range(sim.c['days']):
        count=demand_at(sim.c,day)
        ex=round((prior+count)*sim.c['export_pct']/100)-round(prior*sim.c['export_pct']/100) if 'classic' not in n.SCHEMA else round(count*sim.c['export_pct']/100)
        prior+=count
        for ch,num in [('EU',count-ex),('PE',ex)]:
            orders.extend({'t':day*DAY+360,'channel':ch} for _ in range(num))
    rev=make_revision(n)
    plan=build_mrp({'config':sim.c,'customer_orders':orders},n,{'revision':rev,'run_binding':'scenario-opening'},sim.initial)
    if plan['errors']:raise ValueError('MRP release plan failed reconciliation')
    if sim.c.get('production_execution'):
        from .release import Release
        sim.release=Release(sim,n,plan['orders'])
    sim.planned_buy=defaultdict(deque)
    sim.release_log=[]
    for o in sorted(plan['orders'],key=lambda o:(o['release'],o['id'])):
        if o['kind']!='Buy':continue
        sim.planned_buy[o['buffer']].append({**o,'remaining':o['qty']})
        if o['release']<sim.end:sim.push(max(0,o['release']),'purchase_review')

def purchase_lots(sim,k):
    """Yield capacity-limited lots; reserve immediately in the existing PO path."""
    if not sim.c.get('mrp_execution'):
        position=len(sim.inv[k])+sim.res[k]
        if position<=sim.c['reorder_point']:
            qty=min(sim.free(k),max(0,sim.c['reorder_target']-position))
            if qty:yield qty,{}
        return
    q=sim.planned_buy[k]
    while q and q[0]['release']<=sim.t and sim.free(k)>0:
        o=q[0];qty=min(o['remaining'],sim.free(k));o['remaining']-=qty
        yield qty,{'planned_order':o['id'],'planned_release':o['release'],'planned_due':o['due']}
        if not o['remaining']:q.popleft()

def warehouse(report,n):
    rows=[];errors=[];snaps=report['snapshots']
    for b,cap in sorted(report['capacities'].items()):
        vals=[s['stock'][b]+s['reserved'].get(b,0) for s in snaps]
        if any(x<0 or x>cap for x in vals):errors.append('capacity '+b)
        rows.append({'buffer':b,'plant':n.BUFFERS[b]['plant'],'capacity':cap,'end_stock':snaps[-1]['stock'][b],'end_reserved':snaps[-1]['reserved'].get(b,0),'peak_committed_sample':max(vals),'mean_committed_pct':round(100*sum(vals)/len(vals)/cap,2),'full_samples':sum(x==cap for x in vals),'empty_samples':sum(s['stock'][b]==0 for s in snaps)})
    handling=[]; horizon=report['config']['days']*DAY
    for p in n.PLANTS:
        slots,move=carrier(report['config'],p);m=report['handling_metrics'].get(p,{})
        h=[x for x in report['local_handling'] if x['plant']==p];events=[]
        for x in h:
            events.extend([(x['departure'],1),(x['arrival'],-1)])
            if x['arrival']-x['departure']!=move:errors.append('move duration '+p)
        active=0
        for _,delta in sorted(events):
            active+=delta
            if not 0<=active<=slots:errors.append('carrier overlap '+p)
        handling.append({'plant':p,'positions':slots,'move_min':move,'moves':len(h),'waiting_at_end':sum(x['plant']==p for x in report['local_handling_waiting']),'mean_queue_min':round(sum(x['departure']-x['queued'] for x in h)/max(1,len(h)),2),'busy_pct':round(100*m.get('carrier_busy_min',0)/(horizon*slots),2)})
    return {'buffers':rows,'handling':handling,'errors':errors,'scope':'Hourly samples, including reservations; no rack geometry, bin-level slotting or physical vehicle routing.'}

def service(report,n):
    """Separate reverse-logistics discrete-event model, bounded by forward run horizon."""
    end=report['config']['days']*DAY; rng=random.Random(report['config']['seed']+829114)
    # Service SKU is a modeled commercial kit, not a verified physical replacement part.
    sku=sorted(n.SUPPLIERS)[0]; unit=n.SUPPLIERS[sku]['cost_eur'];lead=round(n.SUPPLIERS[sku]['lead_h']*60)
    stock=4;opening=stock;receipts=used=outstanding=0;free=[0,0];cases=[];pos=[];ledger=[];events=[];seq=0;waiting=deque();errors=[]
    def push(t,kind,i):
        nonlocal seq
        seq+=1;heapq.heappush(events,(t,seq,kind,i))
    for d in sorted(report['deliveries'],key=lambda x:(x['delivered_t'],x['id'])):
        if rng.random()>=.05:continue
        opened=d['delivered_t']+7*DAY
        if opened>end:continue
        outcome='repair' if rng.random()<.8 else 'retire'
        i=len(cases);cases.append({'id':f'RMA-{i+1:05d}','unit':d['id'],'order':d['order'],'opened':opened,'return_received':None,'repair_start':None,'repair_end':None,'closed':None,'outcome':outcome,'status':'awaiting return','spare':sku if outcome=='repair' else None});push(opened+DAY,'return',i)
    while events and events[0][0]<=end:
        t,_,kind,i=heapq.heappop(events)
        if kind=='return':
            x=cases[i];x['return_received']=t;x['status']='waiting inspection';waiting.append(i)
        elif kind=='receipt':
            p=pos[i];stock+=p['qty'];receipts+=p['qty'];outstanding-=p['qty'];p['status']='received';ledger.append({'t':t,'qty':p['qty'],'ref':p['id'],'stock':stock})
        elif kind=='finish':
            x=cases[i];x['repair_end']=t;x['status']='return shipment' if x['outcome']=='repair' else 'retired'
            if x['outcome']=='repair':push(t+DAY,'close',i)
            else:x['closed']=t
        else:cases[i]['closed']=t;cases[i]['status']='returned to customer'
        # FIFO inspection and repair, two bays, a single modeled spare per repair.
        while waiting and min(free)<=t:
            j=waiting[0];x=cases[j]
            if x['outcome']=='repair' and not stock:
                x['status']='waiting spare';break
            waiting.popleft();slot=min(range(len(free)),key=lambda s:free[s]);duration=240 if x['outcome']=='repair' else 60
            x.update(repair_start=t,bay=slot+1,status='in service');free[slot]=t+duration
            if x['outcome']=='repair':
                stock-=1;used+=1;ledger.append({'t':t,'qty':-1,'ref':x['id'],'stock':stock})
            push(t+duration,'finish',j)
        if waiting and stock+outstanding<4:
            qty=8-stock-outstanding;p={'id':f'SPO-{len(pos)+1:04d}','sku':sku,'ordered':t,'arrival':t+max(1,lead),'qty':qty,'cost_eur':round(qty*unit,2),'status':'ordered'};pos.append(p);outstanding+=qty;push(p['arrival'],'receipt',len(pos)-1)
    if stock!=opening+receipts-used or stock<0 or stock+outstanding>8:errors.append('spare conservation')
    if len({x['unit'] for x in cases})!=len(cases):errors.append('duplicate returned identity')
    return {'cases':cases,'purchases':pos,'ledger':ledger,'summary':{'opened':len(cases),'closed':sum(x['closed'] is not None for x in cases),'repaired_returned':sum(x['status']=='returned to customer' for x in cases),'retired':sum(x['status']=='retired' for x in cases),'opening_spares':opening,'received_spares':receipts,'issued_spares':used,'end_spares':stock,'outstanding_spares':outstanding,'purchase_eur':sum(x['cost_eur'] for x in pos)},'errors':errors,'scope':'Illustrative 5% seeded returns after 7 days; 1 day transit each direction; two service bays, 80% repair/20% retirement, separate 4 opening/8 maximum spare kits. No forward-stock or financial-accounting feedback.'}

def release_audit(report,mrp):
    planned={o['id']:o for o in mrp['orders'] if o['kind']=='Buy'}
    for recovery in report.get('planned_execution',{}).get('recoveries',[]):
        planned.update({o['id']:o for o in recovery['orders'] if o['kind']=='Buy'})
    released=Counter();errors=[]
    for p in report['purchases']:
        ref=p.get('planned_order')
        if not report['config'].get('mrp_execution'):
            if ref:errors.append('Unexpected planned purchase reference')
            continue
        o=planned.get(ref)
        if not o or o['buffer']!=p['buffer'] or p['ordered']<max(0,o['release']) or p['planned_due']!=o['due'] or p['planned_release']!=o['release']:errors.append('Invalid purchase release '+str(ref))
        else:released[ref]+=p['qty']
    rows=[]
    for ref,o in planned.items():
        if released[ref]>o['qty']:errors.append('Over-release '+ref)
        rows.append({'proposal':ref,'buffer':o['buffer'],'release':o['release'],'due':o['due'],'qty':o['qty'],'released':released[ref],'remaining':o['qty']-released[ref]})
    return {'enabled':bool(report['config'].get('mrp_execution')),'rows':rows,'errors':errors,'scope':'Optional nominal MRP purchasing only; real capacity, supplier scheduling and reservations constrain release. Recovery orders, where enabled, are separately authorized.'}

def optimize(config,n):
    """Evaluate a small reproducible coupled design set on full actual DES runs."""
    c=n.validate(config);variants=[('Current',deepcopy(c))]
    for label,changes in [('Staff + storage',{'labor_multiplier':min(2,c['labor_multiplier']*1.25),'buffer_multiplier':min(2,c['buffer_multiplier']*1.25)}),('Lean stock + faster handling',{'reorder_target':max(1,round(c['reorder_target']*.8)),'reorder_point':min(round(c['reorder_point']*.75),max(1,round(c['reorder_target']*.8))),'carrier_policy':{p:{'positions':min(12,carrier(c,p)[0]+1),'move_min':max(1,round(carrier(c,p)[1]*.8))} for p in n.PLANTS}}),('MRP purchasing + staff',{'mrp_execution':True,'labor_multiplier':min(2,c['labor_multiplier']*1.25)})]:
        variants.append((label,n.validate({**deepcopy(c),**changes})))
    rows=[]
    for label,cfg in variants:
        r=n.simulate(cfg);s=r['summary'];avg=sum(sum(x['stock'].values())+sum(x['reserved'].values()) for x in r['snapshots'])/len(r['snapshots'])
        rows.append({'label':label,'config':cfg,'fingerprint':r['fingerprint'],'delivered':s['delivered'],'backlog':s['backlog'],'cost_eur':s['cost']['total_modeled_eur'],'mean_committed_kits':round(avg,2),'lead_h':s['mean_delivered_lead_h'],'identity_errors':s['identity_balance_errors']})
    def dominates(a,b):
        x=(-a['delivered'],a['cost_eur'],a['mean_committed_kits']);y=(-b['delivered'],b['cost_eur'],b['mean_committed_kits']);return all(i<=j for i,j in zip(x,y)) and any(i<j for i,j in zip(x,y))
    for a in rows:a['pareto']=not any(dominates(b,a) for b in rows)
    return {'rows':rows,'scope':'Four deterministic coupled scenarios, same demand and seed. Pareto objectives: maximize deliveries, minimize modeled commitments and average committed kit positions. No global optimum, capital-cost or multi-seed claim.'}
