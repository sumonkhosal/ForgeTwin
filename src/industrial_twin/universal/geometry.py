"""Explicit round-trip between project-local plant geometry and existing fixed-hall editor.
Geometry stored in portable projects, no silent modifications of the shared world.
"""
from copy import deepcopy
import math, re
from industrial_twin.factory3d.world import WIDTH, DEPTH, DEFAULT_ASSETS, BOUNDS, footprint, validate_asset

# Generic native equipment classes, intentionally schematic and configurable.
NATIVE={
    "bench":(2.0,1.0,1.2), "lathe":(3.0,1.6,1.8), "weld":(5.0,4.0,2.5),
    "press":(5.0,4.0,4.0), "tank":(5.0,3.0,2.2), "paint":(5.0,4.0,3.0),
    "oven":(5.0,4.0,3.0), "lift":(4.0,3.0,2.5), "test":(3.0,2.0,2.0),
    "wall":(6.0,.2,3.0), "column":(.4,.4,4.0), "fence":(4.0,.2,2.0), "aisle_marker":(5.0,2.0,.1),
    "beverage_tank":(6.,4.,4.), "beverage_carbonator":(6.,4.,4.),
    "beverage_filler":(12.,5.,4.), "beverage_former":(6.,4.,4.),
    "beverage_case_maker":(6.,4.,3.), "beverage_inspection":(4.,3.,2.5),
    "beverage_packer":(8.,5.,4.), "beverage_dispatch":(4.,3.,2.5),
    "roof_panel":(6.0,4.0,4.0), "storage_zone":(5.0,4.0,0.3), "loading_dock":(5.0,4.0,1.2), "custom_mesh":(1.0,1.0,1.0),
}
NATIVE_BOUNDS={"width":(.2,100),"depth":(.2,100),"height":(.1,30)}

def asset_footprint(asset):
    if asset["type"] in NATIVE:return asset["params"]["width"],asset["params"]["depth"]
    return footprint(asset)


def proxy(asset, width=WIDTH, depth=DEPTH):
    w,d=asset_footprint(asset); a=math.radians(asset['yaw']); c,s=abs(math.cos(a)),abs(math.sin(a))
    w,d=c*w+s*d,s*w+c*d
    return dict(x=asset['x']+width/2-w/2,z=asset['z']+depth/2-d/2,width=w,depth=d,height=asset['params'].get('height',2))


def validate_geometry(p):
    if not isinstance(p,dict) or not isinstance(p.get('plants'),list) or not isinstance(p.get('stations'),list):raise ValueError('Invalid project')
    geometry=p.get('geometry',{})
    if not isinstance(geometry,dict):raise ValueError('Geometry must be an object keyed by plant ID')
    plants={x['id']:x for x in p['plants']}; stations={x['id']:x for x in p['stations']}
    for pid,g in geometry.items():
        if pid not in plants or not isinstance(g,dict) or set(g)!={'assets','bindings'}:raise ValueError('Invalid plant geometry record')
        pl=plants[pid]; validate_assets(g['assets'],pl['width'],pl['depth'])
        assets={x['id']:x for x in g['assets']}; bindings=g['bindings']
        if not isinstance(bindings,dict) or not all(isinstance(v,str) for v in bindings.values()) or len(set(bindings.values()))!=len(bindings):raise ValueError('Each asset and operation may be bound once')
        for sid,aid in bindings.items():
            if sid not in stations or stations[sid]['plant']!=pid or aid not in assets or assets[aid]['type']=='roof_panel':raise ValueError('Geometry binding references missing or cross-plant records')
            for k,v in proxy(assets[aid],pl['width'],pl['depth']).items():
                if abs(stations[sid][k]-v)>1e-7:raise ValueError(f'{sid}: linked proxy geometry differs from asset; synchronize through Project 3D')
    return geometry


