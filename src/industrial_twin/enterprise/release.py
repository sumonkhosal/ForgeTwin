"""Optional material-constrained order authorization in the existing DES.
Nominal virtual parts, not hardware or physical manufacturing instructions.
"""
from collections import defaultdict, deque, Counter

class Release:
    def __init__(self, sim, network, orders):
        self.sim=sim; self.network=network; self.orders={}; self.queues=defaultdict(deque); self.recovery=[]
        for o in sorted(orders,key=lambda x:(x['release'],x['id'])):
            if o['kind'] != 'Buy': self.add(o)
    def add(self,o):
        row={**o,'remaining':o['qty']}; self.orders[o['id']]=row
        self.queues[o['kind'],o['ref']].append(row)
        if 'scrap_job' not in o:self.sim.push(max(0,o['release']),'calendar')
    def available(self,kind,ref,t):
        return sum(o['remaining'] for o in self.queues[kind,ref] if o['release']<=t)
    def take(self,kind,ref,qty):
        q=self.queues[kind,ref]; bindings=[]
        assert self.available(kind,ref,self.sim.t)>=qty
        while qty:
            o=q[0]; assert o['release']<=self.sim.t
            take=min(qty,o['remaining']);o['remaining']-=take;qty-=take
            bindings.append({'proposal':o['id'],'qty':take})
            if not o['remaining']:q.popleft()
        return bindings
    def recover(self,job):
        """On actual terminal scrap, release one replacement chain, with no speculative yield inflation.
        Conservative gross replenishment; it deliberately does not re-net existing WIP/stock.
        """
        n=self.network; t=self.sim.t; producer={s['output']:s for s in n.STAGES.values() if s['id'] not in ('Q20','Q30')}; inbound={r['destination']:r for r in n.ROUTES.values()}
        root='finished' if job['stage']=='Q30' else n.STAGES[job['stage']]['output']; serial=len(self.recovery)+1; counter=0
        rows=[]
        def visit(b):
            nonlocal counter
            counter+=1; ident=f'REC-{serial:06d}-{counter:03d}'
            if b in n.SUPPLIERS:kind='Buy';ref=n.SUPPLIERS[b]['supplier'];inputs=[]
            elif b in inbound:kind='Transfer';ref=inbound[b]['id'];inputs=[inbound[b]['source']]
            else:kind='Make';ref=producer[b]['id'];inputs=producer[b]['inputs']
            o={'id':ident,'kind':kind,'ref':ref,'buffer':b,'qty':1,'release':t,'due':t,'scrap_job':job['id']}
            rows.append(o)
            if kind=='Buy':
                q=self.sim.planned_buy[b];q.append({**o,'remaining':1});self.sim.planned_buy[b]=deque(sorted(q,key=lambda x:(x['release'],x['id'])))
            else:
                self.add(o);q=self.queues[kind,ref];self.queues[kind,ref]=deque(sorted(q,key=lambda x:(x['release'],x['id'])))
            for x in inputs:visit(x)
        visit(root);self.recovery.append({'scrap_job':job['id'],'minute':t,'orders':rows})
        self.sim.push(t+1,'purchase_review')
    def evidence(self):return {'recoveries':self.recovery}

def audit(report, network, mrp):
    enabled=bool(report['config'].get('production_execution')); errors=[]; used=Counter(); orders={o['id']:o for o in mrp['orders']}; recoveries=report.get('planned_execution',{}).get('recoveries',[])
    scrap={j['id']:j for j in report['jobs'] if j['status']=='scrap'}
    seen=set();producer={s['output']:s for s in network.STAGES.values() if s['id'] not in ('Q20','Q30')};inbound={r['destination']:r for r in network.ROUTES.values()}
    def expected_chain(b,result):
        if b in network.SUPPLIERS:kind='Buy';ref=network.SUPPLIERS[b]['supplier'];inputs=[]
        elif b in inbound:kind='Transfer';ref=inbound[b]['id'];inputs=[inbound[b]['source']]
        else:kind='Make';ref=producer[b]['id'];inputs=producer[b]['inputs']
        result[kind,ref,b]+=1
        for x in inputs:expected_chain(x,result)
    if not enabled and recoveries:errors.append('Unexpected recovery evidence')
    for recovery in recoveries:
        j=scrap.get(recovery['scrap_job'])
        if not j or j['end']!=recovery['minute'] or j['id'] in seen:errors.append('Invalid recovery trigger')
        if j:
            seen.add(j['id']);expected=Counter();actual=Counter()
            root='finished' if j['stage']=='Q30' else network.STAGES[j['stage']]['output'];expected_chain(root,expected)
            for o in recovery['orders']:actual[o['kind'],o['ref'],o['buffer']]+=o['qty']
            if expected!=actual:errors.append('Recovery chain mismatch')
        for o in recovery['orders']:
            if o['id'] in orders or o['release']!=recovery['minute'] or o['scrap_job']!=recovery['scrap_job'] or o['qty']!=1 or o['due']!=o['release']:errors.append('Invalid recovery order')
            orders[o['id']]=o
    if enabled and seen!=set(scrap):errors.append('Missing scrap recovery')
    def check(record,kind,ref,t,qty,exempt=False):
        bindings=record.get('plan_bindings',[])
        if not enabled or exempt:
            if bindings:errors.append('Unexpected release binding')
            return
        if sum(x['qty'] for x in bindings)!=qty:errors.append(f'Missing quantity binding: {kind} {record["id"]}')
        for x in bindings:
            o=orders.get(x['proposal'])
            if not o or o['kind']!=kind or o['ref']!=ref or t<max(0,o['release']) or x['qty']<=0:errors.append('Invalid authorization '+x['proposal'])
            else:used[o['id']]+=x['qty']
    for j in report['jobs']:check(j,'Make',j['stage'],j['start'],1,j['stage'] in ('Q20','Q30'))
    for s in report['shipments']:check(s,'Transfer',s['route'],s['departure'],s['qty'])
    rows=[]
    for k,o in orders.items():
        if o['kind']=='Buy':continue
        if used[k]>o['qty']:errors.append('Excess release '+k)
        rows.append({'proposal':k,'kind':o['kind'],'ref':o['ref'],'buffer':o['buffer'],'release':o['release'],'due':o['due'],'qty':o['qty'],'released':used[k],'remaining':o['qty']-used[k]})
    return {'enabled':enabled,'rows':rows,'recoveries':recoveries,'errors':errors,'scope':'Nominal plan quotas gate actual starts and transfers. Repairs are exception-driven. Scrap triggers gross replacement orders, not full rolling netting. No physical BOM.'}
