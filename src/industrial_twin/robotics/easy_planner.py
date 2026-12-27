"""Base-first factory robot geometry workbench (simulation only).

The UR-family path is delegated to the inherited DH / sampled-proxy planner.
The two heavy-load robot examples use a GENERIC three-DOF arm-envelope model,
not the named vendors' real kinematics, joint limits, or motion controllers.
Never use any path in this file to drive real equipment or certify guarding.
"""
from __future__ import annotations
import math
from .cobot_paths import plan as ur_plan, frames as ur_frames, ROBOT_MODELS
from .heavy_catalog import catalog as heavy_catalog

CATALOG = {
  'ur5e': {'name':'UR5e-class collaborative arm', 'payload_kg': 5., 'reach_m': .85, 'kinematics':'UR DH position-only'},
  'ur10e': {'name':'UR10e-class collaborative arm', 'payload_kg': 12.5, 'reach_m': 1.30, 'kinematics':'UR DH position-only'},
  'ur16e': {'name':'UR16e-class collaborative arm', 'payload_kg': 16., 'reach_m': .90, 'kinematics':'UR DH position-only'},
  'kr120_ref': {'name':'120 kg heavy robot reference cell', 'payload_kg':120., 'reach_m': 2.701, 'kinematics':'GENERIC illustrative arm, NOT KUKA DH'},
  'm900_ref': {'name':'280 kg heavy robot reference cell', 'payload_kg':280., 'reach_m': 2.655, 'kinematics':'GENERIC illustrative arm, NOT FANUC DH'},
}
for _m in heavy_catalog()['models']:
    CATALOG[_m['id']]={'name':_m['name'],'payload_kg':float(_m['payload_kg']),
                      'reach_m':float(_m['reach_m']),
                      'kinematics':'GENERIC heavy reference proxy, no official joint model'}

REFERENCE_URLS = {'kr120_ref':'https://www.kuka.com/en-de/products/robotics-systems/industrial-robots/kr-quantec',
                  'm900_ref':'https://www.fanucamerica.com/products/robot/m-900ib-280'}

def _vec(x, label, limit=100):
    if not isinstance(x, list) or len(x)!=3 or any(type(v) not in (float,int) or not math.isfinite(v) or abs(v)>limit for v in x):
        raise ValueError(label+' must be three finite coordinates in metres')
    return list(map(float,x))

def _number(v,label,minimum=0,maximum=1000):
    if type(v) not in (int,float) or not math.isfinite(v) or not minimum<=v<=maximum:
        raise ValueError(label+' out of range')
    return float(v)

def _boxes(raw):
    if not isinstance(raw,list) or len(raw)>16:raise ValueError('Maximum 16 virtual obstacle boxes')
    obs=[]
    for i,b in enumerate(raw):
        if not isinstance(b,dict):raise ValueError('Obstacle must be a box')
        lo=_vec(b.get('min_m'),f'obstacle {i} minimum');hi=_vec(b.get('max_m'),f'obstacle {i} maximum')
        if any(hi[k]<=lo[k] or hi[k]-lo[k]>15 for k in range(3)):raise ValueError('Invalid obstacle dimensions')
        obs.append({'min_m':lo,'max_m':hi,'name':str(b.get('name',f'Obstacle {i+1}'))[:50]})
    return obs

def _local(p,base,yaw):
    dx,dy,dz=(p[i]-base[i] for i in range(3))
    return [math.cos(yaw)*dx+math.sin(yaw)*dy, -math.sin(yaw)*dx+math.cos(yaw)*dy,dz]

def _global(p,base,yaw):
    return [base[0]+math.cos(yaw)*p[0]-math.sin(yaw)*p[1],
            base[1]+math.sin(yaw)*p[0]+math.cos(yaw)*p[1], base[2]+p[2]]

def _local_box(box,base,yaw):
    lo,hi=box['min_m'],box['max_m']
    corners=[_local([x,y,z],base,yaw) for x in [lo[0],hi[0]] for y in [lo[1],hi[1]] for z in [lo[2],hi[2]]]
    return {'min_m':[min(x[i] for x in corners) for i in range(3)],'max_m':[max(x[i] for x in corners) for i in range(3)]}

