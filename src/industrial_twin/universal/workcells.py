"""Portable visual workcells: explicit resource remapping, rigid group transforms.
No manufacturing parameters, buffer assignments, routing or safety claims are inferred.
"""
from copy import deepcopy
import math
from .project import validate, num
from .geometry import validate_assets, proxy, layout_report
from .spatial import resolve_spatial
from .autolayout import _new_id

FORMAT='forgetwin-workcell-1'
STRUCTURAL={'wall','fence','column','roof_panel','aisle_marker','camera','rfid'}

def capture(project,plant,ids,anchor,name):
    validate(project)
    if not isinstance(name,str) or not 1<=len(name.strip())<=90:raise ValueError('Enter workcell name (1–90 characters)')
    if not isinstance(plant,str) or not isinstance(ids,list) or not 1<=len(ids)<=100 or not all(isinstance(x,str) for x in ids) or len(set(ids))!=len(ids) or anchor not in ids:raise ValueError('Select 1–100 unique assets and a selected anchor')
    g=project.get('geometry',{}).get(plant,{}); assets={a['id']:a for a in g.get('assets',[])}
    if any(i not in assets for i in ids):raise ValueError('Selected assets missing from source hall')
    origin=assets[anchor];rows=deepcopy([assets[i] for i in ids])
    for a in rows:a['x']-=origin['x'];a['z']-=origin['z']
    roles={}
    for st in project['stations']:
        if st['plant']!=plant:continue
        slots=project.get('machine_slots',{}).get(st['id'],[{'asset':g.get('bindings',{}).get(st['id'],'')}])
        for i,s in enumerate(slots):
            if s['asset'] in ids:roles[s['asset']]={'station':st['id'],'slot':i+1,'kind':st['kind']}
    links=[deepcopy(r) for r in project.get('assembly_links',{}).get(plant,[]) if r['asset'] in ids]
    motion=[deepcopy(r) for r in project.get('motion_profiles',{}).get(plant,[]) if r['asset'] in ids]
    return dict(format=FORMAT,name=name.strip(),anchor=anchor,assets=rows,assembly_links={'template':links},motion_profiles=motion,roles=roles)

def propose(project,plant,template,x,z,yaw=0,mappings=None):
    m=validate(project);pl=m['plants'].get(plant) if isinstance(plant,str) else None
    if pl is None or not all(num(v,*b) for v,b in [(x,(-pl['width']/2,pl['width']/2)),(z,(-pl['depth']/2,pl['depth']/2)),(yaw,(-360,360))]):raise ValueError('Select target hall and valid anchor transform')
    t=template
    if not isinstance(t,dict) or set(t)!={'format','name','anchor','assets','assembly_links','motion_profiles','roles'} or t['format']!=FORMAT or not isinstance(t['name'],str) or not 1<=len(t['name'])<=90:raise ValueError('Invalid workcell template')
    rows=t['assets']; links=t['assembly_links']; motion=t['motion_profiles']; roles=t['roles']
    if not isinstance(rows,list) or not 1<=len(rows)<=100 or not isinstance(links,dict) or set(links)!={'template'} or not isinstance(links['template'],list) or len(links['template'])>100 or not isinstance(motion,list) or len(motion)>100 or not isinstance(roles,dict):raise ValueError('Invalid workcell contents or budget')
    if any(not isinstance(a,dict) or not isinstance(a.get('id'),str) or not all(num(a.get(k),-10000,10000) for k in ('x','z','yaw')) for a in rows):raise ValueError('Invalid workcell asset transform')
    old={a['id']:a for a in rows}
    if len(old)!=len(rows) or not isinstance(t['anchor'],str) or t['anchor'] not in old or old[t['anchor']]['x']!=0 or old[t['anchor']]['z']!=0 or any(k not in old for k in roles):raise ValueError('Invalid workcell IDs, anchor or roles')
    mappings={} if mappings is None else mappings
    if not isinstance(mappings,dict) or any(a not in old for a in mappings):raise ValueError('Invalid target machine mappings')
    q=deepcopy(project);g=q.setdefault('geometry',{}).setdefault(plant,{'assets':[],'bindings':{}});used={a['id'] for a in g['assets']};new={}; added=[]
    c,s=math.cos(math.radians(yaw)),math.sin(math.radians(yaw))
    for a in deepcopy(rows):
        aid=a['id'];new[aid]=a['id']=_new_id('cell-'+aid,used)
        ax,az=a['x'],a['z'];a['x']=x+c*ax-s*az;a['z']=z+s*ax+c*az;a['yaw']=(a['yaw']+yaw+180)%360-180;added.append(a)
    validate_assets(g['assets']+added,pl['width'],pl['depth']);g['assets'].extend(added)
    byid={a['id']:a for a in added}; slots=q.setdefault('machine_slots',{});assigned=[]
    for aid,target in mappings.items():
        if not isinstance(target,dict) or set(target)!={'station','slot'} or not isinstance(target['station'],str) or type(target['slot']) is not int:raise ValueError('Invalid target machine slot')
        sid=target['station'];st=next((r for r in q['stations'] if r['id']==sid and r['plant']==plant),None);idx=target['slot']-1
        if st is None or not 0<=idx<st['positions'] or byid[new[aid]]['type'] in STRUCTURAL:raise ValueError('Select a valid target machine slot and nonstructural equipment')
        sr=slots.setdefault(sid,[{'asset':g['bindings'].get(sid,'') if i==0 else '', 'outages':[]} for i in range(st['positions'])])
        if sr[idx]['asset']:raise ValueError('Target machine slot already occupied')
        sr[idx]['asset']=new[aid]
        if idx==0:g['bindings'][sid]=new[aid];st.update(proxy(byid[new[aid]],pl['width'],pl['depth']))
        assigned.append({'asset':new[aid],'station':sid,'slot':idx+1})
    for key,rs in [('assembly_links',links['template']),('motion_profiles',motion)]:
        if not rs:continue
        reg=q.setdefault(key,{}).setdefault(plant,[]);used={r['id'] for r in reg};ids={}
        for r in rs:
            if not isinstance(r,dict) or not isinstance(r.get('id'),str) or r['id'] in ids or not isinstance(r.get('asset'),str) or r['asset'] not in new:raise ValueError('Invalid workcell motion/link reference')
            ids[r['id']]=_new_id('cell-'+r['id'],used)
        for r in deepcopy(rs):
            r['id']=ids[r['id']];r['asset']=new[r['asset']]
            if key=='assembly_links' and r.get('parent'):
                if not isinstance(r['parent'],str) or r['parent'] not in ids:raise ValueError('Missing workcell parent')
                r['parent']=ids[r['parent']]
            reg.append(r)
    resolve_spatial(q,validate(q))
    newids=set(new.values()); overlaps=[r for r in layout_report(q)['overlaps'] if r['plant']==plant and ((r['first'] in newids) != (r['second'] in newids)) and not (r['first'].startswith('operation:') or r['second'].startswith('operation:'))]
    if overlaps:raise ValueError('Workcell overlaps existing physical equipment: '+overlaps[0]['first']+' / '+overlaps[0]['second'])
    internal=[r for r in layout_report(q)['overlaps'] if r['plant']==plant and r['first'] in newids and r['second'] in newids]
    return dict(project=q,placements=[{k:a[k] for k in ('id','name','type','x','z','yaw')} for a in added],assignments=assigned,internal_overlaps=internal,links=len(links['template']),attachments=len(motion),limits='Visual workcell only. Internal overlaps are review warnings; no swept collision, certified access, process, buffer or route transfer. Explicit mappings preserve target slot outages and capacity.')
