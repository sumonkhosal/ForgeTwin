"""Shared enterprise reporting layer: simulation-only, no hardware instructions.
All operational records derive from the existing network event engine. No external orders.
"""
from collections import Counter, defaultdict
import random

SCHEMA = 'forgetwin-enterprise-report-1'


def build(report, network, product_revision=None):
    """Normalize one immutable simulation result; reconcile material stores at every snapshot."""
    m = network.model(); stages = network.STAGES; routes = network.ROUTES
    end = report['config']['days'] * 1440
    tokens = report['tokens']
    ledger = []
    def move(t, buffer, change, kind, ref):
        if buffer not in report['capacities'] or t > end: return
        ledger.append({'t':t,'buffer':buffer,'qty':change,'kind':kind,'ref':ref})
    opening = Counter(t['sku'] for t in tokens.values() if t['source']=='opening stock')
    for k,q in sorted(opening.items()): move(0,k,q,'Opening stock','OPEN')
    suppliers = []
    for i,(k,s) in enumerate(network.SUPPLIERS.items(),1):
        suppliers.append({'id':f'SUP-{i:03d}','material':k,'category':s['supplier'],'plant':s['plant'],'lead_h':s['lead_h'],'unit_eur':s['cost_eur'],'qualification':'Fictional scenario supplier','upstream':'Not modeled: physical fabrication or verified OEM relationship; optional commercial lot flow'})
    supplier_by = {s['material']:s for s in suppliers}
    purchases=[]
    for p in report['purchases']:
        sid=supplier_by[p['buffer']]['id']; ref=f"PO-{p['id']:05d}"
        purchases.append({**p,'ref':ref,'supplier_id':sid})
        if p['status']=='received': move(p['arrival'],p['buffer'],p['qty'],'Purchase receipt',ref)
    # Job inputs correspond exactly to stage input buffers, not token SKU after transport.
    for j in report['jobs']:
        inputs=stages[j['stage']]['inputs']
        if len(inputs)!=len(j['inputs']): raise ValueError('Job input count does not match routing')
        for b in inputs: move(j['start'],b,-1,'Work order issue',f"WO-{j['id']:06d}")
    for h in report['local_handling']:
        if h['status']=='arrived':move(h['arrival'],h['buffer'],1,'Local receipt',f"WO-{h['job']:06d}")
    for s in report['shipments']:
        rt=routes[s['route']];ref=f"SH-{s['id']:06d}"
        move(s['departure'],rt['source'],-s['qty'],'Shipment issue',ref)
        if s['status']=='arrived':move(s['arrival'],rt['destination'],s['qty'],'Shipment receipt',ref)
    ledger.sort(key=lambda x:(x['t'],x['buffer'],x['kind'],x['ref']))
    balances=Counter(); idx=0; discrepancies=[]
    for snap in report['snapshots']:
        while idx<len(ledger) and ledger[idx]['t']<=snap['t']:
            row=ledger[idx];balances[row['buffer']]+=row['qty'];idx+=1
        for k,q in snap['stock'].items():
            if balances[k]!=q: discrepancies.append({'t':snap['t'],'buffer':k,'ledger':balances[k],'snapshot':q})
    # Provenance of all purchased material identities: opening stock or known PO.
    po_refs={p['ref']:p for p in purchases}; source_errors=[]
    for tid,t in tokens.items():
        if not t['parents'] and (t['sku'] not in supplier_by or (t['source']!='opening stock' and (t['source'] not in po_refs or po_refs[t['source']]['buffer']!=t['sku'] or po_refs[t['source']]['arrival']!=t['t']))): source_errors.append(tid)
    order_errors=[]; orders=report['customer_orders']; delivered={d['order']:d for d in report['deliveries']}
    for o in orders:
        d=delivered.get(o['id']);a=o.get('allocated_t');dt=o.get('delivered_t')
        if (a is not None and a<o['t']) or (dt is not None and (a is None or dt<a)) or (d is not None)!=(dt is not None) or (d and d['id']!=o.get('delivery_id')):order_errors.append(o['id'])
    if len(orders)!=report['summary']['ordered'] or len({o['id'] for o in orders})!=len(orders):order_errors.append('order count or duplicate')
    # Generic administrative service scenario. Separate from physical manufacturing and stock.
    rng=random.Random(report['config']['seed']+183711); cases=[];free=0
    for d in sorted(report['deliveries'],key=lambda d:(d['delivered_t'],d['id'])):
        if rng.random()>=.05:continue
        opened=d['delivered_t']+7*1440
        if opened>end:continue
        start=max(opened,free);close=start+120;free=close
        cases.append({'id':f'SVC-{len(cases)+1:05d}','order':d['order'],'unit':d['id'],'opened':opened,'start':start,'close':close,'type':'Administrative warranty enquiry','cost_eur':round(max(0,min(end,close)-start)/60*report['config']['labor_eur_hour'],2)})
    # A part/assembly is a simulation identity, not a physical engineering part number.
    parts=[]
    for i,(b,info) in enumerate(sorted(network.BUFFERS.items()),1):
        producer=[s['id'] for s in stages.values() if s['output']==b]; inbound=[r['id'] for r in routes.values() if r['destination']==b]
        parts.append({'id':f'ITEM-{i:03d}','buffer':b,'revision':'SIM-A','plant':info['plant'],'unit':info['unit'],'origin':'Purchased' if b in supplier_by else 'Transfer' if inbound else 'Process / disposition','supplier_id':supplier_by.get(b,{}).get('id'),'stages':producer,'inbound':inbound})
    from .operations import build as build_operations
    operations=build_operations(report,network)
    from .acceptance import audit as replay_audit
    acceptance=replay_audit(report,network)
    from .plm import build as build_plm
    plm=build_plm(report,network,product_revision)
    from .mrp import build as build_mrp
    mrp=build_mrp(report,network,plm,opening)
    from .lifecycle import warehouse, service, release_audit
    lifecycle={'warehouse':warehouse(report,network),'service':service(report,network),'release':release_audit(report,mrp)}
    from .release import audit as audit_release
    lifecycle['production']=audit_release(report,network,mrp)
    lifecycle['errors']=[x for v in lifecycle.values() for x in v['errors']]
    result={'lifecycle':lifecycle,'mrp':mrp,'plm':plm,'acceptance':acceptance,'operations':operations,'schema':SCHEMA,'fingerprint':report['fingerprint'],'parts':parts,'suppliers':suppliers,'purchases':purchases,'material_ledger':ledger,'opening_stock':dict(opening),'customer_orders':orders,'service_cases':cases,'routing':list(stages.values()),'audit':{'snapshot_checks':sum(len(s['stock']) for s in report['snapshots']),'material_discrepancies':discrepancies,'source_errors':source_errors,'order_errors':order_errors,'identity_errors':report['summary']['identity_balance_errors']},'limitations':['Purchased kits remain the physical model boundary. Optional commercial upstream lot flow does not model raw-material extraction or actual OEM manufacturing.','Item identifiers and revisions are fictional simulation metadata, not engineering CAD or released parts.','Reorder-point procurement is the default; optional nominal MRP purchasing releases planned lots through the simulation.','Legacy service enquiries and separate reverse-logistics repair scenarios are illustrative, independent, and do not affect forward stock or finance.','Finance comprises modeled commitments, active resource costs and separate service estimates; not accrual accounts or actual unit costs.']}
    from .readiness import build as readiness
    result['readiness']=readiness(report,network,result)
    from .engineering_overlay import build as engineering_evidence
    result['engineering110']=engineering_evidence(report,network,result)
    from .industry_catalog import build as industry_evidence
    result['industry120']=industry_evidence(report,network,result)
    return result