def capture(p,pid,assets,bindings):
    """Update chosen plant atomically, keep process data; new equipment stays unbound."""
    p=deepcopy(p)
    if not isinstance(p,dict) or not isinstance(p.get('plants'),list) or not isinstance(p.get('stations'),list):raise ValueError('Invalid project')
    if not isinstance(pid,str) or not isinstance(bindings,dict):raise ValueError('Select plant and mappings')
    pl=next((x for x in p['plants'] if x['id']==pid),None)
    if pl is None:raise ValueError('Select an existing plant')
    validate_assets(assets,pl['width'],pl['depth'])
    byid={x['id']:x for x in assets}
    for sid,aid in bindings.items():
        st=next((x for x in p['stations'] if x['id']==sid and x['plant']==pid),None)
        if st is None or not isinstance(aid,str) or aid not in byid:raise ValueError('Unknown operation or asset binding')
        st.update(proxy(byid[aid],pl['width'],pl['depth']))
    p.setdefault('geometry',{})[pid]={'assets':deepcopy(assets),'bindings':deepcopy(bindings)}
    validate_geometry(p)
    if p.get('machine_slots') or p.get('buffer_access'):
        from .resources import validate_resources
        validate_resources(p,{k:{r['id']:r for r in p[k]} for k in ('plants','stations','buffers')})
    from .motion import validate_motion_profiles
    validate_motion_profiles(p)
    from .assembly import validate_assemblies
    validate_assemblies(p)
    from .detail import validate_detail
    validate_detail(p,{k:{r['id']:r for r in p[k]} for k in ('plants','stations')})
    return p


