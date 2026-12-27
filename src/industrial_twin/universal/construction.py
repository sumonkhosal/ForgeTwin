"""Coordinated optional schematic hall generation for new requirements projects.
Geometry is a design proposal, not a structural design or safety certification.
"""
import math
from copy import deepcopy
from .project import num, validate
from .geometry import validate_assets, layout_report, proxy
from .autolayout import propose


def coordinate(project, clearance, mesh, motion, building):
    if not isinstance(building,dict) or set(building)!={'height','column_spacing','door_width'} or not num(building['height'],2,30) or not num(building['column_spacing'],2,50) or not num(building['door_width'],.8,20):
        raise ValueError('Building: height 2–30 m, column spacing 2–50 m, doorway 0.8–20 m')
    p=deepcopy(project); validate(p)
    if p.get('geometry') or p.get('machine_slots') or p.get('buffer_access'):
        raise ValueError('Coordinated construction is for a new requirements project only')
    p['geometry']={};specs={};reports=[]
    h,spacing,door=(building[k] for k in ('height','column_spacing','door_width'))
    for pl in p['plants']:
        pid=pl['id'];W,D=pl['width'],pl['depth'];w,d=W-1.2,D-1.2
        if w<door+1.8 or d<4:raise ValueError(f'{pid}: hall too small for declared doorway and columns')
        if any(s['height']+.15>h for s in p['stations'] if s['plant']==pid):raise ValueError(f'{pid}: roof elevation must exceed every declared machine height by 0.15 m')
        assets=[];counts={}
        def add(kind,name,x,z,a,b):
            counts[kind]=counts.get(kind,0)+1
            if len(assets)>=250:raise ValueError(f'{pid}: building exceeds 250 asset limit')
            assets.append(dict(id=f'build-{kind}-{counts[kind]}',type=kind,name=name,x=x,z=z,yaw=0,params=dict(width=a,depth=b,height=h)))
        def line(cx,cz,length,vertical):
            n=math.ceil(length/100);part=length/n
            for i in range(n):
                shift=-length/2+(i+.5)*part
                add('wall','Hall wall',cx+(0 if vertical else shift),cz+(shift if vertical else 0),.2 if vertical else part,part if vertical else .2)
        line(0,-d/2+.1,w,False);line(-w/2+.1,0,d-.4,True);line(w/2-.1,0,d-.4,True)
        seg=(w-door)/2
        for sign in (-1,1):line(sign*(door+seg)/2,d/2-.1,seg,False)
        n=math.ceil((d-1.4)/spacing)+1
        for x in (-w/2+.7,w/2-.7):
            for j in range(n):add('column','Structural column',x,-d/2+.7+j*(d-1.4)/(n-1),.4,.4)
        nx,nz=math.ceil(w/100),math.ceil(d/100)
        for i in range(nx):
            for j in range(nz):add('roof_panel','Display roof panel',-w/2+(i+.5)*w/nx,-d/2+(j+.5)*d/nz,w/nx,d/nz)
        validate_assets(assets,W,D)
        p['geometry'][pid]={'assets':assets,'bindings':{}}
        # Keep an interior approach free at the declared doorway; this is not a routed aisle.
        approach=min(2.,d/3)
        reserve=dict(x=(W-door)/2,z=D-.8-approach,width=door,depth=approach)
        specs[pid]={'margin':.8+clearance,'reserved':[reserve]}
        reports.append(dict(plant=pid,walls=counts['wall'],columns=counts['column'],roofs=counts['roof_panel'],height=h,door_width=door,approach_depth=approach,clearance=clearance))
    draft=propose(p,clearance=clearance,mesh=mesh,buffers=True,motion=motion,construction=specs)
    q=draft['project'];overlaps=layout_report(q)['overlaps']
    if overlaps:raise ValueError('Coordinated layout has footprint overlaps; no proposal applied')
    # Count every declared relationship, without claiming a route or travel policy.
    flows=[];bybuf={b['id']:b for b in q['buffers']};pa={r['asset'] for r in draft['placements'] if r['motion']}
    for st in q['stations']:
        slots=q['machine_slots'][st['id']];animated=sum(s['asset'] in pa for s in slots)
        for role,bid,qty in ([('input',b,n) for b,n in st['inputs'].items()]+[('output',st['output'],1)]+([('reject',st['reject_to'],1)] if st['reject_to'] else [])):
            flows.append(dict(plant=st['plant'],operation=st['id'],role=role,buffer=bid,material=bybuf[bid]['material'],quantity=qty,machine_slots=len(slots),motion_slots=animated,buffer_asset=q['buffer_access'][bid]['asset']))
    for b in reports:
        pid=b['plant'];placements=[r for r in draft['placements'] if r['plant']==pid]
        b.update(machines=sum(r['role']=='machine' for r in placements),buffers=sum(r['role']=='buffer' for r in placements),motion_slots=sum(r['motion'] for r in placements))
    draft.update(buildings=reports,local_flows=flows)
    draft['limits']+=' Building walls, columns and roof placed first; equipment stays within interior with declared footprint gap and reserved doorway approach. Static geometry only; no structural calculations, egress, vehicle routes, storage sizing or safety certification. Local flow table describes declared relationships, not computed paths. Motion coverage is schematic and incomplete.'
    return draft