class Archive:
    """Durable latest run plus immutable saved history for each network."""
    def __init__(self, store):
        import threading
        self.store=store; self.lock=threading.RLock(); self.latest={}
        with store.lock:
            store.db.execute('CREATE TABLE IF NOT EXISTS enterprise_archive (network TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, payload BLOB NOT NULL)')
            store.db.execute('CREATE TABLE IF NOT EXISTS enterprise_archive_history (network TEXT NOT NULL, archive_id TEXT NOT NULL, fingerprint TEXT NOT NULL, product_binding TEXT, payload BLOB NOT NULL, PRIMARY KEY(network,archive_id))')
            store.db.commit()
    @staticmethod
    def key(network):
        if network not in ('survey','classic'):raise ValueError('Unknown enterprise network')
        return network
    def remember(self, network, report):
        with self.lock:self.latest[self.key(network)]=report
    def save(self, network, fingerprint, product_binding=None):
        import json,zlib,hashlib
        k=self.key(network)
        with self.lock:
            r=self.latest.get(k)
            if not r or r['fingerprint']!=fingerprint:raise ValueError('Run not current on server; regenerate before archiving')
            if product_binding is not None and product_binding!=r['enterprise'].get('plm',{}).get('run_binding'):raise ValueError('Run product revision is not current on server')
            audit=r['enterprise']['audit']
            if r['enterprise'].get('industry120',{}).get('errors'):raise ValueError('Archive rejected: industry evidence discrepancy')
            if r['enterprise'].get('readiness',{}).get('errors'):raise ValueError('Archive rejected: release readiness discrepancy')
            if r['enterprise'].get('lifecycle',{}).get('errors'):raise ValueError('Archive rejected: lifecycle discrepancy')
            if r['enterprise'].get('mrp',{}).get('errors'):raise ValueError('Archive rejected: planning discrepancy')
            if r['enterprise'].get('plm',{}).get('checks',{}).get('errors'):raise ValueError('Archive rejected: product definition discrepancy')
            if any(audit[x] for x in ('material_discrepancies','source_errors','order_errors','identity_errors')) or r['enterprise'].get('operations',{}).get('supplier_schedule_errors') or r['enterprise'].get('operations',{}).get('upstream',{}).get('errors') or r['enterprise'].get('acceptance',{}).get('errors') or r['enterprise'].get('operations',{}).get('capacity_diagnostics',{}).get('errors'):raise ValueError('Archive rejected: audit discrepancy')
            payload=zlib.compress(json.dumps(r,allow_nan=False,separators=(',',':')).encode(),level=6)
            archive_id=hashlib.sha256(payload).hexdigest()
            with self.store.lock,self.store.db:
                self.store.db.execute('INSERT OR IGNORE INTO enterprise_archive_history VALUES (?,?,?,?,?)',(k,archive_id,fingerprint,r['enterprise'].get('plm',{}).get('run_binding'),payload))
                self.store.db.execute('INSERT OR REPLACE INTO enterprise_archive(network,fingerprint,payload) VALUES (?,?,?)',(k,fingerprint,payload))
            return {'network':k,'fingerprint':fingerprint,'archived_bytes':len(payload),'archive_id':archive_id}
    def history(self,network):
        k=self.key(network)
        with self.store.lock:rows=self.store.db.execute('SELECT archive_id,fingerprint,product_binding,length(payload) FROM enterprise_archive_history WHERE network=? ORDER BY rowid DESC',(k,)).fetchall()
        return [{'archive_id':x[0],'fingerprint':x[1],'product_binding':x[2],'bytes':x[3]} for x in rows]
    def load(self, network, archive_id=None):
        import json,zlib
        k=self.key(network)
        with self.store.lock:
            if archive_id is None:row=self.store.db.execute('SELECT payload FROM enterprise_archive WHERE network=?',(k,)).fetchone()
            else:row=self.store.db.execute('SELECT payload FROM enterprise_archive_history WHERE network=? AND archive_id=?',(k,archive_id)).fetchone()
        if not row:return None
        return json.loads(zlib.decompress(row[0]))
