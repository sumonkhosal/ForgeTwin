"""v0.46 conservative *sampled* multi-track / factory-envelope screening.

No controller synchronization, OEM geometry, continuous collision guarantee or
safety approval is implied. Source station coordinates are X/Y floor and Z up.
The browser factory world is X/Z floor and Y up.
"""
from __future__ import annotations
import bisect
import hashlib
import json
import math
from .factory_motion import SCHEMA as MOTION_SCHEMA
from industrial_twin.robotics.safety import segment_segment_distance, segment_aabb_distance
from .world import validate_asset, FOOTPRINT

SCHEMA = 'forgetwin-factory-interference-v046-1'
MAX_CHECK_TIMES = 1600
MAX_TRACKS = 6
MAX_ASSETS = 24


def _finite(v, name, low=None, high=None):
    if isinstance(v, bool): raise ValueError(f'{name} must be finite')
    try: number = float(v)
    except (TypeError, ValueError): raise ValueError(f'{name} must be finite') from None
    if not math.isfinite(number) or (low is not None and number < low) or (high is not None and number > high):
        raise ValueError(f'{name} outside allowed limits')
    return number


def _point(raw, label):
    if not isinstance(raw, list) or len(raw) != 3: raise ValueError(f'Invalid {label}')
    return [_finite(x, label, -100, 100) for x in raw]


def _bounds(asset, origin):
    a = validate_asset(asset)
    typ = a['type']; par = a['params']
    if typ in ('cnc', 'rack', 'packager', 'press_brake'):
        w = par.get('width', FOOTPRINT[typ][0]); d = par.get('depth', FOOTPRINT[typ][1]); h = par.get('height',2.2)
    elif typ == 'gantry':
        w,d = FOOTPRINT[typ];h=par.get('travel_z_m',2.8)
    elif typ == 'conveyor':
        w,d = par['length'],par['width'];h=1.1
    elif typ == 'robot_heavy':
        w=d=par['cage_size_m'];h=3.8
    elif typ in ('cobot','cobot_oem'):
        w=d=FOOTPRINT[typ][0];h=1.1
    else:
        w,d=FOOTPRINT[typ];h=1.6
    ang=math.radians(a['yaw']); ax=abs(math.cos(ang))*w/2+abs(math.sin(ang))*d/2
    ay=abs(math.sin(ang))*w/2+abs(math.cos(ang))*d/2
    # Return AABB in station world: factory X=x, Y_up=Z_station, Z=-Y_station
    center=[a['x']-origin[0],origin[2]-a['z'],0]
    return {'id':a['id'],'name':a['name'],'type':typ,
        'min_m':[center[0]-ax,center[1]-ay,0.0],
        'max_m':[center[0]+ax,center[1]+ay,h],
        'geometry':'CONSERVATIVE_ROTATED_FOOTPRINT_AABB'}


def _read_motion(motion):
    if not isinstance(motion,dict) or motion.get('schema_version') != MOTION_SCHEMA:
        raise ValueError('Expected a compiled v0.45 motion evidence document')
    tracks=motion.get('tracks')
    if not isinstance(tracks,list) or len(tracks)>MAX_TRACKS:raise ValueError('At most six motion tracks supported')
    duration=_finite(motion.get('duration_s'), 'duration_s',0,36000)
    origin=_point(motion.get('factory_origin_m'), 'factory origin')
    known=set();clean=[]
    for tr in tracks:
        if not isinstance(tr,dict) or not isinstance(tr.get('id'),str) or tr['id'] in known:
            raise ValueError('Duplicate/invalid motion track')
        known.add(tr['id'])
        if not isinstance(tr.get('robot_id'),str):raise ValueError('Missing robot identifier')
        samples=tr.get('samples')
        if not isinstance(samples,list) or not 1 <= len(samples)<=12000:
            raise ValueError('Motion track has invalid samples')
        previous=-1.;clean_samples=[]
        for sm in samples:
            t=_finite(sm.get('t_s'),'sample time',0,duration+1e-4)
            if t < previous:raise ValueError('Non-monotonic sample time')
            previous=t
            p=sm.get('link_points_m')
            if not isinstance(p,list) or len(p)!=7:raise ValueError('Expected seven robot chain points')
            clean_samples.append((t,[_point(x,'link position') for x in p]))
        clean.append({'id':tr['id'],'robot_id':tr['robot_id'],'start_s':clean_samples[0][0],
                      'end_s':clean_samples[-1][0],'samples':clean_samples,'times':[s[0] for s in clean_samples]})
    return duration,origin,clean


