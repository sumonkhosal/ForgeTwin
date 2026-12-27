"""v2.16 opt-in DES resource scheduling for shared LOAD + UNLOAD areas.

This is a declared planning resource lock and source-bound finite-state event log.
It is not a safety-rated equipment interlock or proof of physical material transfer.
"""
from copy import deepcopy
import math
from .lab_evidence import digest, digest_matches, _need

SCHEMA='forgetwin-workcell-coordination-v216-1'
MODE='shared_load_unload'


def _check(project,row):
    _need(isinstance(row,dict) and set(row)=={'schema','station','plant','mode',
        'port_review_sha256','handoff_review_sha256','assumption','review_sha256'},
        'unexpected coordination fields')
    st=next((x for x in project['stations'] if x['id']==row['station']),None)
    _need(st is not None and row['schema']==SCHEMA and row['mode']==MODE and row['plant']==st['plant'],
        'coordination station/plant/mode mismatch')
    port=project.get('workcell_ports',{}).get(row['station'])
    handoff=project.get('workcell_handoffs',{}).get(row['station'])
    _need(port is not None and handoff is not None,'review a spatial staging point and operational handoff first')
    _need(row['port_review_sha256']==port['review_sha256'] and
          row['handoff_review_sha256']==handoff['review_sha256'],
          'staging or handoff evidence changed: review the coordination policy again')
    _need(math.dist(port['pickup_xy'],port['dropoff_xy'])<=3,
          'shared loading/unloading coordination requires a dropoff within 3 m of pickup')
    _need(isinstance(row['assumption'],str) and 8<=len(row['assumption'].strip())<=240,
          'document the unverified bidirectional staging assumptions (8–240 characters)')
    _need(digest_matches({k:v for k,v in row.items() if k!='review_sha256'}, row['review_sha256']),
          'coordination checksum mismatch')


def validate_coordination(project,maps=None):
    rows=project.get('workcell_coordination',{})
    _need(isinstance(rows,dict) and len(rows)<=250,'invalid coordination register')
    shared_dropoffs={}
    for sid,row in rows.items():
        _need(isinstance(sid,str) and isinstance(row,dict) and sid==row.get('station'),
              'coordination register key mismatch')
        _check(project,row)
        port=project['workcell_ports'][sid]
        key=(port['plant'],port['shared_staging_id'])
        if key in shared_dropoffs:
            _need(math.dist(port['dropoff_xy'],shared_dropoffs[key])<=3,
                  'stations sharing a bidirectional dock require unload points within 3 m')
        else: shared_dropoffs[key]=port['dropoff_xy']
    return rows


def preview(project,station,assumption):
    from .project import validate
    validate(project)
    st=next((x for x in project['stations'] if x['id']==station),None)
    _need(st is not None,'unknown station')
    port=project.get('workcell_ports',{}).get(station)
    h=project.get('workcell_handoffs',{}).get(station)
    _need(port is not None and h is not None,'review the v2.15 staging and v2.14 handoff first')
    candidate={'schema':SCHEMA,'station':station,'plant':st['plant'],'mode':MODE,
        'port_review_sha256':port['review_sha256'],'handoff_review_sha256':h['review_sha256'],
        'assumption':assumption.strip() if isinstance(assumption,str) else assumption}
    candidate['review_sha256']=digest(candidate)
    _check(project,candidate)
    return {'candidate':candidate,'summary':{'station':station,'plant':st['plant'],
        'shared_staging_id':port['shared_staging_id'],'load_min':h['load_min'],
        'unload_min':h['unload_min']},
        'warning':'This is an exclusive DES lock and not an interlocked physical robot or safety system. Unload queues extend workcell and assigned-worker occupancy.'}


def apply(project,candidate):
    from .project import validate
    validate(project)
    _need(isinstance(candidate,dict),'missing coordination candidate')
    result=deepcopy(project)
    result.setdefault('workcell_coordination',{})[candidate.get('station')]=deepcopy(candidate)
    validate(result)
    return result


def delete(project,station):
    from .project import validate
    result=deepcopy(project)
    _need(station in result.get('workcell_coordination',{}),'no coordination policy at station')
    clear_dependent(result,station)
    validate(result)
    return result


def clear_dependent(project,station):
    from .sequence import clear_dependent as clear_sequence
    clear_sequence(project,station)
    project.get('workcell_coordination',{}).pop(station,None)
    if not project.get('workcell_coordination'):project.pop('workcell_coordination',None)