def _clear_point(p,b,margin):
    return math.sqrt(sum(max(b['min_m'][i]-p[i], 0, p[i]-b['max_m'][i])**2 for i in range(3)))>=margin

def _heavy_pose(p,base,reach):
    shoulder=[base[0],base[1],base[2]+.75]
    dx=p[0]-shoulder[0];dy=p[1]-shoulder[1];dz=p[2]-shoulder[2]
    horizontal=math.hypot(dx,dy); radius=math.hypot(horizontal,dz)
    upper,fore=.48*reach,.54*reach
    if radius<.15 or radius>upper+fore-.03 or radius<abs(upper-fore)+.03: return None
    a=math.atan2(dz,horizontal)
    c=max(-1.,min(1.,(upper*upper+radius*radius-fore*fore)/(2*upper*radius)))
    shoulder_q=a+math.acos(c)
    elbow=[shoulder[0]+upper*math.cos(shoulder_q)*dx/max(horizontal,1e-9),
           shoulder[1]+upper*math.cos(shoulder_q)*dy/max(horizontal,1e-9),
           shoulder[2]+upper*math.sin(shoulder_q)]
    return {'base':base, 'shoulder':shoulder,'elbow':elbow,'wrist':p,'tcp':p,
            'joints_rad':[math.atan2(dy,dx),shoulder_q,math.acos(max(-1,min(1,(upper*upper+fore*fore-radius*radius)/(2*upper*fore))))-math.pi,0,0,0]}

def _clear_segment(a,b,obs,margin):
    steps=max(6,int(math.dist(a,b)/.04)+1)
    return all(_clear_point([a[k]+(b[k]-a[k])*j/steps for k in range(3)],o,margin)
               for o in obs for j in range(steps+1))

def _safe_heavy_path(points,base,reach,obstacles,margin=.12):
    results=[]
    for a,b in zip(points,points[1:]):
        steps=max(2,int(math.ceil(math.dist(a,b)/.06)))
        for j in range(steps+1):
            p=[a[i]+(b[i]-a[i])*j/steps for i in range(3)]
            pose=_heavy_pose(p,base,reach)
            if pose is None: return None,'Position outside illustrative reach envelope'
            if any(not _clear_segment(pose[k],pose[v],obstacles,margin)
                   for k,v in [('shoulder','elbow'),('elbow','wrist')]):return None,'Robot arm clearance proxy intersects obstacle'
            if any(not _clear_point(p,o,margin) for o in obstacles):return None,'TCP clearance proxy intersects obstacle'
            results.append(pose)
    return results,None

