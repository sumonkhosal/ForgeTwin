"""ForgeTwin fictional classic-car network. Minutes, integer kit quantities, EUR.
Offline discrete-event reference model; no OEM production data or hardware outputs.
"""
from __future__ import annotations
from collections import Counter, deque
from copy import deepcopy
import hashlib, heapq, json, math, random
from . import industry_catalog as industry

SCHEMA='forgetwin-classic-car-network-1'
PLANTS={
 'engine':('Hannover','Engine manufacturing',12), 'gear':('Kassel','Transmission manufacturing',10),
 'axle':('Braunschweig','Axles and suspension',10), 'press':('Wolfsburg','Press shop',10),
 'body':('Wolfsburg','Body-in-white',14), 'paint':('Wolfsburg','Paint shop',10),
 'assembly':('Wolfsburg','Chassis & final assembly',24), 'quality':('Wolfsburg','Testing & dispatch',12),
 'port':('Emden','Export terminal',4), 'dealer_eu':('Regional distribution','European PDI & delivery',5),
 'dealer_ex':('Overseas distribution','Overseas PDI & delivery',5)}
# stage id, location, name, machine kind, input buffer(s), output buffer, minutes, parallel positions, workers/position, kW/position
ROWS=[
 ('E10','engine','Crankcase machining','cnc',['castings'],'case',24,3,1,22),
 ('E20','engine','Rotating assembly & long block','bench',['case','engine_parts'],'longblock',30,4,2,4),
 ('E30','engine','Engine dress & test','test',['longblock'],'engines',20,3,1,18),
 ('G10','gear','Housing machining','cnc',['gear_castings'],'housing',20,3,1,19),
 ('G20','gear','Gear cutting & shaft set','lathe',['gear_steel'],'gearset',30,4,1,17),
 ('G30','gear','Transaxle assembly & test','bench',['housing','gearset','bearings'],'gearboxes',26,4,2,7),
 ('A10','axle','Beam fabrication & welding','weld',['axle_steel'],'beam',18,3,1,21),
 ('A20','axle','Axle & brake assembly','bench',['beam','brake_kit'],'axles',25,4,2,5),
 ('P10','press','Body panel stamping','press',['body_steel'],'panels',10,2,2,90),
 ('P20','press','Floorpan & tunnel forming','press',['pan_steel'],'pans',12,2,2,85),
 ('B10','body','Subassembly joining','weld',['panels_at_body'],'subshell',24,3,1,25),
 ('B20','body','Framing & body inspection','weld',['subshell'],'bare_shell',26,4,2,28),
 ('T10','paint','Pretreatment','tank',['bare_at_paint','paint_chem'],'prepared',40,5,1,12),
 ('T20','paint','Primer / topcoat application','paint',['prepared'],'coated',22,3,1,30),
 ('T30','paint','Curing oven dwell','oven',['coated'],'painted_shell',90,12,0,15),
 ('C10','assembly','Platform welding','weld',['pans_at_assembly'],'platform',21,3,1,25),
 ('C20','assembly','Rolling chassis & drivetrain','bench',['platform','engine_at_assembly','gearbox_at_assembly','axle_at_assembly','wheel_kit'],'rolling_chassis',32,4,2,8),
 ('C30','assembly','Body trim, wiring & glazing','bench',['paint_at_assembly','trim_kit'],'trimmed_shell',35,5,2,5),
 ('C40','assembly','Body-to-platform marriage','lift',['rolling_chassis','trimmed_shell'],'married',18,3,2,8),
 ('C50','assembly','Final assembly & fluids','bench',['married','final_kit'],'untested',24,4,2,6),
 ('Q10','quality','Rolling-road / leak inspection','test',['untested_at_quality'],'finished',18,3,1,15),
 ('Q20','quality','Quality rework','bench',['rework'],'repaired',45,2,2,6),
 ('Q30','quality','Retest','test',['repaired'],'finished',15,1,1,15),
 ('D10','dealer_eu','Pre-delivery inspection','bench',['eu_inbound'],'delivered_eu',24,3,1,4),
 ('D20','dealer_ex','Pre-delivery inspection','bench',['ex_inbound'],'delivered_ex',24,3,1,4),
]
STAGES={r[0]:dict(zip(('id','plant','name','kind','inputs','output','minutes','machines','workers','kw'),r)) for r in ROWS}
# supplier input: destination buffer, supplier category, plant, lead hours, assumed EUR per kit
SUPPLIERS={r[0]:dict(zip(('buffer','supplier','plant','lead_h','cost_eur'),r)) for r in [
 ('castings','Foundry','engine',30,225),('engine_parts','Precision powertrain supplier','engine',42,380),
 ('gear_castings','Foundry','gear',30,95),('gear_steel','Steel & forgings','gear',36,105),('bearings','Bearing supplier','gear',36,75),
 ('axle_steel','Steel & forgings','axle',30,88),('brake_kit','Brake supplier','axle',42,135),
 ('body_steel','Steel service centre','press',36,310),('pan_steel','Steel service centre','press',36,160),
 ('paint_chem','Coatings supplier','paint',24,125),('wheel_kit','Wheel and tyre supplier','assembly',30,220),
 ('trim_kit','Glass / electrical / trim suppliers','assembly',48,395),('final_kit','Fasteners / fluids / exterior supplier','assembly',24,145)]}
