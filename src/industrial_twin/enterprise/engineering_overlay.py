"""Engineering evidence bridge. Virtual model records are never physical part releases."""
from collections import Counter, defaultdict
from functools import lru_cache
from importlib.resources import files
import json
from .plm import digest

@lru_cache(maxsize=2)
def asset_manifest(classic):
    name='classic_assets.json' if classic else 'uav_assets.json'
    data=json.loads(files('industrial_twin').joinpath('static',name).read_text(encoding='utf-8'))
    return tuple({'asset':key,'file':a.get('file'),'faces':a.get('faces'),'source':a.get('source'),'scope':a.get('note'),'status':'Display proxy — not released engineering CAD'} for key,a in data['assets'].items())

def build(report,n,e):
    rev=e['plm']['revision']; d=rev['definition']; classic='classic' in n.SCHEMA
    qty=n.nominal_bom(); purchased=qty.get('purchased_kits_per_car', qty.get('purchased_kits_per_unit', {}))
    # Determine root-level nominal kit quantities directly from the released virtual tree.
    purchased=Counter()
    def walk(node,mult=1):
        mult*=node['qty']
        if not node['children']:purchased[node['part']]+=mult
        for ch in node['children']:walk(ch,mult)
    walk(qty['tree'])
    stage_jobs=Counter(j['stage'] for j in report['jobs']); by_supply=defaultdict(list)
    for p in e['purchases']:by_supply[p['buffer']].append(p)
    parts=[]; procurement=[]; gaps=[]; checks=[]
    for key,a in sorted(d['items'].items()):
        buy=a['type']=='Buy'
        parts.append({'part':key,'revision':rev['revision'],'description':a['description'],'origin':a['type'],'plants':', '.join(sorted({x['plant'] for x in a['locations']})),'operations':', '.join(a['producer_stages']),'status':'Unreleased physical kit' if buy else 'Virtual assembly or disposition','missing':'Supplier part specification, drawing, qualification' if buy else 'Released drawing, component breakdown, process qualification'})
        if buy:
            source=a['key']; po=by_supply[source];
            procurement.append({'part':key,'source_buffer':source,'category':a['supplier'],'nominal_kits_per_product':purchased.get(source,0),'scenario_lead_h':a['lead_h'],'scenario_unit_eur':a['nominal_eur'],'purchase_orders':len(po),'ordered_kits':sum(p['qty'] for p in po),'received_kits':sum(p['qty'] for p in po if p['status']=='received'),'supplier_status':'Fictional category; actual vendor unverified','required_evidence':'Supplier datasheet, quote, contract, material certificate and approved substitute policy'})
        gaps.append({'record':key,'gate':'Physical product definition','state':'Open','evidence_required':parts[-1]['missing']})
    routing=[]; layout=[]
    for p in n.PLANTS:
        stages=[s for s in n.STAGES.values() if s['plant']==p]
        pitch=15 if classic else 9 if p=='electronics' else 10 if p=='optics' else 11 if p.startswith('dealer') else 12
        width=max(25,len(stages)*pitch+(8 if classic else 10)); depth=max(26,max([1]+[min(6,s['machines']) for s in stages])*6+12)
        for i,s in enumerate(stages):
            for j in range(s['machines']):
                x=(i-(len(stages)-1)/2)*pitch+((j//6-.5)*6 if s['machines']>6 else 0)
                z=(j%6-(min(6,s['machines'])-1)/2)*6
                layout.append({'plant':p,'stage':s['id'],'slot':j,'x_m':x,'z_m':z,'hall_width_m':width,'hall_depth_m':depth,'scope':'Illustrative scene coordinates only'})
    for op in d['routing']:
        k=op['stage'];s=n.STAGES[k]
        routing.append({'stage':k,'plant':op['plant'],'operation':op['operation'],'revision':rev['revision'],'equipment':op['equipment'],'positions':op['positions'],'input_count':sum(i['qty'] for i in op['inputs']),'output':op['output'],'observed_jobs':stage_jobs[k],'program':'Reference study only' if classic and s['kind'] in ('cnc','weld','paint') else 'No validated program','qualification':'Unverified physical process'})
        gaps.append({'record':k,'gate':'Workstation engineering','state':'Open','evidence_required':'Approved operation instruction, tooling, cycle study, quality criteria and safety review'})
    assets=list(asset_manifest(classic))
    ids=set(d['items']); checks.append({'check':'Virtual routing part references','errors':sum(x['output'] not in ids or any(y['part'] not in ids for y in x['inputs']) for x in d['routing'])});checks.append({'check':'Purchased kit coverage','errors':len(set(purchased)-set(n.SUPPLIERS))});checks.append({'check':'Virtual workstation position count','errors':abs(len(layout)-sum(s['machines'] for s in n.STAGES.values()))});checks.append({'check':'Procurement order coverage','errors':abs(sum(x['purchase_orders'] for x in procurement)-len(e['purchases']))});checks.append({'check':'Job routing coverage','errors':abs(sum(x['observed_jobs'] for x in routing)-len(report['jobs']))})
    return {'schema':'ft-engineering-evidence-110','fingerprint':report['fingerprint'],'revision':rev['revision'],'revision_hash':rev['sha256'],'binding':digest({'run':report['fingerprint'],'revision':rev['sha256']}),'parts':parts,'procurement':procurement,'routing':routing,'positions':layout,'assets':assets,'gaps':gaps,'checks':checks,'scope':'Evidence bridge from existing virtual BOM, purchasing and actual simulated jobs to the illustrative 3D scene. No physical engineering BOM, verified vendor, released CAD/CAM, collision-checked transport, aircraft design or machine safety approval.'}