def plan_easy(data):
    if not isinstance(data,dict):raise ValueError('Expected robot setup object')
    model=data.get('model','ur10e')
    if model not in CATALOG:raise ValueError('Unknown robot model')
    info=CATALOG[model]
    base=_vec(data.get('base_m',[0,0,0]),'Robot base (world coordinates)')
    yaw=math.radians(_number(data.get('base_yaw_deg',0),'base angle',-360,360))
    target=_vec(data.get('target_m',[.65,-.3,.95]),'Target TCP (world coordinates)')
    load=_number(data.get('load_kg',2),'Carried mass',0,1000)
    margin=_number(data.get('clearance_m',.09),'Clearance',.01,.4)
    obstacles=_boxes(data.get('obstacles',[]))
    gate_closed=data.get('gate_closed',True)
    if type(gate_closed) is not bool: raise ValueError('gate_closed must be a boolean')
    cage=data.get('cage_enabled',model not in ROBOT_MODELS)
    if type(cage) is not bool:raise ValueError('cage_enabled must be a boolean')
    cage_size=_number(data.get('cage_size_m',6.5),'Cell size',3,12)
    world_origin={'name':'WORLD ORIGIN','xyz_m':[0.,0.,0.]}
    markers=[world_origin,{'name':'ROBOT BASE (B)','xyz_m':base},
             {'name':'TARGET TCP (T)','xyz_m':target}]
    response={'schema_version':'forgetwin-easy-robot-1','robot_model':model,'robot':info,
              'base_world_m':base,'base_yaw_deg':round(math.degrees(yaw),3),
              'target_world_m':target,'markers':markers,'obstacles':obstacles,
              'gate_closed':gate_closed,'cage_enabled':cage,'cage_size_m':cage_size,
              'load_kg':load,'clearance_m':margin,'candidates':[],
              'validated_for_hardware':False,'control_output_enabled':False,
              'warning':'SIMULATION ONLY. Collision tests use simplified proxies, not actual robot links, joint limits or protective functions.'}
    if load>info['payload_kg']:
        return {**response,'status':'REJECTED','reason':'Carried mass exceeds published model payload (tool/gripper mass not accounted for)'}
    if cage and not gate_closed:
        return {**response,'status':'INTERLOCKED','reason':'Virtual cage access gate open — motion disabled (not a certified safety interlock)'}
    if cage and (abs(target[0]-base[0])>cage_size/2-margin or abs(target[1]-base[1])>cage_size/2-margin):
        return {**response,'status':'REJECTED','reason':'TCP target lies outside illustrative fenced cell'}
    if model in ROBOT_MODELS:
        local_target=_local(target,base,yaw)
        local_obs=[_local_box(o,base,yaw) for o in obstacles]
        # Existing UR position-IK planner uses its own conservative proxy clearance.
        result=ur_plan({'model':model, 'waypoints_m':[local_target], 'obstacles':local_obs,
                        'max_velocity_rad_s':data.get('max_velocity_rad_s',.9)})
        candidates=[]
        for v in result.get('candidates',[]):
            c=dict(v)
            if v.get('feasible'):
                c['positions_world_m']=[_global(p['tcp_m'],base,yaw) for p in v['trajectory']]
                c['link_frames_world']=[{'tcp':_global(p['tcp_m'],base,yaw), 'points':[_global(q,base,yaw) for q in p['link_points_m']], 'joints_rad':p['joints_rad']} for p in v['trajectory']]
                c['start_base_world_m']=base
            candidates.append(c)
        feasible=[c for c in candidates if c.get('feasible')]
        response.update({'status':'READY' if feasible else 'NO_PATH','reason':result.get('reason'),
                         'candidates':candidates, 'selected_strategy':min(feasible,key=lambda c:c['duration_s'])['strategy'] if feasible else None,
                         'kinematics':'UR DH position-only; sampled link-capsule / AABB screening'})
        return response
    # Heavy-load reference uses illustrative three-axis arm geometry, not OEM 6-axis kinematics.
    start=[base[0]+.65*info['reach_m'],base[1],base[2]+.85]
    goal=target
    h=max(start[2],goal[2])+.32
    variants={'direct':[start,goal], 'lift_over':[start,[start[0],start[1],h],[goal[0],goal[1],h],goal],
              'detour_left':[start,[start[0],start[1]+.4,start[2]],[goal[0],goal[1]+.4,goal[2]],goal],
              'detour_right':[start,[start[0],start[1]-.4,start[2]],[goal[0],goal[1]-.4,goal[2]],goal]}
    candidates=[]
    for name,points in variants.items():
        samples,reason=_safe_heavy_path(points,base,info['reach_m'],obstacles,margin)
        if samples:
            path_distance=sum(math.dist(a,b) for a,b in zip(points,points[1:]))
            # Illustrative 0.6 m/s TCP velocity, not vendor cycle-time prediction.
            candidates.append({'strategy':name,'feasible':True,'duration_s':round(path_distance/.6+len(points)*.15,2),
                               'tcp_path_length_m':round(path_distance,3),'positions_world_m':[p['tcp'] for p in samples],
                               'link_frames_world':samples[::max(1,len(samples)//60)],
                               'safety_grade':'UNVALIDATED_HEAVY_ROBOT_PROXY'})
        else:candidates.append({'strategy':name,'feasible':False,'reason':reason})
    feasible=[c for c in candidates if c['feasible']]
    response.update({'status':'READY' if feasible else 'NO_PATH','candidates':candidates,
                     'selected_strategy':min(feasible,key=lambda x:x['duration_s'])['strategy'] if feasible else None,
                     'kinematics':'GENERIC 3-DOF elbow visualization ONLY; no OEM six-axis IK, torque, dynamics or self-collision'})
    return response
