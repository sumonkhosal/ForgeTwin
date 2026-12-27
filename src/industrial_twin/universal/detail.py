"""Portable, non-operational detailed scene layers. No executable content or external paths."""
import math
from copy import deepcopy

SCHEMA='forgetwin-detailed-scene-1'

def need(cond,msg):
    if not cond: raise ValueError(msg)

def vec(v,n,limit=10000):
    return isinstance(v,list) and len(v)==n and all(type(x) in (int,float) and math.isfinite(x) and abs(x)<=limit for x in v)

def validate_detail(p,maps):
    if 'detailed_scene' not in p:return
    q=p['detailed_scene'];need(isinstance(q,dict) and set(q)=={'schema','meshes','plants'} and q['schema']==SCHEMA,'Invalid detailed scene schema')
    meshes=q['meshes'];plants=q['plants'];need(isinstance(meshes,dict) and 0<len(meshes)<=512 and isinstance(plants,dict) and 0<len(plants)<=len(maps['plants']),'Invalid detailed scene dictionaries')
    tri_total=0;vertex_total=0
    for k,m in meshes.items():
        need(isinstance(k,str) and 0<len(k)<=90 and isinstance(m,dict) and set(m)=={'vertices','triangles'},'Invalid scene mesh')
        vs,ts=m['vertices'],m['triangles'];need(isinstance(vs,list) and 1<=len(vs)<=60000 and isinstance(ts,list) and 1<=len(ts)<=60000,'Scene mesh exceeds limits')
        vertex_total+=len(vs);need(vertex_total<=250000,'Unique scene vertex budget exceeded')
        tri_total+=len(ts);need(tri_total<=250000,'Unique scene triangle budget exceeded')
        need(all(vec(v,3,1000) for v in vs) and all(isinstance(t,list) and len(t)==3 and all(type(i) is int and 0<=i<len(vs) for i in t) for t in ts),'Invalid scene mesh coordinates or indices')
    total=0
    def instances(rows):
        nonlocal total
        need(isinstance(rows,list),'Scene instances must be a list');total+=len(rows);need(total<=40000,'Scene instance budget exceeded')
        for r in rows:
            need(isinstance(r,dict) and set(r)=={'mesh','m','color','layer'} and isinstance(r['mesh'],str) and r['mesh'] in meshes,'Unknown scene mesh instance')
            need(vec(r['m'],16) and all(abs(r['m'][i])<1e-7 for i in (3,7,11)) and abs(r['m'][15]-1)<1e-7,'Invalid affine scene transform')
            need(vec(r['color'],3,1) and min(r['color'])>=0 and type(r['layer']) is int and -1<=r['layer']<=10,'Invalid scene appearance')
    for pid,s in plants.items():
        need(pid in maps['plants'] and isinstance(s,dict) and set(s)=={'width','depth','static','slots'},'Unknown detailed scene plant')
        pl=maps['plants'][pid];need(type(s['width']) in (int,float) and type(s['depth']) in (int,float) and s['width']==pl['width'] and s['depth']==pl['depth'],'Detailed scene hall dimensions differ from project')
        instances(s['static']);need(isinstance(s['slots'],list) and len(s['slots'])<=1000,'Invalid detailed scene slots');seen=set()
        for r in s['slots']:
            need(isinstance(r,dict) and set(r)-{'link'}=={'station','slot','x','z','idle','frames'},'Invalid detailed scene slot')
            sid,i=r['station'],r['slot'];need(isinstance(sid,str) and sid in maps['stations'] and maps['stations'][sid]['plant']==pid and type(i) is int and 0<=i<maps['stations'][sid]['positions'] and (sid,i) not in seen,'Invalid or duplicate detailed scene resource')
            seen.add((sid,i));need(vec([r['x'],r['z']],2) and abs(r['x'])<=pl['width']/2 and abs(r['z'])<=pl['depth']/2,'Scene resource anchor outside hall')
            if 'link' in r:
                link=r['link'];a=resource_asset(p,pid,sid,i)
                need(isinstance(link,dict) and set(link)=={'asset','reference_yaw'} and a is not None and link['asset']==a['id'] and vec([link['reference_yaw']],1,360),'Detailed group operational binding missing or changed; unlink before reassigning')
            instances(r['idle']);need(isinstance(r['frames'],list) and len(r['frames'])==3,'Scene requires three sampled job phases');
            for f in r['frames']:instances(f)
        need(len(s['static'])+sum(max(len(r['idle']),*(len(f) for f in r['frames'])) for r in s['slots'])<=2500,'Detailed scene frame instance budget exceeded')
    return q

