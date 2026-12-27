"""Versioned virtual material definitions; not physical engineering releases."""
from collections import Counter
from copy import deepcopy
import hashlib,json

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def definition(n):
    prefix='C1600' if 'classic' in n.SCHEMA else 'SURVEY'
    inbound={r['destination']:r['source'] for r in n.ROUTES.values()}
    def source(b):
        seen=set()
        while b in inbound:
            if b in seen:raise ValueError('Transfer cycle')
            seen.add(b);b=inbound[b]
        return b
    locations={b:prefix+'-'+source(b).upper().replace('_','-') for b in sorted(n.BUFFERS)}
    items={}
    for b,info in sorted(n.BUFFERS.items()):
        root=source(b);p=locations[b];sup=n.SUPPLIERS.get(root)
        if p not in items:
            items[p]={'id':p,'key':root,'description':root.replace('_',' ').title(),'type':'Buy' if sup else 'Make / process','supplier':sup['supplier'] if sup else None,'lead_h':sup['lead_h'] if sup else None,'nominal_eur':sup['cost_eur'] if sup else None,'locations':[],'producer_stages':['Q10'] if root=='rework' else [s['id'] for s in n.STAGES.values() if s['output']==root],'consumer_stages':[]}
        items[p]['locations'].append({'buffer':b,'plant':info['plant']})
    routing=[]
    for s in n.STAGES.values():
        ins=[{'part':locations[b],'buffer':b,'qty':q} for b,q in Counter(s['inputs']).items()]
        for x in ins:items[x['part']]['consumer_stages'].append(s['id'])
        outcomes={s['output']:locations[s['output']]}
        if s['id']=='Q10':outcomes['rework']=locations['rework']
        routing.append({'stage':s['id'],'operation':s['name'],'plant':s['plant'],'equipment':s['kind'],'positions':s['machines'],'inputs':ins,'output':locations[s['output']],'output_buffer':s['output'],'alternatives':outcomes,'scrap_possible':s['id'] in ('E30','Q30'),'nominal_minutes':s['minutes']})
    bom=[]
    def walk(node,parent,path,depth):
        p=locations[node['part']];path=path+[p]
        bom.append({'path':'/'.join(path),'depth':depth,'parent':parent,'part':p,'qty':node['qty'],'stage':node.get('stage'),'leaf':not node['children']})
        for ch in node['children']:walk(ch,p,path,depth+1)
    walk(n.nominal_bom()['tree'],None,[],0)
    return {'schema':'ft-virtual-product-definition-1','network':prefix,'model_schema':n.SCHEMA,'items':items,'buffer_to_part':locations,'routing':routing,'bom':bom,'scope':'Simulated materials and assemblies only; purchased kits may contain unmodeled physical parts. No engineering drawing or physical design release.'}

def make_revision(n,number=1,previous=None,overrides=None,note='Initial executable model definition'):
    d=definition(n);overrides=deepcopy(overrides or {});base=digest(d)
    if not set(overrides)<=set(d['items']):raise ValueError('Unknown part')
    for k,v in overrides.items():d['items'][k]['description']=v
    r={'revision':number,'previous':previous,'change_note':note,'overrides':overrides,'definition':d,'base_sha256':base};r['sha256']=digest(r);return r

def verify_revision(r):
    return r.get('sha256')==digest({k:v for k,v in r.items() if k!='sha256'})