def _pose(tr,t):
    ss=tr['samples'];ts=tr['times']
    i=max(0,min(len(ss)-2,bisect.bisect_right(ts,t)-1))
    if len(ss)==1:return ss[0][1]
    a,pa=ss[i];b,pb=ss[i+1]
    f=max(0,min(1,(t-a)/(b-a))) if b>a else 0
    return [[(1-f)*x+f*y for x,y in zip(p,q)] for p,q in zip(pa,pb)]


def verify_factory_motion(raw):
    if not isinstance(raw,dict):raise ValueError('Expected factory interference request')
    motion=raw.get('motion')
    duration,origin,tracks=_read_motion(motion)
    interval=_finite(raw.get('sample_interval_s',0.35),'sample interval',0.04,10)
    radius=_finite(raw.get('link_radius_m',0.085),'link radius',0.005,0.4)
    margin=_finite(raw.get('margin_m',0.05),'safety margin',0,0.5)
    assets=raw.get('assets',[])
    if not isinstance(assets,list) or len(assets)>MAX_ASSETS:raise ValueError('Invalid factory asset list')
    excluded=raw.get('exclude_asset_ids',[])
    if not isinstance(excluded,list) or len(excluded)>MAX_ASSETS or any(not isinstance(x,str) for x in excluded):
        raise ValueError('Invalid equipment exclusion list')
    asset_ids=[a['id'] for a in assets if isinstance(a,dict) and 'id' in a]
    if len(set(asset_ids))!=len(assets):raise ValueError('Duplicate/invalid equipment identifiers')
    if any(x not in asset_ids for x in excluded):raise ValueError('Excluded equipment must be declared')
    boxes=[_bounds(a,origin) for a in assets if a['id'] not in excluded]
    # Source station fixtures, all treated as approximate axis-aligned boxes.
    proxies=motion.get('scene_proxies',[])
    if not isinstance(proxies,list) or len(proxies)>64:raise ValueError('Invalid fixture proxies')
    for i,p in enumerate(proxies):
        if not isinstance(p,dict):raise ValueError('Invalid fixture')
        low=_point(p.get('min_m'),'fixture min');high=_point(p.get('max_m'),'fixture max')
        if any(x>=y for x,y in zip(low,high)):raise ValueError('Degenerate fixture')
        boxes.append({'id':str(p.get('id',f'fixture_{i}')),'name':str(p.get('name',f'Fixture {i}'))[:80],
                      'type':'station_fixture','min_m':low,'max_m':high,'geometry':'STATION_AABB'})
    # Track sampling is bounded. Captures keyframes and regular checkpoints;
    # NOT continuous swept geometry nor a controller-accurate trajectory.
    ticks={0.,duration}
    for tr in tracks:
        ticks.update(tr['times'])
    n=int(math.ceil(duration/interval)) if duration else 0
    if n>MAX_CHECK_TIMES:raise ValueError('Timeline exceeds sample budget; increase sample_interval_s')
    ticks.update(round(i*duration/n,7) for i in range(n+1)) if n else None
    if len(ticks)>MAX_CHECK_TIMES:raise ValueError('Motion keyframes exceed interference sample budget')
    times=sorted(ticks)
    checks=0;near=0;contacts=0;worst=math.inf;min_pair=None;events=[];counts={}
    last_event={}
    def check(gap,t,source,target,kind):
        nonlocal checks,near,contacts,worst,min_pair
        checks+=1
        if gap<worst:
            worst=gap;min_pair={'source':source,'target':target,'time_s':round(t,4)}
        if gap>margin: return
        if gap<=0:contacts+=1;state='CONTACT'
        else:near+=1;state='MARGIN'
        key=(source,target,kind,state)
        counts[key]=counts.get(key,0)+1
        # Interval coalescing, not individual noisy sample events
        if key in last_event and t-last_event[key]['end_s']<=max(interval*1.6,0.15):
            ev=last_event[key];ev['end_s']=round(t,4);ev['min_clearance_mm']=min(ev['min_clearance_mm'],round(gap*1000,3));ev['samples']+=1
        elif len(events)<100:
            ev={'start_s':round(t,4),'end_s':round(t,4),'source':source,'target':target,
                'kind':kind,'severity':state,'min_clearance_mm':round(gap*1000,3),'samples':1}
            events.append(ev);last_event[key]=ev
    # Check pairwise points (same robot linked across studies is rejected by v045).
    for t in times:
        poses=[_pose(tr,t) for tr in tracks]
        for i,(tr,pts) in enumerate(zip(tracks,poses)):
            for box in boxes:
                for j in range(6):
                    gap=segment_aabb_distance(pts[j],pts[j+1],box['min_m'],box['max_m'])-radius
                    check(gap,t,tr['id']+f'/L{j+1}',box['id'],'ROBOT_VS_EQUIPMENT')
            for k in range(i+1,len(tracks)):
                other=poses[k]
                for j in range(6):
                    for l in range(6):
                        gap=segment_segment_distance(pts[j],pts[j+1],other[l],other[l+1])-2*radius
                        check(gap,t,tr['id']+f'/L{j+1}',tracks[k]['id']+f'/L{l+1}','ROBOT_VS_ROBOT')
    severity='CONTACT' if contacts else 'MARGIN' if near else 'NO_CONTACT_IN_SAMPLES'
    if not boxes and len(tracks)<2:severity='INSUFFICIENT_SCENE'
    digest=hashlib.sha256(json.dumps({'source':motion.get('source_sha256'),'settings':{'assets':assets,
             'excluded':excluded,'interval':interval,'radius':radius,'margin':margin}},sort_keys=True,default=str).encode()).hexdigest()
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,'machine_approved':False,
        'source_sha256':motion.get('source_sha256'),'study_sha256':digest,
        'status':severity,'checks':checks,'sampled_times':len(times),'sampled_contacts':contacts,
        'sampled_margin_violations':near,'minimum_clearance_mm':None if not math.isfinite(worst) else round(worst*1000,3),
        'closest_pair':min_pair,'events':events,'events_truncated':len(events)>=100,
        'interactions':[{'source':a,'target':b,'kind':kind,'severity':s,'samples':count} for (a,b,kind,s),count in sorted(counts.items(),key=lambda x:-x[1])[:32]],
        'coverage':{'robot_tracks':len(tracks),'factory_assets_declared':len(assets),
          'factory_assets_checked':len(assets)-len(excluded),'excluded_asset_ids':excluded,'station_boxes':len(proxies),
          'robot_envelope':'uniform capsule radius (user-adjustable)',
          'poses_held_before_and_after_own_track':True,'timeline_sample_interval_s':interval,
          'cad_mesh_narrow_phase':False,'continuous_swept_check':False},
        'warnings':['Only a time-sampled geometric proxy. Interpolation can miss collisions between samples.',
          'All tracks hold their first/last joint pose outside active motion, including parked robots.',
          'Machine envelopes are conservative rotated-footprint AABBs, not OEM collision geometry.',
          'Exclusion of mounted/known equipment is explicit and removes that equipment from checking.',
          'Results are NOT a safety validation, collision-free guarantee, or permission to operate.']}