def proposal(p,scene):
    from .project import validate
    q=deepcopy(p);q['detailed_scene']=deepcopy(scene);validate(q)
    return {'project':q,'plants':len(scene['plants']),'slots':sum(len(s['slots']) for s in scene['plants'].values()),'meshes':len(scene['meshes'])}

def move_slot(p,pid,sid,slot,x,z):
    """Move the visual group only (operational geometry not modified)."""
    from .project import validate
    q=deepcopy(p);validate(q);need(vec([x,z],2),'Invalid visual group anchor')
    s=q.get('detailed_scene',{}).get('plants',{}).get(pid);need(s is not None,'No scene for selected plant')
    r=next((r for r in s['slots'] if r['station']==sid and r['slot']==slot),None);need(r is not None,'Unknown visual group')
    if 'link' in r:return move_linked(q,pid,r,x,z)
    dx,dz=x-r['x'],z-r['z'];r['x'],r['z']=x,z
    for rows in [r['idle'],*r['frames']]:
        for row in rows:row['m'][12]+=dx;row['m'][14]+=dz
    validate(q);return q

GROUP_SCHEMA='forgetwin-detailed-group-1'

def capture_group(p,pid,sid,slot):
    from .project import validate
    validate(p);s=p.get('detailed_scene',{});hall=s.get('plants',{}).get(pid);need(hall is not None,'No detailed scene in plant')
    r=next((r for r in hall['slots'] if r['station']==sid and r['slot']==slot),None);need(r is not None,'Unknown detailed group')
    r=deepcopy(r)
    if 'link' in r:
        a=resource_asset(p,pid,sid,slot)
        for key in ('idle','frames'):
            if key=='idle':r[key]=linked_rows(r,r[key],a)
            else:r[key]=[linked_rows(r,rows,a) for rows in r[key]]
        r.update(x=a['x'],z=a['z']);r.pop('link')
    keys={a['mesh'] for rows in [r['idle'],*r['frames']] for a in rows}
    return deepcopy({'schema':GROUP_SCHEMA,'meshes':{k:s['meshes'][k] for k in sorted(keys)},'group':r})

def insert_group(p,template,pid,sid,slot,x,z):
    """Copy a visual group to an explicitly named resource, with independent geometry and frames."""
    from .project import validate
    q=deepcopy(p);maps=validate(q)
    need(isinstance(template,dict) and set(template)=={'schema','meshes','group'} and template['schema']==GROUP_SCHEMA,'Invalid detailed group template')
    need(isinstance(pid,str) and pid in maps['plants'] and isinstance(sid,str) and sid in maps['stations'] and maps['stations'][sid]['plant']==pid and type(slot) is int and 0<=slot<maps['stations'][sid]['positions'],'Invalid destination machine slot')
    pl=maps['plants'][pid];r=deepcopy(template['group']);need(isinstance(r,dict) and set(r)=={'station','slot','x','z','idle','frames'} and vec([r['x'],r['z'],x,z],4),'Invalid visual group anchor')
    # Validate imported mesh and instance data in isolation before merging. Use a temporary
    # anchor at the destination; original matrices are translated only after validation.
    dx,dz=x-r['x'],z-r['z'];r.update(station=sid,slot=slot,x=x,z=z)
    isolated={'schema':SCHEMA,'meshes':deepcopy(template['meshes']),'plants':{pid:{'width':pl['width'],'depth':pl['depth'],'static':[],'slots':[r]}}}
    validate_detail({'detailed_scene':isolated},maps)
    for rows in [r['idle'],*r['frames']]:
        for a in rows:a['m'][12]+=dx;a['m'][14]+=dz
    s=q.setdefault('detailed_scene',{'schema':SCHEMA,'meshes':{},'plants':{}});hall=s['plants'].setdefault(pid,{'width':pl['width'],'depth':pl['depth'],'static':[],'slots':[]})
    need(not any(a['station']==sid and a['slot']==slot for a in hall['slots']),'Destination already has a detailed group')
    remap={}
    for k,m in isolated['meshes'].items():
        new=k;i=0
        while new in s['meshes'] and s['meshes'][new]!=m:
            i+=1;new=k[:75]+'-copy-'+str(i)
        s['meshes'].setdefault(new,m);remap[k]=new
    for rows in [r['idle'],*r['frames']]:
        for a in rows:a['mesh']=remap[a['mesh']]
    hall['slots'].append(r);validate(q)
    return {'project':q,'station':sid,'slot':slot,'instances':len(r['idle']),'meshes':len(remap)}