# route id, from buffer, to buffer, from plant, to plant, mode, lead minutes (incl handling), interval min, batch capacity, fleet, EUR/dispatch
ROUTES={r[0]:dict(zip(('id','source','destination','from_plant','to_plant','mode','lead_min','interval_min','capacity','fleet','cost_eur'),r)) for r in [
 ('EG','engines','engine_at_assembly','engine','assembly','truck',110,180,30,2,185),
 ('GG','gearboxes','gearbox_at_assembly','gear','assembly','truck',220,240,40,3,300),
 ('AG','axles','axle_at_assembly','axle','assembly','truck',80,180,36,2,140),
 ('PB','panels','panels_at_body','press','body','tugger',12,30,8,2,14),
 ('PC','pans','pans_at_assembly','press','assembly','tugger',15,30,8,2,15),
 ('BT','bare_shell','bare_at_paint','body','paint','carrier',15,30,8,2,15),
 ('TA','painted_shell','paint_at_assembly','paint','assembly','carrier',15,30,8,2,15),
 ('AQ','untested','untested_at_quality','assembly','quality','carrier',10,30,8,2,12),
 ('EU','finished','eu_inbound','quality','dealer_eu','car carrier',480,360,18,4,650),
 ('PE','finished','port_stock','quality','port','rail',420,720,32,2,1250),
 ('EX','port_stock','ex_inbound','port','dealer_ex','RoRo',10080,1440,40,8,5400)]}
BUFFER_PLANT={k:v['plant'] for k,v in SUPPLIERS.items()}
for s in STAGES.values(): BUFFER_PLANT[s['output']]=s['plant']
for r in ROUTES.values(): BUFFER_PLANT[r['destination']]=r['to_plant']
BUFFER_PLANT['rework']='quality'
TERMINAL={'delivered_eu','delivered_ex'}
BUFFERS={k:dict(plant=p,capacity=(220 if k in SUPPLIERS else 100 if k in ('finished','port_stock','eu_inbound','ex_inbound') else 60),unit='component kit' if k not in ('finished','port_stock','eu_inbound','ex_inbound',*TERMINAL) else 'vehicle') for k,p in BUFFER_PLANT.items()}
DEFAULT={'schema':SCHEMA,'days':21,'demand_per_day':64,'export_pct':25,'seed':42,'shift_hours':16,'initial_kits':72,'reorder_point':90,'reorder_target':180,'buffer_multiplier':1.,'labor_multiplier':1.,'cycle_multiplier':{},'route_multiplier':{},'outages':[],'quality_fail_pct':4.,'retest_fail_pct':10.,'engine_scrap_pct':1.,'electricity_eur_kwh':.19,'labor_eur_hour':35.,'planning_mode':'demand','finished_target':24}

def number(v,name,lo,hi,integer=False):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi or (integer and type(v) is not int): raise ValueError(f'{name}: expected {"integer" if integer else "number"} in {lo}..{hi}')
    return v

