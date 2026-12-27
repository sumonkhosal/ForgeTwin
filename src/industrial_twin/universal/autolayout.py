"""Reviewed, deterministic factory layout proposals from user-declared operations.
No cycle-time, demand, capacity, safety rating or routing assumptions are inferred.
"""
from copy import deepcopy
from importlib import resources
import json, math, re
from .project import validate, num
from .geometry import NATIVE, proxy, validate_assets, layout_report
from .spatial import resolve_spatial

MODELS = {'cnc':'legacy_cnc','lathe':'legacy_lathe','weld':'legacy_weld','press':'legacy_press',
          'bench':'legacy_bench','test':'legacy_test','tank':'legacy_tank','paint':'legacy_paint_booth',
          'oven':'legacy_oven','lift':'legacy_lift','gantry':'overhead_xyz_gantry_reference',
          'conveyor':'conveyor_pallet_reference','robot':'cobot_ur10e_reference','robot_heavy':'heavy_robot_fenced_reference',
          'press_brake':'press_brake_reference','column_drill':'column_drill_reference'}
ELECTRONICS_KINDS=('pcb_etch','pcb_drill','aoi','smt_printer','smt_placer','reflow_oven','electronics_tester','packaging_cell')
MODELS.update({k:'electronics_'+k for k in ELECTRONICS_KINDS})
# Optional visual-only motion defaults, not equipment specifications.
MOTIONS = {'press':('y',-.18),'press_brake':('y',-.18),'column_drill':('y',-.12),
           'cnc':('x',.18),'lathe':('yaw',180),'weld':('z',.18),'gantry':('x',.24),
           'conveyor':('x',.24),'lift':('y',.24)}
MOTIONS.update({'pcb_drill':('y',-.12),'smt_printer':('x',.18),'smt_placer':('x',.24),'reflow_oven':('x',.24),'packaging_cell':('y',-.12)})
EXCLUDED={'roof_panel','aisle_marker','camera','rfid'}

def models():
    root=resources.files('industrial_twin').joinpath('static')
    out={}
    for name in ('universal_mesh_catalog_v142.json','universal_mesh_catalog_v150.json','universal_mesh_catalog_v197.json'):
        out.update(json.loads(root.joinpath(name).read_text(encoding='utf8')))
    return out

def _new_id(base,used):
    base=re.sub(r'[^A-Za-z0-9_-]','-',base)[:54] or 'asset'
    key=base;n=2
    while key in used:key=f'{base}-{n}';n+=1
    used.add(key);return key

def _location(w,d,pl,boxes,gap,interior_margin=0):
    # Scan lower-left edges of existing rectangular footprints using a bounded
    # candidate search instead of an unbounded solver.
    margin=max(.15,gap,interior_margin)
    xs={margin};zs={margin}
    for b in boxes:
        xs.add(round(b['x']+b['width']+gap,8));zs.add(round(b['z']+b['depth']+gap,8))
    xs=sorted(x for x in xs if x>=interior_margin-1e-8 and x+w<=pl['width']-margin+1e-8)
    zs=sorted(z for z in zs if z>=interior_margin-1e-8 and z+d<=pl['depth']-margin+1e-8)
    for z in zs:
        for x in xs:
            if all(x+w+gap<=b['x']+1e-8 or b['x']+b['width']+gap<=x+1e-8 or z+d+gap<=b['z']+1e-8 or b['z']+b['depth']+gap<=z+1e-8 for b in boxes):
                return x+w/2-pl['width']/2,z+d/2-pl['depth']/2
    raise ValueError('No placement found for %.2f × %.2f m in %s with %.2f m clearance; enlarge hall, reduce clearance or place manually.'%(w,d,pl['id'],gap))