def resource_asset(p,pid,sid,slot):
    geo=p.get('geometry',{}).get(pid,{})
    register=p.get('machine_slots',{})
    if not isinstance(register,dict):return None
    rows=register.get(sid,[])
    if not isinstance(rows,list):return None
    if 0<=slot<len(rows) and not isinstance(rows[slot],dict):return None
    aid=rows[slot].get('asset') if 0<=slot<len(rows) else (geo.get('bindings',{}).get(sid) if slot==0 else None)
    return next((a for a in geo.get('assets',[]) if a['id']==aid),None)


def link_groups(p,pid=None,unlink=False):
    """Explicitly bind groups to their existing resource anchor; never infer resources."""
    from .project import validate
    q=deepcopy(p);validate(q);need(type(unlink) is bool,'Unlink must be boolean');scene=q.get('detailed_scene',{}).get('plants',{})
    need(bool(scene) and (pid is None or pid in scene),'Select an existing detailed scene')
    linked=0;missing=[];maximum=0
    for plant,hall in scene.items():
        if pid is not None and pid!=plant:continue
        for r in hall['slots']:
            a=resource_asset(q,plant,r['station'],r['slot'])
            if unlink:
                if 'link' in r:
                    r['idle']=linked_rows(r,r['idle'],a);r['frames']=[linked_rows(r,f,a) for f in r['frames']];r.update(x=a['x'],z=a['z']);r.pop('link');linked+=1
                continue
            if a is None:
                missing.append({'plant':plant,'station':r['station'],'slot':r['slot']});continue
            if 'link' not in r:
                maximum=max(maximum,math.hypot(a['x']-r['x'],a['z']-r['z']))
                r['link']={'asset':a['id'],'reference_yaw':a['yaw']}
            linked+=1
    validate(q);return {'project':q,'linked':linked,'missing':missing,'max_anchor_shift_m':maximum,'unlinked':unlink}


def linked_rows(r,rows,a):
    """World-space captured matrices rotated about the recorded anchor, then translated."""
    if 'link' not in r or (a['x']==r['x'] and a['z']==r['z'] and a['yaw']==r['link']['reference_yaw']):return deepcopy(rows)
    angle=math.radians(a['yaw']-r['link']['reference_yaw']);c,s=math.cos(angle),math.sin(angle)
    out=deepcopy(rows)
    for row in out:
        m=row['m']
        for i in (0,4,8):m[i],m[i+2]=c*m[i]-s*m[i+2],s*m[i]+c*m[i+2]
        x,z=m[12]-r['x'],m[14]-r['z'];m[12]=a['x']+c*x-s*z;m[14]=a['z']+s*x+c*z
    return out


def move_linked(p,pid,r,x,z):
    from .geometry import capture,layout_report
    from .project import validate
    g=p['geometry'][pid];a=resource_asset(p,pid,r['station'],r['slot']);need(a is not None,'Missing linked equipment')
    before={tuple(sorted((k['first'],k['second']))) for k in layout_report(p)['overlaps'] if k['plant']==pid}
    a['x'],a['z']=x,z
    q=capture(p,pid,g['assets'],g['bindings']);validate(q)
    after={tuple(sorted((k['first'],k['second']))) for k in layout_report(q)['overlaps'] if k['plant']==pid}
    need(not after-before,'Move introduces a new conservative footprint overlap')
    return q