def build(report,n,revision=None):
    r=deepcopy(revision or make_revision(n));d=r['definition'];errors=[]
    if not verify_revision(r) or r!=make_revision(n,r['revision'],r['previous'],r['overrides'],r['change_note']):errors.append('Invalid or incompatible revision')
    rules={x['stage']:x for x in d['routing']};counts=Counter();issues=Counter();outputs=Counter()
    for j in report['jobs']:
        counts[j['stage']]+=1;rule=rules.get(j['stage'])
        if not rule:errors.append(f"WO {j['id']}: missing routing");continue
        expected=Counter();observed=Counter()
        for x in rule['inputs']:expected[x['part']]+=x['qty']
        for i in j['inputs']:observed[d['buffer_to_part'].get(report['tokens'].get(i,{}).get('sku'),'UNKNOWN')]+=1
        if expected!=observed:errors.append(f"WO {j['id']}: component input mismatch")
        issues.update(observed)
        if j['status']=='completed':
            sku=report['tokens'].get(j['output'],{}).get('sku');p=d['buffer_to_part'].get(sku)
            if sku!=j['out_buffer'] or p is None or p!=rule['alternatives'].get(sku):errors.append(f"WO {j['id']}: output mismatch")
            else:outputs[p]+=1
        elif j['status']=='scrap' and not rule['scrap_possible']:errors.append(f"WO {j['id']}: unexpected scrap")
    shipments=0
    for sh in report['shipments']:
        route=n.ROUTES[sh['route']];shipments+=len(sh['tokens']);p=d['buffer_to_part'][route['source']]
        if p!=d['buffer_to_part'][route['destination']] or any(d['buffer_to_part'].get(report['tokens'].get(i,{}).get('sku'))!=p for i in sh['tokens']):errors.append(f"SH {sh['id']}: part mismatch")
    return {'revision':r,'run_binding':digest({'simulation':report['fingerprint'],'product_definition':r['sha256']}),'checks':{'work_orders':len(report['jobs']),'shipment_items':shipments,'errors':errors},'stage_counts':dict(counts),'issues_by_part':dict(issues),'completed_outputs_by_part':dict(outputs)}

class RevisionStore:
    """Append-only simulation document history, metadata edits only."""
    def __init__(self,store):
        self.store=store
        with store.lock:
            store.db.execute('CREATE TABLE IF NOT EXISTS product_definitions (network TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(network,revision))');store.db.commit()
    @staticmethod
    def network(key):
        from . import multiplant_network as multiplant_v065
        from . import uav_network as uav_network_v068
        if key=='classic':return multiplant_v065
        if key=='survey':return uav_network_v068
        raise ValueError('Unknown product network')
    def _rows(self,key):
        n=self.network(key);rows=self.store.db.execute('SELECT payload FROM product_definitions WHERE network=? ORDER BY revision',(key,)).fetchall()
        if not rows:
            r=make_revision(n);self.store.db.execute('INSERT INTO product_definitions VALUES (?,?,?)',(key,1,json.dumps(r)));self.store.db.commit();return [r]
        records=[json.loads(x[0]) for x in rows]
        for i,r in enumerate(records):
            if not verify_revision(r) or r['revision']!=i+1 or r['previous']!=(records[i-1]['sha256'] if i else None):raise ValueError('Product history integrity error')
        if any(r!=make_revision(n,r['revision'],r['previous'],r['overrides'],r['change_note']) for r in records):raise ValueError('Product model changed or revision altered: definition migration required')
        return records
    def current(self,key):
        with self.store.lock:return self._rows(key)[-1]
    def history(self,key):
        with self.store.lock:
            rows=self._rows(key);return {'current':rows[-1],'history':[{k:r[k] for k in ('revision','previous','change_note','sha256','overrides')} for r in rows]}
    def release(self,key,expected,part,description,note):
        if type(expected) is not int or not all(isinstance(x,str) for x in (part,description,note)):raise ValueError('Invalid revision fields')
        description=description.strip();note=note.strip()
        if not 1<=len(description)<=100 or not 1<=len(note)<=400:raise ValueError('Description and change note required (100 / 400 character limit)')
        with self.store.lock:
            last=self._rows(key)[-1]
            if expected!=last['revision']:raise ValueError('Revision conflict; reload current definition')
            if part not in last['definition']['items']:raise ValueError('Unknown part')
            if description==last['definition']['items'][part]['description']:raise ValueError('No description change')
            r=make_revision(self.network(key),expected+1,last['sha256'],{**last['overrides'],part:description},note)
            self.store.db.execute('INSERT INTO product_definitions VALUES (?,?,?)',(key,r['revision'],json.dumps(r)));self.store.db.commit();return r
