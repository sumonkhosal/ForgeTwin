"""Deterministic XYZ gantry demonstrator, separate from robot joint planning.
Axis-limited, sampled AABB screening, no real machine safety validation.
"""
from __future__ import annotations
import math

CONFIG={'name':'ForgeTwin Generic XYZ Overhead Gantry', 'travel_m':[8.,4.5,2.8], 'velocity_mps':[0.9,0.65,0.42], 'acceleration_mps2':[0.7,0.6,0.4], 'tool_clearance_m':0.12, 'model_accuracy':'Generic original parametric CAD, not OEM'}
SAMPLE={'start_m':[0.8,0.8,0.6],'target_m':[6.5,3.2,0.6], 'obstacles':[{'name':'CNC cabinet','min_m':[2.3,1.3,0.],'max_m':[3.8,2.9,1.55]}], 'clearance_m':0.15}

def _vec(vals, name, ranges):
    if not isinstance(vals,(list,tuple)) or len(vals)!=3:raise ValueError(name+' requires 3 coordinates')
    out=[]
    for v,limit in zip(vals,ranges):
        if type(v) not in (int,float) or not math.isfinite(v) or v<0 or v>limit:raise ValueError(name+' outside gantry travel')
        out.append(float(v))
    return out

def _time(dist,speed,acc):
    dist=abs(dist)
    if dist==0:return 0.
    dcrit=speed**2/acc
    return 2*math.sqrt(dist/acc) if dist<=dcrit else (dist-dcrit)/speed+2*speed/acc

def _collisions(points,boxes,radius):
    for p,q in zip(points,points[1:]):
        length=math.dist(p,q)
        for i in range(max(2,math.ceil(length/0.025))+1):
            frac=i/max(2,math.ceil(length/0.025))
            v=[a+(b-a)*frac for a,b in zip(p,q)]
            for b in boxes:
                if all(lo-radius<=axis<=hi+radius for axis,lo,hi in zip(v,b['min_m'],b['max_m'])):
                    return b['name']
    return None

def calculate_gantry(data):
    if not isinstance(data,dict):raise ValueError('Expected gantry request object')
    start=_vec(data.get('start_m',SAMPLE['start_m']),'start',CONFIG['travel_m'])
    target=_vec(data.get('target_m',SAMPLE['target_m']),'target',CONFIG['travel_m'])
    clearance=data.get('clearance_m',.15)
    if type(clearance) not in (int,float) or not math.isfinite(clearance) or not 0.02<=clearance<=.5:raise ValueError('clearance_m outside 0.02..0.5')
    obstacles=data.get('obstacles',SAMPLE['obstacles'])
    if not isinstance(obstacles,list) or len(obstacles)>16:raise ValueError('Maximum 16 obstacles')
    boxes=[]
    for i,o in enumerate(obstacles):
        if not isinstance(o,dict):raise ValueError('Invalid box')
        low=_vec(o.get('min_m'),'obstacle min',CONFIG['travel_m']); high=_vec(o.get('max_m'),'obstacle max',CONFIG['travel_m'])
        if any(l>=h for l,h in zip(low,high)):raise ValueError('Invalid obstacle extents')
        name=o.get('name',f'obstacle {i+1}')
        if not isinstance(name,str) or len(name)>90:raise ValueError('Invalid obstacle name')
        boxes.append({'name':name,'min_m':low,'max_m':high})
    maxh=max((b['max_m'][2] for b in boxes),default=0)
    lift=max(start[2],target[2],maxh+float(clearance)+CONFIG['tool_clearance_m'])
    safe_z=min(lift,CONFIG['travel_m'][2])
    routes={'direct':[start,target],
     'x_then_y':[start,[target[0],start[1],start[2]],[target[0],target[1],start[2]],target],
     'y_then_x':[start,[start[0],target[1],start[2]],[target[0],target[1],start[2]],target],
     'overhead':[start,[start[0],start[1],safe_z],[target[0],target[1],safe_z],target],
     'overhead_x_y':[start,[start[0],start[1],safe_z],[target[0],start[1],safe_z],[target[0],target[1],safe_z],target]}
    candidates=[]
    for name,waypoints in routes.items():
        # dedup identical points
        waypoints=[v for j,v in enumerate(waypoints) if j==0 or math.dist(v,waypoints[j-1])>1e-8]
        collision=_collisions(waypoints,boxes,float(clearance)+CONFIG['tool_clearance_m'])
        length=sum(math.dist(a,b) for a,b in zip(waypoints,waypoints[1:]))
        seconds=sum(max(_time(b[i]-a[i],CONFIG['velocity_mps'][i],CONFIG['acceleration_mps2'][i]) for i in range(3)) for a,b in zip(waypoints,waypoints[1:]))
        candidates.append({'strategy':name,'feasible':collision is None,'blocked_by':collision,'waypoints_m':waypoints,'distance_m':round(length,3),'estimated_time_s':round(seconds,3)})
    candidates.sort(key=lambda p:(not p['feasible'], p['estimated_time_s']))
    best=next((c for c in candidates if c['feasible']),None)
    return {'schema_version':'forgetwin-gantry-1','origin':'SYNTHETIC','config':CONFIG,'start_m':start,'target_m':target,'obstacles':boxes,'candidates':candidates,'best_strategy':best['strategy'] if best else None,'validated_for_real_machine':False,'warnings':['Proxy AABB point/tool-clearance checks, no full swept-geometry collision, load, deflection, cable or safety validation.', 'Timing assumes independent trapezoidal axis profiles; actual PLC / motor coordination not modeled.']}