def validate(config=None):
    if config is None: return deepcopy(DEFAULT)
    if not isinstance(config,dict) or (set(config)-{'supplier_policy','maintenance_policy','demand_schedule','upstream_policy','upstream_transport_policy','mrp_execution','carrier_policy','production_execution','industry_policy'})!=set(DEFAULT) or config['schema']!=SCHEMA: raise ValueError('Unsupported network configuration schema')
    c=deepcopy(config)
    from .operations import validate_policy,validate_calendar
    if 'supplier_policy' in c: validate_policy(c['supplier_policy'], SUPPLIERS)
    validate_calendar(c, STAGES, 180)
    for k,lo,hi in [('days',1,28),('demand_per_day',0,180),('export_pct',0,100),('seed',0,2**31-1),('shift_hours',8,24),('initial_kits',0,220),('reorder_point',0,220),('reorder_target',1,220),('finished_target',0,220)]: number(c[k],k,lo,hi,True)
    for k,lo,hi in [('buffer_multiplier',.5,2),('labor_multiplier',.25,2),('quality_fail_pct',0,100),('retest_fail_pct',0,100),('engine_scrap_pct',0,100),('electricity_eur_kwh',0,2),('labor_eur_hour',0,150)]: number(c[k],k,lo,hi)
    if c['planning_mode'] not in ('stock','demand'): raise ValueError('Unknown production release policy')
    if c['shift_hours'] not in (*range(8,19),24): raise ValueError('shift_hours must be 8–18 or 24 (continuous)')
    if c['reorder_point']>c['reorder_target']: raise ValueError('reorder point exceeds target')
    for k,keys,hi in [('cycle_multiplier',STAGES,4),('route_multiplier',ROUTES,5)]:
        if not isinstance(c[k],dict) or not set(c[k])<=set(keys): raise ValueError('Unknown stage or route')
        for i,v in c[k].items(): number(v,i,.25,hi)
    if not isinstance(c['outages'],list) or len(c['outages'])>30: raise ValueError('Invalid outage list')
    for o in c['outages']:
        if not isinstance(o,dict) or set(o)!={'stage','start_h','duration_h'} or o['stage'] not in STAGES: raise ValueError('Outage stage invalid')
        number(o['start_h'],'outage start',0,c['days']*24);number(o['duration_h'],'outage duration',.1,168)
    from .lifecycle import validate_options
    import sys
    validate_options(c,sys.modules[__name__])
    industry.validate(c,sys.modules[__name__])
    return c

def model():
    return {'schema':SCHEMA,'name':'FT Classic 1600 | Fictional production network','plants':[{'id':k,'location':v[0],'name':v[1],'workers_per_shift':v[2]} for k,v in PLANTS.items()], 'stages':list(STAGES.values()),'routes':list(ROUTES.values()),'buffers':BUFFERS,'suppliers':list(SUPPLIERS.values()),'config':deepcopy(DEFAULT),'industry_profile':industry.profile(SCHEMA),'units':{'time':'minute','materials':'integer kits / assemblies','cost':'EUR','geometry':'m'},'limits':['Fictional modernised Beetle-inspired architecture. No actual VW production figures.','One kit per required input; not an exploded engineering BOM or mass balance.','Assumed resources, cycle times, quality probabilities and transport lead times. No physical control.', 'Demand mode authorises marriage against released orders plus target stock; preceding processes are push-to-buffer. Reorder-point procurement, not full time-phased MRP.']}