def validate_assets(assets,width,depth):
    if not isinstance(assets,list) or len(assets)>250:raise ValueError('Plant supports up to 250 assets')
    ids=set(); checked_meshes=set()
    for a in assets:
        if isinstance(a,dict) and a.get('type') in NATIVE:
            required={'id','type','name','x','z','yaw','params'}|({'mesh'} if a['type']=='custom_mesh' else set())
            if set(a)!=required or not isinstance(a['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',a['id']) or not isinstance(a['name'],str) or not 1<=len(a['name'])<=90:raise ValueError('Invalid native equipment ID/name')
            def finite(v,lo,hi):return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
            if not finite(a['x'],-width/2,width/2) or not finite(a['z'],-depth/2,depth/2) or not finite(a['yaw'],-360,360):raise ValueError('Invalid native transform')
            if not isinstance(a['params'],dict) or set(a['params'])!=set(NATIVE_BOUNDS) or any(not finite(a['params'][k],*v) for k,v in NATIVE_BOUNDS.items()):raise ValueError('Invalid native dimensions')
            if a['type']=='custom_mesh' and id(a['mesh']) not in checked_meshes:
                mesh=a['mesh']
                if not isinstance(mesh,dict) or set(mesh)!={'vertices','triangles'}:raise ValueError('Invalid mesh format')
                vs,ts=mesh['vertices'],mesh['triangles']
                if not isinstance(vs,list) or not 3<=len(vs)<=3000 or not isinstance(ts,list) or not 1<=len(ts)<=2000:raise ValueError('OBJ limit 3000 vertices / 2000 triangles')
                if any(not isinstance(v,list) or len(v)!=3 or any(not finite(x,0,1) for x in v) for v in vs):raise ValueError('Invalid normalized mesh vertex')
                if any(not isinstance(t,list) or len(t)!=3 or any(type(i) is not int or not 0<=i<len(vs) for i in t) or len(set(t))!=3 for t in ts):raise ValueError('Invalid mesh triangle')
                checked_meshes.add(id(mesh))
            box=proxy(a,width,depth)
            if box['x']<.15 or box['z']<.15 or box['x']+box['width']>width-.15 or box['z']+box['depth']>depth-.15:raise ValueError('Equipment exceeds hall boundary')
        else:validate_asset(a,width,depth)
        if a['id'] in ids:raise ValueError('Duplicate asset ID')
        ids.add(a['id'])


def catalog():
    templates={a['type']:deepcopy(a) for a in reversed(DEFAULT_ASSETS)}
    for typ in ('gantry','press_brake','column_drill','robot_heavy'):
        templates[typ]={'id':typ,'type':typ,'name':typ.replace('_',' ').title(),'x':0,'z':0,'yaw':0,'params':{k:(v[0]+v[1])/2 for k,v in BOUNDS[typ].items()}}
    templates['robot_heavy']['params']['gate_state']=0
    for typ,(w,d,h) in NATIVE.items():
        if typ=='custom_mesh':continue
        templates[typ]={'id':typ,'type':typ,'name':typ.replace('_',' ').title(),'x':0,'z':0,'yaw':0,'params':{'width':w,'depth':d,'height':h}}
    return {'templates':templates,'bounds':dict(BOUNDS,**{k:NATIVE_BOUNDS for k in NATIVE}),'native_only':list(NATIVE)}


def layout_report(p):
    """Conservative planar bounding-box overlaps, not certified geometric collision checking."""
    geometry=validate_geometry(p); rows=[]
    for pl in p['plants']:
        pid=pl['id'];g=geometry.get(pid,{'assets':[],'bindings':{}});boxes=[]
        for a in g['assets']:
            if a['type'] in ('camera','rfid','aisle_marker','roof_panel'):continue
            boxes.append((a['id'],proxy(a,pl['width'],pl['depth'])))
        for r in p['stations']:
            if r['plant']==pid and r['id'] not in g['bindings'] and not any(a['asset'] for a in p.get('machine_slots',{}).get(r['id'],[])):boxes.append(('operation:'+r['id'],r))
        for i,(aid,a) in enumerate(boxes):
            for bid,b in boxes[i+1:]:
                dx=min(a['x']+a['width'],b['x']+b['width'])-max(a['x'],b['x']);dz=min(a['z']+a['depth'],b['z']+b['depth'])-max(a['z'],b['z'])
                if dx>1e-7 and dz>1e-7:rows.append({'plant':pid,'first':aid,'second':bid,'bounding_overlap_m2':round(dx*dz,4)})
    return {'overlaps':rows,'limits':'Conservative axis-aligned footprint overlap; excludes cameras, RFID, aisle markings and display-only overhead roof panels; no motion or clearance validation.'}


def native_route(p,pid,start,end,clearance=.5,grid=.5,_validated=None):
    """Bounded conservative A* on an editable hall. Coordinates hall-centred metres.
    Returns a layout planning result, never a vehicle/robot safety validation.
    """
    import heapq
    from .project import validate,num
    m=validate(p) if _validated is None else _validated;pl=m['plants'].get(pid)
    if not pl or not num(clearance,0,5) or not num(grid,.25,5):raise ValueError('Select plant, grid 0.25–5 m and clearance 0–5 m')
    w,d=pl['width'],pl['depth'];nx,nz=math.floor(w/grid),math.floor(d/grid)
    if nx*nz>100000 or nx<2 or nz<2:raise ValueError('Grid budget exceeded; choose larger spacing or hall')
    def cell(a):
        if not isinstance(a,list) or len(a)!=2 or not num(a[0],-w/2,w/2) or not num(a[1],-d/2,d/2):raise ValueError('Point outside selected hall')
        return (round((a[0]+w/2)/grid),round((a[1]+d/2)/grid))
    src,dst=cell(start),cell(end);g=p.get('geometry',{}).get(pid,{'assets':[],'bindings':{}})
    boxes=[proxy(a,w,d) for a in g['assets'] if a['type'] not in ('camera','rfid','forklift','aisle_marker','roof_panel')]
    boxes.extend(r for r in p['stations'] if r['plant']==pid and r['id'] not in g['bindings'] and not any(a['asset'] for a in p.get('machine_slots',{}).get(r['id'],[])))
    occupied=set();pad=clearance+grid/2
    for a in boxes:
        for x in range(max(0,math.ceil((a['x']-pad)/grid)),min(nx,math.floor((a['x']+a['width']+pad)/grid))+1):
            for z in range(max(0,math.ceil((a['z']-pad)/grid)),min(nz,math.floor((a['z']+a['depth']+pad)/grid))+1):occupied.add((x,z))
    def free(c):return clearance<=c[0]*grid<=w-clearance and clearance<=c[1]*grid<=d-clearance and c not in occupied
    if not free(src) or not free(dst):raise ValueError('Start or end grid cell blocked by equipment or wall clearance')
    queue=[(0,0,src)];dist={src:0};parent={}
    while queue:
        _,cost,c=heapq.heappop(queue)
        if cost!=dist[c]:continue
        if c==dst:break
        for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
            n=(c[0]+dx,c[1]+dz)
            if not free(n) or cost+1>=dist.get(n,math.inf):continue
            dist[n]=cost+1;parent[n]=c;heapq.heappush(queue,(cost+1+abs(n[0]-dst[0])+abs(n[1]-dst[1]),cost+1,n))
    if dst not in dist:raise ValueError('No route on selected grid')
    path=[dst]
    while path[-1]!=src:path.append(parent[path[-1]])
    path.reverse();points=[path[0]]
    for a,b,c in zip(path,path[1:],path[2:]):
        if (b[0]-a[0],b[1]-a[1])!=(c[0]-b[0],c[1]-b[1]):points.append(b)
    if len(path)>1:points.append(dst)
    return {'plant':pid,'waypoints':[[round(x*grid-w/2,5),round(z*grid-d/2,5)] for x,z in points],'distance_m':round(dist[dst]*grid,5),'grid_m':grid,'clearance_m':clearance,'limits':'Static conservative footprint routing on snapped cells. Does not model vehicle turning radius, traffic, dynamic obstacles, real collision safety or simulation travel time.'}
