"""Optional actual-flow FIFO genealogy for universal DES. Integer-unit lots, not physical serials."""
from collections import defaultdict, deque, Counter


class Trace:
    def __init__(self, buffers, detailed=False):
        self.history={} if detailed else None
        self.material={k:r['material'] for k,r in buffers.items()}
        self.stock=defaultdict(deque);self.lots=[];self.jobs={};self.moves={};self.deliveries=[];self.scrap=[];self.transfers=[]
        for k,r in buffers.items():
            if r['initial']:self.create(k,r['initial'],0,'opening',source=k)

    def create(self,k,qty,t,kind,**details):
        if len(self.lots)>=180000:raise ValueError('Genealogy lot budget exceeded; shorten horizon or disable traceability')
        lid=len(self.lots)+1;self.lots.append({'lot':lid,'material':self.material[k],'qty':qty,'t':t,'origin':kind,'buffer':k,**details});self.put(k,[(lid,qty)]);return lid

    def put(self,k,parts):
        for lid,q in parts:
            assert self.lots[lid-1]['material']==self.material[k]
            self.stock[k].append((lid,q))

    def take(self,k,q):
        parts=[];remain=q;fifo=self.stock[k]
        while remain:
            assert fifo, 'Genealogy stock deficit'
            lid,n=fifo.popleft();used=min(n,remain);parts.append((lid,used));remain-=used
            if n>used:fifo.appendleft((lid,n-used))
        return parts

    def start(self,job,inputs,*,t=None,station=None,asset=None,slot=None,end_t=None):
        self.jobs[job]=[{'buffer':k,'lot':lid,'qty':n} for k,q in inputs.items() for lid,n in self.take(k,q)]

        if self.history is not None:self.history[job]={'job':job,'station':station,'asset':asset,'slot':slot,'start':t,'planned_end':end_t}

    def completed(self,job,t,out,bad):
        if self.history is not None:self.history[job].update(completed=t, output_buffer=out, rejected=bad)

    def handling_depart(self,job,t,arrival):
        if self.history is not None:self.history[job].update(carrier_departure=t, planned_receipt=arrival)

    def finish(self,job,station,out,bad,t):
        parents=self.jobs.pop(job)
        lid=None
        if out:lid=self.create(out,1,t,'rejected_output' if bad else 'manufacture',source=station,job=job,parents=parents)
        else:self.scrap.append({'job':job,'station':station,'t':t,'parents':parents})
        if self.history is not None:self.history[job].update(settled=t,output_lot=lid)

    def depart(self,move,route,k,destination,q,t):
        parts=self.take(k,q);self.moves[move]=parts;self.transfers.append({'move':move,'route':route,'source_buffer':k,'destination_buffer':destination,'departure':t,'arrival':None,'parts':[{'lot':lid,'qty':qty} for lid,qty in parts]})

    def arrive(self,move,k,t):
        self.put(k,self.moves.pop(move));self.transfers[move-1]['arrival']=t

    def deliver(self,k,q,t):
        self.deliveries.append({'buffer':k,'t':t,'parts':[{'lot':lid,'qty':n} for lid,n in self.take(k,q)]})

    def report(self,stock,delivered,used,sent,received,made,incoming,removed,active_jobs,active_moves):
        closing={k:sum(q for _,q in self.stock[k]) for k in stock}
        used_trace=Counter();source_created=Counter();purchase_created=Counter();sent_trace=Counter();received_trace=Counter();delivery_trace=Counter()
        for lot in self.lots:
            if lot['origin'] in ('manufacture','rejected_output'):source_created[lot['buffer']]+=lot['qty']
            if lot['origin']=='purchase':purchase_created[lot['buffer']]+=lot['qty']
            for x in lot.get('parents',[]):used_trace[x['buffer']]+=x['qty']
        for e in self.scrap:
            for x in e['parents']:used_trace[x['buffer']]+=x['qty']
        for parents in self.jobs.values():
            for x in parents:used_trace[x['buffer']]+=x['qty']
        for e in self.deliveries:delivery_trace[e['buffer']]+=sum(x['qty'] for x in e['parts'])
        for e in self.transfers:
            q=sum(x['qty'] for x in e['parts']);sent_trace[e['source_buffer']]+=q
            if e['arrival'] is not None:received_trace[e['destination_buffer']]+=q
        errors=[k for k in stock if closing[k]!=stock[k] or used_trace[k]!=used[k] or source_created[k]!=made[k] or purchase_created[k]!=incoming[k] or delivery_trace[k]!=removed[k] or sent_trace[k]!=sent[k] or received_trace[k]!=received[k]]
        if set(self.jobs)!=set(active_jobs):errors.append('active job IDs')
        if set(self.moves)!=set(active_moves) or any(sum(q for _,q in self.moves[m])!=active_moves[m][1] for m in self.moves):errors.append('active shipment IDs/quantities')
        return {'summary':{'lots':len(self.lots),'delivery_records':len(self.deliveries),'transfer_records':len(self.transfers),'audit_errors':len(errors)},'errors':errors,**({'job_history':self.history} if self.history is not None else {}),'lots':self.lots,'deliveries':self.deliveries,'transfers':self.transfers,'scrap':self.scrap,'closing_lots':{k:[{'lot':lid,'qty':q} for lid,q in self.stock[k]] for k in stock},'active_jobs':self.jobs,'active_transfers':self.moves,'limits':'FIFO simulated lots and recipe parent quantities; no physical serial numbers, mass balance, or measured quality evidence.'}