class Simulation:
    def __init__(self,c):
        self.c=c;self.end=c['days']*1440;self.rng={k:random.Random(c['seed']+i*100003) for i,k in enumerate(STAGES)};self.t=0;self.seq=0;self.heap=[];self.id=0
        self.cap={k:max(1,int(v['capacity']*c['buffer_multiplier'])) for k,v in BUFFERS.items() if k not in TERMINAL}
        self.inv={k:deque() for k in self.cap};self.res=Counter();self.busy=Counter();self.staff=Counter();self.stage_slots={k:{} for k in STAGES};self.fleet={k:[] for k in ROUTES};self.active_ship={};self.active={};self.tokens={};self.created=Counter();self.consumed=Counter();self.scrap=Counter();self.bal=Counter();self.delivered=[];self.customer_orders=[];self.orders={'EU':deque(),'PE':deque()};self.order_by_token={};self.order_total=Counter();self.order_delivered=Counter();self.jobs=[];self.shipments=[];self.purchases=[];self.snapshots=[];self.events=[];self.events_n=Counter();self.metrics={k:Counter() for k in STAGES};self.route_metrics={k:Counter() for k in ROUTES};self.cost=Counter();self.max_inv=Counter();self.quality=Counter();self.outages={k:[] for k in STAGES};self.initial=Counter();self.incoming=Counter();self.handling=[];self.handle_queue={k:deque() for k in PLANTS};self.handle_active={};self.handling_busy=Counter();self.handling_metrics={k:Counter() for k in PLANTS}
        from .operations import maintenance_windows
        for o in maintenance_windows(c): self.outages[o['stage']].append((o['start'],o['end']))
        for k in self.inv:
            if k in SUPPLIERS:
                n=min(c['initial_kits'],self.cap[k]);self.initial[k]=n
                for _ in range(n): self.put(k,self.token(k,[],0,'opening stock'))
        for minute in range(0,self.end+1,60):self.push(minute,'snapshot')
        for day in range(c['days']):
            for t in (day*1440+6*60,day*1440+min(24,6+c['shift_hours'])*60): self.push(t,'calendar')
            self.push(day*1440+360,'orders')
            if c['shift_hours']<24:
                for s in STAGES.values():
                    if s['kind']!='oven':self.push(day*1440+min(1440,360+c['shift_hours']*60)-self.duration(s)+1,'calendar')
        for t in range(0,self.end,720):self.push(t,'purchase_review')
        for rid,r in ROUTES.items():
            for t in range(0,self.end,r['interval_min']): self.push(t,'departure',rid)
        for sid,windows in self.outages.items():
            for a,b in windows:
                self.push(a,'calendar');self.push(b,'calendar');self.push(max(0,a-self.duration(STAGES[sid])+1),'calendar')
        from .lifecycle import prepare
        import sys
        prepare(self,sys.modules[__name__])
    def push(self,t,kind,data=None):
        if 0<=t<=self.end: self.seq+=1;heapq.heappush(self.heap,(t,self.seq,kind,data))
    def log(self,kind,**d):
        self.events_n[kind]+=1
        # Complete individual jobs, shipments, purchases, genealogy provided separately; bounded human log.
        if kind in ('delivery','scrap','rework','order','purchase','arrival','departure'):
            self.events.append({'t':self.t,'kind':kind,**d})
    def token(self,sku,parents,t,source):
        self.id+=1;i=f'FT-{self.id:07d}';self.tokens[i]={'sku':sku,'parents':parents,'t':t,'source':source};self.created[sku]+=1;return i
    def put(self,k,i):
        self.inv[k].append(i);self.max_inv[k]=max(self.max_inv[k],len(self.inv[k]));assert len(self.inv[k])+self.res[k]<=self.cap[k]
    def free(self,k):return self.cap[k]-len(self.inv[k])-self.res[k]
    def working(self,t):
        if self.c['shift_hours']==24:return True
        # A weekly calendar with a continuous daily staffed window, 7-day pilot operation.
        return 360<=t%1440<min(1440,360+self.c['shift_hours']*60)
    def available_window(self,s,t,d):
        if s['kind']!='oven' and (not self.working(t) or (self.c['shift_hours']<24 and t%1440+d>min(1440,360+self.c['shift_hours']*60))):return 'shift'
        if any(t<b and t+d>a for a,b in self.outages[s['id']]):return 'outage'
        return None
    def duration(self,s):return industry.duration(self.c,s)
    def reason(self,s):
        k=s['id'];d=self.duration(s)
        if self.busy[k]>=s['machines']:return 'busy'
        why=self.available_window(s,self.t,d)
        if why:return why
        if self.staff[s['plant']]+s['workers']>max(1,int(PLANTS[s['plant']][2]*self.c['labor_multiplier'])):return 'labor'
        if k=='C40' and self.c['planning_mode']=='demand' and self.metrics[k]['started']-self.scrap['Q30']>=sum(self.order_total.values())+self.c['finished_target']:return 'release_wait'
        if getattr(self,'release',None) and k not in ('Q20','Q30') and not self.release.available('Make',k,self.t):return 'release_wait'
        if any(not self.inv[b] for b in s['inputs']):return 'starved'
        if s['output'] not in TERMINAL and self.free(s['output'])<=0:return 'blocked'
        if k=='Q10' and self.free('rework')<=0:return 'blocked'
        return 'ready'
    def account(self,delta):
        for k,s in STAGES.items():
            busy=self.busy[k];m=self.metrics[k];m['busy_machine_min']+=busy*delta;m['staff_min']+=busy*s['workers']*delta;m['energy_kwh']+=busy*s['kw']*delta/60
            reason=self.reason(s);m[reason+'_machine_min']+=(s['machines']-busy)*delta
        for p in PLANTS:self.handling_metrics[p]['carrier_busy_min']+=self.handling_busy[p]*delta
        for r,active in self.fleet.items(): self.route_metrics[r]['fleet_busy_min']+=sum(x>self.t for x in active)*delta # exact expiry events provided
    def start(self,s):
        k=s['id'];d=self.duration(s);out=s['output'];bad=False
        if k=='Q10' and self.rng[k].random()<self.c['quality_fail_pct']/100:out='rework';bad=True
        if k=='Q30' and self.rng[k].random()<self.c['retest_fail_pct']/100:out=None;bad=True
        if k=='E30' and self.rng[k].random()<self.c['engine_scrap_pct']/100:out=None;bad=True
        g=industry.gate(self.c,k)
        if g is not None and self.rng[k].random()<g['reject_pct']/100:out=None;bad=True
        ids=[self.inv[b].popleft() for b in s['inputs']]
        # Components leave stores and become active work in progress; output created only at finish.
        if out is not None and out not in TERMINAL:self.res[out]+=1
        slot=next(i for i in range(s['machines']) if i not in self.stage_slots[k]);j=len(self.jobs)
        job={'id':j,'stage':k,'slot':slot,'start':self.t,'end':self.t+d,'inputs':ids,'output':None,'out_buffer':out,'status':'active','rejected':bad}
        if g is not None:job['industry_gate']=dict(g)
        if getattr(self,'release',None) and k not in ('Q20','Q30'):job['plan_bindings']=self.release.take('Make',k,1)
        self.jobs.append(job);self.active[j]=job;self.stage_slots[k][slot]=j;self.busy[k]+=1;self.staff[s['plant']]+=s['workers'];self.metrics[k]['started']+=1;self.push(self.t+d,'finish',j)
    def finish(self,j):
        job=self.active.pop(j);k=job['stage'];s=STAGES[k];out=job['out_buffer'];parents=job['inputs'];self.busy[k]-=1;self.staff[s['plant']]-=s['workers'];del self.stage_slots[k][job['slot']];self.metrics[k]['completed']+=1
        for i in parents:self.consumed[self.tokens[i]['sku']]+=1
        if out is None:
            self.quality['scrap']+=1;self.scrap[k]+=1;job['status']='scrap';self.log('scrap',stage=k,inputs=parents)
            if getattr(self,'release',None):self.release.recover(job)
            return
        i=self.token(out,parents,self.t,k);job['output']=i;job['status']='completed'
        if out=='rework':self.quality['rework']+=1;self.log('rework',stage=k,token=i)
        if out in TERMINAL:
            # Preserve vehicle order through the one-input delivery transformation.
            order=self.order_by_token.pop(parents[0]);self.order_delivered[order['channel']]+=1;record={'id':i,'vehicle':order['vehicle'],'order':order['id'],'channel':order['channel'],'order_t':order['t'],'delivered_t':self.t,'lead_min':self.t-order['t']};self.delivered.append(record);order['delivered_t']=self.t;order['delivery_id']=i;self.log('delivery',**record)
        else:
            # Keep output reserved while it waits for a shared local carrier and arrives.
            self.handle_queue[s['plant']].append({'token':i,'job':j,'plant':s['plant'],'buffer':out,'queued':self.t})
    def dispatch_handling(self):
        for p,q in self.handle_queue.items():
            # Two carriers per small department, four in final assembly; assumed 4–6 min per move.
            from .lifecycle import carrier
            limit,move_min=carrier(self.c,p)
            while q and self.handling_busy[p]<limit:
                r=q.popleft();r.update(id=len(self.handling),departure=self.t,arrival=self.t+move_min,status='in_transit');self.handling.append(r);self.handle_active[r['id']]=r;self.handling_busy[p]+=1;self.handling_metrics[p]['moves']+=1;self.handling_metrics[p]['queue_min']+=self.t-r['queued'];self.push(r['arrival'],'handle_arrive',r['id'])
    def handling_arrive(self,i):
        r=self.handle_active.pop(i);r['status']='arrived';self.handling_busy[r['plant']]-=1;self.res[r['buffer']]-=1;self.put(r['buffer'],r['token']);self.jobs[r['job']]['ready_t']=self.t
    def purchase(self):
        from .lifecycle import purchase_lots
        from .operations import schedule
        for k,s in SUPPLIERS.items():
            for qty,binding in purchase_lots(self,k):
                timing=schedule(self,k,s,qty);self.res[k]+=qty;arr=timing['arrival'];p={'id':len(self.purchases),'buffer':k,'ordered':self.t,'arrival':arr,'qty':qty,'cost_eur':qty*s['cost_eur'],'status':'ordered',**timing,**binding};self.purchases.append(p);self.cost['purchased_eur']+=p['cost_eur'];self.push(arr,'purchase_arrive',p['id']);self.log('purchase',buffer=k,qty=qty,arrival=arr)
    def purchase_arrive(self,j):
        p=self.purchases[j];k=p['buffer'];self.res[k]-=p['qty'];p['status']='received'
        for _ in range(p['qty']):self.put(k,self.token(k,[],self.t,f'PO-{j:05d}'))
        self.incoming[k]+=p['qty'];self.log('arrival',buffer=k,qty=p['qty'])
    def demand(self):
        from .operations import demand_at
        n=demand_at(self.c,self.t//1440);ex=round(n*self.c['export_pct']/100)
        for ch,count in [('EU',n-ex),('PE',ex)]:
            for _ in range(count):
                self.order_total[ch]+=1; order={'id':f'{ch}-{self.order_total[ch]:05d}','t':self.t,'channel':ch}; self.orders[ch].append(order); self.customer_orders.append(order)
        self.log('order',qty=n)
    def depart(self,rid):
        r=ROUTES[rid];f=self.fleet[rid];f[:]=[x for x in f if x>self.t];src,dst=r['source'],r['destination']
        if len(f)>=r['fleet']:self.route_metrics[rid]['fleet_missed']+=1;return
        qty=min(len(self.inv[src]),self.free(dst),r['capacity'])
        if rid in self.orders:qty=min(qty,len(self.orders[rid]))
        if getattr(self,'release',None):qty=min(qty,self.release.available('Transfer',rid,self.t))
        if qty<=0 or industry.hold(self,rid,qty,src):return
        ids=[self.inv[src].popleft() for _ in range(qty)]
        if rid in self.orders:
            for i in ids:
                order=self.orders[rid].popleft();order['allocated_t']=self.t;order['vehicle']=i;self.order_by_token[i]=order
        lead=max(1,round(r['lead_min']*self.c['route_multiplier'].get(rid,1)));arrival=self.t+lead;ret=self.t+2*lead;f.append(ret);self.push(ret,'calendar');self.res[dst]+=qty
        j=len(self.shipments);ship={'id':j,'route':rid,'departure':self.t,'arrival':arrival,'return':ret,'tokens':ids,'qty':qty,'status':'in_transit'};
        if getattr(self,'release',None):ship['plan_bindings']=self.release.take('Transfer',rid,qty)
        self.shipments.append(ship);self.active_ship[j]=ship;self.push(arrival,'ship_arrive',j);self.route_metrics[rid]['departures']+=1;self.route_metrics[rid]['units_dispatched']+=qty;self.cost['transport_eur']+=r['cost_eur'];self.log('departure',route=rid,qty=qty,arrival=arrival)
    def ship_arrive(self,j):
        s=self.active_ship.pop(j);r=ROUTES[s['route']];dst=r['destination'];self.res[dst]-=s['qty'];s['status']='arrived'
        # Transport preserves identity and original SKU, no phantom production.
        for i in s['tokens']:self.put(dst,i)
        self.route_metrics[s['route']]['units_arrived']+=s['qty'];self.log('arrival',route=s['route'],qty=s['qty'])
    def snapshot(self):
        self.snapshots.append({'t':self.t,'stock':{k:len(v) for k,v in self.inv.items()},'reserved':dict(self.res),'busy':dict(self.busy),'reason':{k:self.reason(s) for k,s in STAGES.items()},'staff':dict(self.staff),'local_carriers':dict(self.handling_busy),'local_waiting':{k:len(v) for k,v in self.handle_queue.items()},'in_transit':{r:sum(x['qty'] for x in self.active_ship.values() if x['route']==r) for r in ROUTES},'delivered':len(self.delivered),'orders':sum(self.order_total.values()),'unallocated':sum(map(len,self.orders.values())),'finished':self.metrics['Q10']['completed']-self.quality['rework']+self.metrics['Q30']['completed']-self.scrap['Q30']})
    def run(self):
        while self.heap:
            t=self.heap[0][0];self.account(t-self.t);self.t=t;events=[]
            while self.heap and self.heap[0][0]==t:events.append(heapq.heappop(self.heap))
            # Finish/arrive before orders, replenishment and departures, then start downstream-first.
            priority={'finish':0,'ship_arrive':0,'purchase_arrive':0,'handle_arrive':0,'orders':1,'purchase_review':2,'departure':3,'calendar':4,'snapshot':5}
            for _,_,kind,d in sorted(events,key=lambda e:(priority[e[2]],e[1])):
                if kind=='finish':self.finish(d)
                elif kind=='ship_arrive':self.ship_arrive(d)
                elif kind=='purchase_arrive':self.purchase_arrive(d)
                elif kind=='handle_arrive':self.handling_arrive(d)
                elif kind=='orders':self.demand()
                elif kind=='purchase_review':self.purchase()
                elif kind=='departure':self.depart(d)
            if t<self.end:
                self.dispatch_handling()
                for s in reversed(list(STAGES.values())):
                    while self.reason(s)=='ready':self.start(s)
            if any(e[2]=='snapshot' for e in events):self.snapshot()
        # Physically present tokens = stores, in-process inputs, shipments, deliveries. Consumed inputs never reappear.
        live=Counter();seen=set()
        def count(i):
            assert i not in seen;seen.add(i);live[self.tokens[i]['sku']]+=1
        for inv in self.inv.values():
            for i in inv:count(i)
        for j in self.active.values():
            for i in j['inputs']:count(i)
        for s in self.active_ship.values():
            for i in s['tokens']:count(i)
        for q in self.handle_queue.values():
            for r in q:count(r['token'])
        for r in self.handle_active.values():count(r['token'])
        for d in self.delivered:count(d['id'])
        errors={k:self.created[k]-self.consumed[k]-live[k] for k in self.created if self.created[k]!=self.consumed[k]+live[k]}
        assert not errors,errors
        for k in self.inv:assert 0<=len(self.inv[k])+self.res[k]<=self.cap[k]
        for p in PLANTS:assert self.staff[p]<=max(1,int(PLANTS[p][2]*self.c['labor_multiplier']))
        # Stock at horizon plus committed work is deliberately not treated as delivered.
        stage_metrics=[]
        for k,s in STAGES.items():
            m=self.metrics[k];stage_metrics.append({'id':k,'plant':s['plant'],**dict(m),'utilization_pct':100*m['busy_machine_min']/(self.end*s['machines']),'available_capacity_pct':100*m['busy_machine_min']/max(1,self.end*s['machines']-m['shift_machine_min']-m['outage_machine_min'])})
        self.cost['opening_stock_eur']=sum(n*SUPPLIERS[k]['cost_eur'] for k,n in self.initial.items());self.cost['labor_eur']=sum(m['staff_min'] for m in self.metrics.values())/60*self.c['labor_eur_hour'];self.cost['energy_eur']=sum(m['energy_kwh'] for m in self.metrics.values())*self.c['electricity_eur_kwh']
        self.cost['total_modeled_eur']=sum(self.cost.values());summary={'ordered':sum(self.order_total.values()),'delivered':len(self.delivered),'backlog':sum(self.order_total.values())-len(self.delivered),'unallocated':sum(map(len,self.orders.values())),'allocated_in_flight':len(self.order_by_token),'made':self.snapshots[-1]['finished'],'scrap':self.quality['scrap'],'rework':self.quality['rework'],'mean_delivered_lead_h':(sum(d['lead_min'] for d in self.delivered)/len(self.delivered)/60 if self.delivered else None),'energy_kwh':sum(m['energy_kwh'] for m in self.metrics.values()),'busy_labor_h':sum(m['staff_min'] for m in self.metrics.values())/60,'cost':dict(self.cost),'identity_balance_errors':errors,'token_balance':{'created':sum(self.created.values()),'consumed':sum(self.consumed.values()),'live':sum(live.values())},'orders_by_channel':dict(self.order_total),'delivered_by_channel':dict(self.order_delivered)}
        assert summary['backlog']==summary['unallocated']+summary['allocated_in_flight']
        return {'schema':SCHEMA,'config':self.c,'fingerprint':hashlib.sha256(json.dumps(self.c,sort_keys=True).encode()).hexdigest(),'summary':summary,'stage_metrics':stage_metrics,'route_metrics':self.route_metrics,'capacities':self.cap,'max_inventory':self.max_inv,'snapshots':self.snapshots,'jobs':self.jobs,'shipments':self.shipments,'purchases':self.purchases,'tokens':self.tokens,'deliveries':self.delivered,'customer_orders':self.customer_orders,'local_handling':self.handling,'local_handling_waiting':[r for q in self.handle_queue.values() for r in q], 'handling_metrics':self.handling_metrics,'events':self.events,'event_counts':self.events_n,'balances':{'created':self.created,'consumed':self.consumed,'live':live},**({'planned_execution':self.release.evidence()} if getattr(self,'release',None) else {}),'limitations':model()['limits']+['Stock conservation is identity/kit accounting, not kg mass conservation.','Deterministic calendar and transport timetable; non-preemptive shifts, planned outages and assumed quality draws. Local shared carriers use fixed move durations; no traffic or physical routing solver.','Costs are period commitments and active machine energy/labor only, not actual vehicle unit cost.']}

def simulate(config=None):return Simulation(validate(config)).run()

# Nominal single-car BOM: route transfer does not introduce a new component.
def nominal_bom():
    producer={s['output']:s for s in STAGES.values() if s['id']!='Q30'}
    upstream={r['destination']:r['source'] for r in ROUTES.values()}
    def expand(k):
        if k in SUPPLIERS:return { 'part':k,'qty':1,'children':[]}
        if k in upstream:return expand(upstream[k])
        s=producer[k];return {'part':k,'qty':1,'stage':s['id'],'children':[expand(x) for x in s['inputs']]}
    tree=expand('finished');flat=Counter()
    def walk(n):
        if not n['children']:flat[n['part']]+=n['qty']
        for x in n['children']:walk(x)
    walk(tree);return {'tree':tree,'purchased_kits_per_car':dict(flat),'nominal_purchased_cost_eur':sum(n*SUPPLIERS[k]['cost_eur'] for k,n in flat.items()),'scope':'Nominal kit-level BOM without yield, scrap or replacements'}

class NetworkWorkspace:
    """Single local named project; atomic optimistic revision, separate from factory examples."""
    def __init__(self,path):
        import threading, pathlib
        self.lock=threading.RLock();self.path=None if str(path)==':memory:' else pathlib.Path(str(path)+'.multiplant-v065.json')
        self.record={'revision':1,'name':'FT Classic 1600','config':validate()}
        if self.path and self.path.exists():
            r=json.loads(self.path.read_text('utf-8'));r['config']=validate(r['config']);self.record=r
    def get(self):
        with self.lock:return deepcopy(self.record)
    def save(self,config,revision,name):
        import os,tempfile
        c=validate(config)
        if not isinstance(name,str) or not 1<=len(name.strip())<=80:raise ValueError('Project name must be 1–80 characters')
        with self.lock:
            if type(revision) is not int or revision!=self.record['revision']:raise ValueError('Network revision conflict: reload before saving')
            r={'revision':revision+1,'name':name.strip(),'config':c}
            if self.path:
                self.path.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix='.ft-network-')
                try:
                    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(r,f,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
                    os.replace(tmp,self.path)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
            self.record=r;return deepcopy(r)

def compare(config):
    c=validate(config);baseline=deepcopy(DEFAULT);baseline['days']=c['days'];baseline['demand_per_day']=c['demand_per_day'];baseline['export_pct']=c['export_pct'];baseline['seed']=c['seed']
    if 'demand_schedule' in c:baseline['demand_schedule']=deepcopy(c['demand_schedule'])
    a=simulate(baseline);b=simulate(c)
    return {'base':a['summary'],'scenario':b['summary'],'base_fingerprint':a['fingerprint'],'scenario_fingerprint':b['fingerprint'],'delivered_delta':b['summary']['delivered']-a['summary']['delivered'],'daily_base':[x for x in a['snapshots'] if x['t']%1440==0],'daily_scenario':[x for x in b['snapshots'] if x['t']%1440==0],'scope':'Same horizon, demand, export share and seed; base uses default equipment, inventory, release policy and logistics assumptions.'}

def engineering_study(kind):
    if kind=='cam':
        from industrial_twin.cam.smart_planner import plan_and_preview
        # Deliberately not an engine crankcase or a production part: representative housing coupon.
        request={'stock_mm':[180,120,30],'safe_z_mm':12,'strategy':'smart','features':[{'type':'face','x_mm':20,'y_mm':18,'width_mm':138,'height_mm':94,'depth_mm':.5},{'type':'pocket','x_mm':40,'y_mm':33,'width_mm':58,'height_mm':45,'depth_mm':5,'pattern':'offset'},{'type':'hole','x_mm':121,'y_mm':87,'diameter_mm':5,'depth_mm':8},{'type':'hole','x_mm':143,'y_mm':33,'diameter_mm':5,'depth_mm':8}]}
        result=plan_and_preview(request)
        return {'kind':'cam','stage':'E10','duration_s':result['estimated_cycle_s'],'request':request,'evidence':{k:v for k,v in result.items() if k in ('segments','toolpath','motions','motion_segments','estimated_cycle_s','process_plan','assumptions','machine_ready','safe_z_mm','stock_mm','operations')},'scope':'Reference housing coupon only; not a VW crankcase or verified machine cycle. Does not replace network cycle assumptions.'}
    if kind=='robot':
        from industrial_twin.robotics.studio import demo,preview
        request=demo('ur10e');r=preview(request)
        return {'kind':'robot','stage':'B10','duration_s':r['duration_s'],'request':request,'evidence':r,'scope':'Reference UR-class move/dwell program only; not an OEM welding cycle, factory placement or collision-clear tool path. Does not replace network cycle assumptions.'}
    raise ValueError('Unknown engineering study')
