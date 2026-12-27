"""ForgeTwin 3.0: optional simulated fixed conveyor transfers.

Unit-capacity and route timing are planning assumptions, not PLC/guarding evidence.
The universal ledger and FIFO trace retain custody/stock authority.
"""
import math
import re

ID = re.compile(r'^[A-Za-z0-9_.-]{1,64}$')
KEYS = {'id','plant','source','destination','waypoints','speed_m_min',
        'load_min','unload_min','capacity_units','batch_units','interval_min','assumption'}


def validate_conveyors(project, maps):
    rows=project.get('conveyor_lines', [])
    if not isinstance(rows,list) or len(rows)>12:
        raise ValueError('Conveyors: expected a list of up to 12 configured lines')
    ids=set();pairs=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!=KEYS:
            raise ValueError('Conveyors: unexpected or missing configuration fields')
        rid=row['id']
        if not isinstance(rid,str) or not ID.fullmatch(rid) or rid in ids:
            raise ValueError('Conveyors: invalid or duplicate ID')
        ids.add(rid)
        plant=maps['plants'].get(row['plant'])
        a=maps['buffers'].get(row['source']);b=maps['buffers'].get(row['destination'])
        if plant is None or a is None or b is None or a['plant']!=row['plant'] or b['plant']!=row['plant'] or a['material']!=b['material'] or a['id']==b['id']:
            raise ValueError(f'Conveyor {rid}: use two different same-material buffers in one plant')
        pair=(row['source'],row['destination'])
        if pair in pairs:
            raise ValueError(f'Conveyor {rid}: duplicate source/destination link')
        pairs.add(pair)
        pts=row['waypoints']
        if not isinstance(pts,list) or not 2<=len(pts)<=20:
            raise ValueError(f'Conveyor {rid}: 2–20 author-declared route points required')
        for pt in pts:
            if not isinstance(pt,list) or len(pt)!=2 or any(type(n) not in (int,float) or not math.isfinite(n) for n in pt):
                raise ValueError(f'Conveyor {rid}: route positions must be finite XY metre pairs')
            if not -plant['width']/2<=pt[0]<=plant['width']/2 or not -plant['depth']/2<=pt[1]<=plant['depth']/2:
                raise ValueError(f'Conveyor {rid}: route outside declared hall')
        if distance(row)<.1:
            raise ValueError(f'Conveyor {rid}: travel path must have nonzero length')
        for key,lo,hi,integer in (
            ('speed_m_min',.1,300,False),('load_min',0,60,True),('unload_min',0,60,True),
            ('capacity_units',1,1000,True),('batch_units',1,1000,True),('interval_min',1,1440,True)):
            v=row[key]
            if type(v) not in ((int,) if integer else (int,float)) or not math.isfinite(v) or not lo<=v<=hi:
                raise ValueError(f'Conveyor {rid}: invalid {key}')
        if row['batch_units']>row['capacity_units']:
            raise ValueError(f'Conveyor {rid}: dispatch batch cannot exceed in-flight capacity')
        if not isinstance(row['assumption'],str) or not 8<=len(row['assumption'].strip())<=240:
            raise ValueError(f'Conveyor {rid}: explain physical assumptions (8–240 chars)')
    return {r['id']:r for r in rows}


def distance(row):
    return sum(math.dist(a,b) for a,b in zip(row['waypoints'],row['waypoints'][1:]))


def duration(row):
    return row['load_min'] + max(1,math.ceil(distance(row)/row['speed_m_min'])) + row['unload_min']
