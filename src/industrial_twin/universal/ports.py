"""ForgeTwin v2.15 — reviewed staging locations and opt-in shared LOAD reservation.

Plan-level resource contention only. This module does not simulate gripping,
fixture contact, physical material poses, door interlocks or safety controls.
"""
from copy import deepcopy
import math
import re
from .lab_evidence import digest, digest_matches, _need
from .layout_audit import geometry_stamp
from .handoffs import recipe_signature

SCHEMA='forgetwin-spatial-handoff-v215-1'
ID=re.compile(r'^[A-Za-z0-9_.-]{1,64}$')


def _point(x, plant):
    return (isinstance(x, list) and len(x)==2 and all(type(v) in (int,float) and
            math.isfinite(v) for v in x) and
            -plant['width']/2 <= x[0] <= plant['width']/2 and
            -plant['depth']/2 <= x[1] <= plant['depth']/2)


def _check(project,row):
    _need(isinstance(row,dict) and set(row)=={'schema','station','plant','pickup_xy','dropoff_xy',
          'shared_staging_id','geometry_sha256','handoff_sha256','assumption','review_sha256'},
          'unexpected v2.15 port fields')
    station=next((s for s in project['stations'] if s['id']==row['station']),None)
    _need(station is not None and row['schema']==SCHEMA and station['plant']==row['plant'],
          'port station or plant mismatch')
    plant=next(p for p in project['plants'] if p['id']==row['plant'])
    _need(_point(row['pickup_xy'],plant) and _point(row['dropoff_xy'],plant),
          'pickup and dropoff points must be finite and inside the hall')
    # Station positions are south/west anchored. Input xy are hall-centred.
    cx=station['x']+station['width']/2-plant['width']/2
    cz=station['z']+station['depth']/2-plant['depth']/2
    for xy in (row['pickup_xy'],row['dropoff_xy']):
        distance=math.hypot(max(0,abs(xy[0]-cx)-station['width']/2),
                            max(0,abs(xy[1]-cz)-station['depth']/2))
        _need(distance <= 4.0,'staging point must be within 4 m of its station footprint (planning only)')
    _need(isinstance(row['shared_staging_id'],str) and ID.fullmatch(row['shared_staging_id']),
          'shared staging point needs a stable ID')
    _need(isinstance(row['assumption'],str) and 8<=len(row['assumption'].strip())<=240,
          'describe the planned handoff assumptions (8–240 characters)')
    h=project.get('workcell_handoffs',{}).get(row['station'])
    _need(h is not None and row['handoff_sha256']==h['review_sha256'],
          'review a v2.14 handoff first, or re-review after handoff changes')
    _need(row['geometry_sha256']==geometry_stamp(project,row['plant']),
          'hall geometry changed: staging location must be reviewed again')
    _need(digest_matches({k:v for k,v in row.items() if k!='review_sha256'}, row['review_sha256']),
          'spatial handoff checksum mismatch')


def validate_ports(project, maps=None):
    ports=project.get('workcell_ports',{})
    _need(isinstance(ports,dict) and len(ports)<=250,'invalid v2.15 staging register')
    shared={}
    for station,row in ports.items():
        _need(isinstance(row,dict) and station==row.get('station'), 'port key differs from station')
        _check(project,row)
        key=(row['plant'],row['shared_staging_id'])
        if key in shared:
            _need(math.dist(row['pickup_xy'],shared[key])<=3.0,
                  'stations sharing a staging ID need pickup points within 3 m')
        else: shared[key]=row['pickup_xy']
    return ports


def preview(project,station,pickup_xy,dropoff_xy,shared_staging_id,assumption):
    from .project import validate
    validate(project)
    s=next((s for s in project['stations'] if s['id']==station),None)
    _need(s is not None,'unknown station')
    plant=next(p for p in project['plants'] if p['id']==s['plant'])
    _need(_point(pickup_xy,plant) and _point(dropoff_xy,plant),
          'pickup and dropoff points must be finite and inside the hall')
    h=project.get('workcell_handoffs',{}).get(station)
    _need(h is not None,'enable the v2.14 operational handoff first')
    candidate={'schema':SCHEMA,'station':station,'plant':s['plant'],
        'pickup_xy':pickup_xy,'dropoff_xy':dropoff_xy,
        'shared_staging_id':shared_staging_id,
        'geometry_sha256':geometry_stamp(project,s['plant']),
        'handoff_sha256':h['review_sha256'],
        'assumption':assumption.strip() if isinstance(assumption,str) else assumption}
    candidate['review_sha256']=digest(candidate)
    temp=deepcopy(project)
    temp.setdefault('workcell_ports',{})[station]=candidate
    validate_ports(temp)
    return {'candidate':candidate,'summary':{'station':station,'plant':s['plant'],
        'load_reservation_min':h['load_min'],'shared_staging_id':shared_staging_id,
        'pickup_xy':pickup_xy,'dropoff_xy':dropoff_xy},
        'warning':'A shared staging ID serializes job-start LOAD windows only. No unloading collision, travel, gripper, door/sensor or safety logic.'}


def apply(project,candidate):
    from .project import validate
    validate(project)
    _need(isinstance(candidate,dict),'missing reviewed port candidate')
    result=deepcopy(project)
    from .coordination import clear_dependent
    clear_dependent(result,candidate.get('station'))
    result.setdefault('workcell_ports',{})[candidate.get('station')]=deepcopy(candidate)
    validate(result)
    return result


def delete(project,station):
    from .project import validate
    result=deepcopy(project)
    from .coordination import clear_dependent
    clear_dependent(result,station)
    _need(station in result.get('workcell_ports',{}),'no spatial handoff at station')
    del result['workcell_ports'][station]
    if not result['workcell_ports']:del result['workcell_ports']
    validate(result)
    return result


def clear_dependent(project,station):
    """Called by handoff/evidence removal before downstream validation."""
    from .coordination import clear_dependent as clear_coordination
    clear_coordination(project,station)
    project.get('workcell_ports',{}).pop(station,None)
    if not project.get('workcell_ports'):project.pop('workcell_ports',None)
