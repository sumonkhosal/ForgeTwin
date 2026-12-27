"""Reviewable stage-and-lane layout draft for fully mapped native equipment.
Recipe links, not inferred machine moves, establish order. No engineering safety claim.
"""
from copy import deepcopy
from .geometry import capture, layout_report, asset_footprint
from .project import validate, num


def stage_order(stations):
    remain={s['id']:s for s in stations};done=[]
    while remain:
        ready=[s for s in remain.values() if not any(t['output'] in s['inputs'] for t in remain.values())]
        if not ready:raise ValueError('Cyclic or recirculating process; arrange those stations manually')
        for s in ready:done.append(s);del remain[s['id']]
    return done


def propose_flow_layout(p, gap=3.0):
    validate(p)
    if not num(gap,1,8):raise ValueError('Choose a spacing of 1–8 metres')
    if p.get('spatial_routes'):raise ValueError('Existing spatial routes require manual layout review; automatic rearrangement disabled')
    if p.get('detailed_scene'):raise ValueError('Existing detailed scene requires manual layout review')
    q=deepcopy(p);moves=[]
    for pl in p['plants']:
        pid=pl['id'];g=q.get('geometry',{}).get(pid)
        if not g:raise ValueError('Generate plant equipment before arranging lanes: '+pid)
        stations=stage_order([s for s in q['stations'] if s['plant']==pid]);assets=deepcopy(g['assets']);by={a['id']:a for a in assets}
        if not stations:continue
        stages=[]
        for st in stations:
            slots=q.get('machine_slots',{}).get(st['id'],[])
            if len(slots)!=st['positions'] or not all(k['asset'] in by for k in slots):raise ValueError('All machine slots must be mapped: '+st['id'])
            group=[by[k['asset']] for k in slots]
            if any(a['yaw']!=0 for a in group):raise ValueError('Automatic lane layout requires unrotated machine assets: '+st['id'])
            stages.append((st,group))
        # One isolated stage uses a central horizontal bank; multiple stages use two or more parallel lanes.
        widths=[max(asset_footprint(a)[0] for a in group) for st,group in stages]
        maxdepth=max(asset_footprint(a)[1] for st,group in stages for a in group);nlanes=max(len(group) for st,group in stages)
        lane_pitch=maxdepth+gap;total_x=sum(widths)+gap*(len(stages)-1)
        margin=max(3.,gap)
        if len(stages)==1:
            group=stages[0][1];total_x=sum(asset_footprint(a)[0] for a in group)+gap*(len(group)-1)
            if total_x>pl['width']-2*margin:raise ValueError('Machine bank does not fit hall: '+pid)
            cursor=-total_x/2
            for a in group:
                w,d=asset_footprint(a);a['x']=round(cursor+w/2,6);a['z']=0.;cursor+=w+gap
            bank_min=-maxdepth/2;bank_max=maxdepth/2
        else:
            bank_width=(nlanes-1)*lane_pitch+maxdepth
            if total_x>pl['width']-2*margin or bank_width>pl['depth']-2*margin:raise ValueError('Parallel lines do not fit hall: '+pid)
            cursor=-total_x/2
            for width,(st,group) in zip(widths,stages):
                for i,a in enumerate(group):a['x']=round(cursor+width/2,6);a['z']=round((i-(len(group)-1)/2)*lane_pitch,6)
                cursor+=width+gap
            bank_min=-bank_width/2;bank_max=bank_width/2
        # Explicitly mapped storage only. Reserve separate input/output staging rows; do not resize.
        stores=[]
        for b in q['buffers']:
            if b['plant']!=pid:continue
            a=by.get(q.get('buffer_access',{}).get(b['id'],{}).get('asset'))
            if a and a not in stores and a['type'] in ('storage_zone','rack'):stores.append(a)
        chunks=[stores[:(len(stores)+1)//2],stores[(len(stores)+1)//2:]]
        for direction,row in zip([-1,1],chunks):
            if not row:continue
            if any(a['yaw']!=0 for a in row):raise ValueError('Staging layout requires unrotated storage assets')
            widths2=[asset_footprint(a)[0] for a in row];depth2=max(asset_footprint(a)[1] for a in row);spacing=max(2,gap);extent=sum(widths2)+spacing*(len(row)-1)
            z=(bank_min-gap-depth2/2) if direction<0 else (bank_max+gap+depth2/2)
            if extent>pl['width']-2*margin or abs(z)+depth2/2>pl['depth']/2-margin:raise ValueError('Staging row does not fit: '+pid)
            cursor=-extent/2
            for a,w in zip(row,widths2):a['x']=round(cursor+w/2,6);a['z']=round(z,6);cursor+=w+spacing
        for a in assets:
            original=next(x for x in g['assets'] if x['id']==a['id'])
            if (a['x'],a['z'])!=(original['x'],original['z']):moves.append({'plant':pid,'asset':a['id'],'x':a['x'],'z':a['z']})
        q=capture(q,pid,assets,g['bindings'])
    validate(q);overlaps=layout_report(q)['overlaps']
    if overlaps:raise ValueError('Proposed lanes overlap existing equipment or structure; retain original and adjust manually: '+str(overlaps[:3]))
    return {'project':q,'moves':moves,'limits':'Recipe-ordered schematic stage layout, no verified clearance, storage sizing, material path design or robot reach.'}
