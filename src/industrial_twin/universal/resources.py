"""Explicit physical machine positions and scheduled availability for universal DES.
Slot indexes are zero based and stable within a station. Unmapped slots remain logical.
"""

def validate_resources(p, maps):
    from .project import num
    slots = p.get('machine_slots', {})
    if not isinstance(slots, dict) or sum(len(v) if isinstance(v, list) else 0 for v in slots.values()) > 2000:
        raise ValueError('Invalid machine slot register (maximum 2000 positions)')
    used = {}
    for sid, rows in slots.items():
        st = maps['stations'].get(sid)
        if not st or not isinstance(rows, list) or len(rows) != st['positions']:
            raise ValueError(f'{sid}: machine slot count must match operation positions')
        pid = st['plant']; g = p.get('geometry', {}).get(pid, {})
        assets = {a['id'] for a in g.get('assets', []) if a['type']!='roof_panel'}; bindings = g.get('bindings', {})
        for i, row in enumerate(rows):
            if not isinstance(row, dict) or set(row) != {'asset','outages'} or not isinstance(row['asset'], str):
                raise ValueError(f'{sid}: invalid machine slot')
            aid = row['asset']; primary = bindings.get(sid)
            if i == 0 and primary and aid != primary:
                raise ValueError(f'{sid}: slot 1 must match primary geometry binding')
            if aid:
                if aid not in assets or (pid,aid) in used or any(aid == b and (k != sid or i != 0) for k,b in bindings.items()):
                    raise ValueError(f'{sid}: machine asset missing, duplicated or bound elsewhere')
                used[pid,aid] = sid
            windows = row['outages']
            if not isinstance(windows,list) or len(windows)>30:
                raise ValueError(f'{sid}: invalid machine outage register')
            for w in windows:
                if not isinstance(w,list) or len(w)!=2 or not all(num(v,0,p['days']*1440,True) for v in w) or w[0]>=w[1]:
                    raise ValueError(f'{sid}: invalid machine outage window')
    access=p.get('buffer_access',{})
    if not isinstance(access,dict) or len(access)>250:
        raise ValueError('Invalid buffer access register')
    for bid,e in access.items():
        b=maps['buffers'].get(bid)
        if not b or not isinstance(e,dict) or set(e)!={'asset','x','z'} or not isinstance(e['asset'],str) or not all(num(abs(e[k]) if type(e[k]) in (int,float) else None,0,1000000) for k in ('x','z')):
            raise ValueError(f'{bid}: invalid buffer access point')
        a={x['id'] for x in p.get('geometry',{}).get(b['plant'],{}).get('assets',[]) if x['type']!='roof_panel'}
        if e['asset'] and e['asset'] not in a:
            raise ValueError(f'{bid}: missing buffer access asset')
    handling=p.get('local_handling',{})
    if not isinstance(handling,dict) or len(handling)>250:
        raise ValueError('Invalid local handling register')
    for pid,h in handling.items():
        if pid not in maps['plants'] or not isinstance(h,dict) or set(h)!={'carriers','minutes','stations'} or not num(h['carriers'],1,100,True) or not num(h['minutes'],1,1440,True) or not isinstance(h['stations'],list) or not h['stations'] or not all(isinstance(s,str) and s in maps['stations'] and maps['stations'][s]['plant']==pid for s in h['stations']) or len(set(h['stations']))!=len(h['stations']):
            raise ValueError(f'{pid}: invalid local handling policy')
    missions=p.get('handling_routes',{})
    if not isinstance(missions,dict) or len(missions)>250:
        raise ValueError('Invalid handling waypoint missions')
    for sid,mission in missions.items():
        st=maps['stations'].get(sid)
        if not st or st['plant'] not in handling or sid not in handling[st['plant']]['stations']:
            raise ValueError(f'{sid}: waypoint mission requires enabled local handling for this station')
        if not isinstance(mission,dict) or set(mission)!={'waypoints','speed_m_min','load_min','unload_min'}:
            raise ValueError(f'{sid}: invalid waypoint mission fields')
        pts=mission['waypoints'];pl=maps['plants'][st['plant']]
        if not isinstance(pts,list) or not 2<=len(pts)<=24:
            raise ValueError(f'{sid}: need 2–24 reviewed waypoints')
        for pt in pts:
            if not isinstance(pt,list) or len(pt)!=2 or not all(type(x) in (int,float) and num(x,-1000000,1000000) for x in pt) or abs(pt[0])>pl['width']/2 or abs(pt[1])>pl['depth']/2:
                raise ValueError(f'{sid}: waypoint must be within the hall (centered X/Z metres)')
        if not any(a!=b for a,b in zip(pts,pts[1:])):
            raise ValueError(f'{sid}: zero-length waypoint mission')
        if not num(mission['speed_m_min'],0.1,600) or not all(num(mission[k],0,120,True) for k in ('load_min','unload_min')):
            raise ValueError(f'{sid}: invalid speed or loading/unloading durations')
    rosters=p.get('worker_rosters',{})
    if not isinstance(rosters,dict) or len(rosters)>250:
        raise ValueError('Invalid named worker roster')
    used_workers=set()
    for pid,rows in rosters.items():
        pl=maps['plants'].get(pid)
        if not pl or not isinstance(rows,list) or not 1<=len(rows)<=pl['workers']:
            raise ValueError(f'{pid}: worker roster must have 1 to plant worker count entries')
        for row in rows:
            if not isinstance(row,dict) or set(row)!={'id','role','skills'}:
                raise ValueError(f'{pid}: invalid named worker entry')
            wid=row['id'];skills=row['skills']
            if not isinstance(wid,str) or not 1<=len(wid)<=64 or not all(c.isalnum() or c in '-_.' for c in wid) or wid in used_workers:
                raise ValueError(f'{pid}: duplicate/invalid worker ID')
            used_workers.add(wid)
            if row['role'] not in ('operator','inspector','assembler','maintenance','warehouse'):
                raise ValueError(f'{pid}: unsupported worker role')
            if not isinstance(skills,list) or not skills or len(skills)>80 or len(set(skills))!=len(skills) or any(not isinstance(s,str) or (s!='*' and (s not in maps['stations'] or maps['stations'][s]['plant']!=pid)) for s in skills):
                raise ValueError(f'{pid}: invalid qualified stations')
    return slots