def propose(project,plant=None,clearance=.75,mesh=True,buffers=False,motion=False,construction=None):
    """Return a complete validated draft and a review table; never mutate input.
    Only creates missing slots, does not adopt unknown existing equipment. Existing
    bindings, outages, geometry, recipes and policies remain authoritative.
    """
    m=validate(project)
    if plant is not None and (not isinstance(plant,str) or plant not in m['plants']):raise ValueError('Select an existing plant or all plants')
    if not num(clearance,.15,5) or any(type(v) is not bool for v in (mesh,buffers,motion)):raise ValueError('Invalid layout options; clearance 0.15–5 m')
    p=deepcopy(project);p.setdefault('geometry',{});p.setdefault('machine_slots',{})
    library=models() if mesh else {}; rows=[];warnings=[]
    for pl in p['plants']:
        pid=pl['id']
        if plant is not None and pid!=plant:continue
        g=p['geometry'].setdefault(pid,{'assets':[],'bindings':{}})
        used={a['id'] for a in g['assets']};byid={a['id']:a for a in g['assets']}
        boxes=[proxy(a,pl['width'],pl['depth']) for a in g['assets'] if a['type'] not in EXCLUDED]
        spec=(construction or {}).get(pid,{})
        if spec:boxes.extend(spec['reserved'])
        def place(base,name,kind,w,d,h,model=None):
            if len(g['assets'])>=250:raise ValueError(f'{pid}: 250 asset limit reached')
            x,z=_location(w,d,pl,boxes,clearance,spec.get('margin',0)); aid=_new_id(base,used)
            a=dict(id=aid,name=name[:90],type='custom_mesh' if model else kind,x=x,z=z,yaw=0,params=dict(width=w,depth=d,height=h))
            if model:a['mesh']=library[model]['mesh']
            g['assets'].append(a);byid[aid]=a;boxes.append(proxy(a,pl['width'],pl['depth']));return a
        for st in [s for s in p['stations'] if s['plant']==pid]:
            sid=st['id'];primary=g['bindings'].get(sid,'')
            slots=p['machine_slots'].setdefault(sid,[{'asset':primary if i==0 else '', 'outages':[]} for i in range(st['positions'])])
            kind=st['kind'].strip().lower();model=MODELS.get(kind) if mesh else None
            generic=kind if kind in NATIVE and kind not in ('custom_mesh','wall','column','fence','aisle_marker','roof_panel','storage_zone','loading_dock') else 'bench'
            w,d,h=st['width'],st['depth'],st['height']
            for i,slot in enumerate(slots):
                if slot['asset']:continue
                a=place(f'auto-{sid}-{i+1}',f'{st["name"]} · {i+1}',generic,w,d,h,model)
                slot['asset']=a['id'];animated=False
                if motion and kind in MOTIONS:
                    axis,ratio=MOTIONS[kind];travel=ratio if axis=='yaw' else ratio*min(w,d,h,2)
                    reg=p.setdefault('motion_profiles',{}).setdefault(pid,[])
                    if len(reg)>=100:raise ValueError(f'{pid}: motion attachment budget exceeded')
                    reg.append(dict(id=_new_id(a['id']+'-motion',{r['id'] for r in reg}),asset=a['id'],axis=axis,travel=travel,cycles=1,x=0,y=h*.65,z=0,width=max(.02,w*.18),depth=max(.02,d*.18),height=max(.02,h*.12)))
                    animated=True
                rows.append(dict(plant=pid,role='machine',reference=sid,slot=i+1,asset=a['id'],model=model or generic,x=round(a['x'],3),z=round(a['z'],3),motion=animated))
                if not model and generic!=kind:warnings.append(f'{sid}: {kind!r} uses generic bench proxy; review or replace geometry.')
            if not primary and slots[0]['asset']:
                g['bindings'][sid]=slots[0]['asset'];st.update(proxy(byid[slots[0]['asset']],pl['width'],pl['depth']))
        if buffers:
            access=p.setdefault('buffer_access',{})
            for b in [b for b in p['buffers'] if b['plant']==pid and b['id'] not in access]:
                a=place('auto-buffer-'+b['id'],'Buffer '+b['id'],'storage_zone',1,1,.3)
                # Offset is a schematic access marker; route feasibility is not inferred.
                access[b['id']]={'asset':a['id'],'x':0,'z':.5+clearance/2}
                rows.append(dict(plant=pid,role='buffer',reference=b['id'],slot='',asset=a['id'],model='storage_zone',x=round(a['x'],3),z=round(a['z'],3),motion=False))
        validate_assets(g['assets'],pl['width'],pl['depth'])
    # No existing routes may become silently infeasible.
    resolve_spatial(p,validate(p))
    links=[dict(route=r['id'],source=r['source'],destination=r['destination'],same_hall=m['buffers'][r['source']]['plant']==m['buffers'][r['destination']]['plant'],endpoints_ready=all(k in p.get('buffer_access',{}) for k in (r['source'],r['destination'])),policy='existing spatial' if r['id'] in p.get('spatial_routes',{}) else 'unchanged declared timing') for r in p['routes']]
    return dict(project=p,placements=rows,connections=links,warnings=list(dict.fromkeys(warnings)),limits='Greedy axis-aligned layout, requested footprint gap, no guaranteed optimality or certified access. Model meshes scaled to declared station envelope. Buffer footprints are 1 m placeholders, not capacity sizing. Optional motion is schematic. Existing process times, staffing, recipes, route policies and capacity unchanged.')
