"""v0.29 Robot Studio: *proxy-only* collision screening and joint-sampled workspace.

No OEM meshes, continuous collision guarantees, certified envelopes, or robot control.
Pure Python/stdlib. Geometry: spherical-capped link segments and axis-aligned boxes.
"""
from __future__ import annotations
import math
from .cobot_paths import ROBOT_MODELS, LIMITS
from .studio import (_fk_world, pose_matrix, validate_station, preview,
                                 _number, _checkvec, solve_target)

SCHEMA = 'forgetwin-robot-safety-v029-1'
DEFAULT = {'obstacles': [], 'link_radius_m': .035, 'tool_radius_m': .020,
           'safety_margin_m': .010, 'floor_z_m': None, 'self_collision': True,
           'max_step_rad': .05}


def _link_radii(raw):
    values=raw.get('link_radii_m')
    if values is None:return None
    if not isinstance(values,list) or len(values)!=6:raise ValueError('link_radii_m requires exactly six link radii')
    return [_number(v,f'link_radii_m[{i}]',.003,.20) for i,v in enumerate(values)]


def _validate_geometry(raw):
    from .link_geometry import validate_envelopes
    return validate_envelopes(raw.get('link_geometry'))


def validate_scene(raw):
    """Reject invalid/corrupt scene metadata before attempting distance calculations."""
    if raw is None: raw = {}
    if not isinstance(raw, dict): raise ValueError('collision_scene must be an object')
    obstacles = raw.get('obstacles', [])
    if not isinstance(obstacles, list) or len(obstacles) > 16:
        raise ValueError('Expected at most 16 collision obstacle boxes')
    boxes = []
    for i, item in enumerate(obstacles):
        if not isinstance(item, dict): raise ValueError(f'Obstacle {i}: expected box')
        name = item.get('name', f'Fixture {i+1}')
        if not isinstance(name, str) or not 1 <= len(name) <= 60 or any(ord(c)<32 for c in name):
            raise ValueError(f'Obstacle {i}: invalid name')
        lo = _checkvec(item.get('min_m'), 3, f'Obstacle {i}.min_m', 5.)
        hi = _checkvec(item.get('max_m'), 3, f'Obstacle {i}.max_m', 5.)
        if any(hi[k] <= lo[k] or hi[k]-lo[k] > 3. for k in range(3)):
            raise ValueError(f'Obstacle {i}: min must precede max; size at most 3m')
        boxes.append({'name': name, 'min_m': lo, 'max_m': hi})
    floor = raw.get('floor_z_m')
    if floor is not None: floor = _number(floor, 'floor_z_m', -2., 2.)
    self_collision = raw.get('self_collision', True)
    if not isinstance(self_collision, bool):raise ValueError('self_collision must be boolean')
    return {'obstacles':boxes,
            'link_radius_m':_number(raw.get('link_radius_m', .035),'link_radius_m',.003,.15),
            'tool_radius_m':_number(raw.get('tool_radius_m', .020),'tool_radius_m',.003,.12),
            'safety_margin_m':_number(raw.get('safety_margin_m', .010),'safety_margin_m',0.,.15),
            'floor_z_m':floor,'self_collision':self_collision,
            'max_step_rad':_number(raw.get('max_step_rad', .05),'max_step_rad',.01,.15),
            'link_radii_m':_link_radii(raw),
            'link_geometry':_validate_geometry(raw)}


def _dist2(a,b):return sum((x-y)**2 for x,y in zip(a,b))


def segment_aabb_distance(a,b,lo,hi):
    """Exact minimum Euclidean distance from 3D line segment to closed AABB.

    The squared distance to a box is piecewise quadratic along a line. Split the
    parameter at box-plane crossings and find each piece's quadratic minimum.
    No coarse point sampling that can miss thin obstacles.
    """
    d=[b[i]-a[i] for i in range(3)]
    knots=[0.,1.]
    for i in range(3):
        if abs(d[i]) > 1e-15:
            for face in (lo[i],hi[i]):
                t=(face-a[i])/d[i]
                if 0. < t < 1.:knots.append(t)
    knots=sorted(set(knots))
    best=math.inf
    def squared(t):
        return sum((max(lo[i]-a[i]-t*d[i],0.,a[i]+t*d[i]-hi[i]))**2 for i in range(3))
    for left,right in zip(knots,knots[1:]):
        middle=(left+right)*.5;den=0.;num=0.
        for i in range(3):
            p=a[i]+middle*d[i]
            face=lo[i] if p<lo[i] else hi[i] if p>hi[i] else None
            if face is not None:
                den+=d[i]*d[i]; num+=d[i]*(a[i]-face)
        ts=[left,right]
        if den>1e-20:ts.append(max(left,min(right,-num/den)))
        best=min(best,*(squared(t) for t in ts))
    return math.sqrt(best)


def segment_segment_distance(p1,q1,p2,q2):
    """Shortest distance between two finite segments, including zero-length ones."""
    u=[q1[i]-p1[i] for i in range(3)]
    v=[q2[i]-p2[i] for i in range(3)]
    w=[p1[i]-p2[i] for i in range(3)]
    a=sum(x*x for x in u); b=sum(x*y for x,y in zip(u,v))
    c=sum(x*x for x in v); d=sum(x*y for x,y in zip(u,w))
    e=sum(x*y for x,y in zip(v,w))
    eps=1e-14
    if a<eps and c<eps:return math.sqrt(_dist2(p1,p2))
    if a<eps:
        s=0.;t=min(1.,max(0.,e/c))
    elif c<eps:
        t=0.;s=min(1.,max(0.,-d/a))
    else:
        den=a*c-b*b
        s=min(1.,max(0.,(b*e-c*d)/den)) if den>eps else 0.
        t=(b*s+e)/c
        if t<0.:t=0.;s=min(1.,max(0.,-d/a))
        elif t>1.:t=1.;s=min(1.,max(0.,(b-d)/a))
    return math.sqrt(sum((w[i]+s*u[i]-t*v[i])**2 for i in range(3)))


def check_configuration(joints, model, base_frame, tool_frame, scene):
    """Clearances in mm relative to *proxy surfaces*, NOT actual robot CAD."""
    scene=validate_scene(scene)
    if model not in ROBOT_MODELS:raise ValueError('Unknown robot model')
    base=pose_matrix(base_frame);tool=pose_matrix(tool_frame)
    tcp,points=_fk_world(joints,model,base,tool)
    tcp_pos=[tcp[i][3] for i in range(3)]
    # Link envelopes are mutually exclusive: individually sized capsules OR
    # author-supplied enclosing spheres in explicitly reviewed DH-local frames.
    # No shape set may be assumed manufacturer-calibrated or safety-certified.
    profile=scene.get('link_geometry')
    if profile is not None and profile['model']!=model:
        raise ValueError('Collision link geometry belongs to a different robot model')
    radii=scene.get('link_radii_m') or [scene['link_radius_m']]*6
    segments=[(points[i],points[i+1],radii[i],f'Link {i+1}') for i in range(6)]
    tool_segment = None
    if math.dist(points[-1],tcp_pos)>1e-6:
        tool_segment=(points[-1],tcp_pos,scene['tool_radius_m'],'Tool/TCP')
    minimum=math.inf;closest=None;contacts=[];margin=scene['safety_margin_m']
    def record(gap,source,target):
        nonlocal minimum,closest
        gap_mm=round(gap*1000,3)
        if gap<minimum:minimum=gap;closest={'source':source,'target':target,'clearance_mm':gap_mm}
        if gap <= margin+1e-10:
            contacts.append({'source':source,'target':target,'clearance_mm':gap_mm,
                             'category':'CONTACT' if gap <= 0 else 'MARGIN'})
    world_spheres=[]
    if profile is not None:
        from .link_geometry import articulation
        world_spheres=articulation(joints,model,base_frame,tool_frame,profile)['spheres_world']
        for item in world_spheres:
            center=item['center_m'];r=item['radius_m'];label=f"Link {item['link']}"
            for box in scene['obstacles']:
                d=math.sqrt(sum(max(box['min_m'][i]-center[i],0.,center[i]-box['max_m'][i])**2 for i in range(3)))
                record(d-r,label,box['name'])
            if scene['floor_z_m'] is not None:
                record(center[2]-r-scene['floor_z_m'],label,'Floor')
        if scene['self_collision']:
            for i,first in enumerate(world_spheres):
                for other in world_spheres[i+1:]:
                    if other['link']-first['link']<3:continue
                    record(math.dist(first['center_m'],other['center_m'])-first['radius_m']-other['radius_m'],
                           f"Link {first['link']}",f"Link {other['link']}")
    else:
        for p,q,r,label in segments:
            for box in scene['obstacles']:
                record(segment_aabb_distance(p,q,box['min_m'],box['max_m'])-r,label,box['name'])
            if scene['floor_z_m'] is not None:
                record(min(p[2],q[2])-r-scene['floor_z_m'],label,'Floor')
        if scene['self_collision']:
            for i,(p,q,r,label) in enumerate(segments):
                for p2,q2,r2,label2 in segments[i+3:]:
                    record(segment_segment_distance(p,q,p2,q2)-r-r2,label,label2)
    if tool_segment:
        p,q,r,label=tool_segment
        for box in scene['obstacles']:
            record(segment_aabb_distance(p,q,box['min_m'],box['max_m'])-r,label,box['name'])
        if scene['floor_z_m'] is not None:record(min(p[2],q[2])-r-scene['floor_z_m'],label,'Floor')
        if scene['self_collision']:
            if profile:
                for s in world_spheres:
                    if s['link']<=3: # exclude local wrist neighbors (4,5,6)
                        record(segment_segment_distance(p,q,s['center_m'],s['center_m'])-r-s['radius_m'],label,f"Link {s['link']}")
            else:
                for p2,q2,r2,label2 in segments[:-2]:
                    record(segment_segment_distance(p,q,p2,q2)-r-r2,label,label2)
    return {'state':'CONTACT' if any(x['category']=='CONTACT' for x in contacts) else
                    'MARGIN' if contacts else 'CLEAR_PROXY',
            'geometry_mode':'MESH_BOUNDED_SPHERES' if profile else 'PER_LINK_CAPSULES' if scene.get('link_radii_m') else 'UNIFORM_CAPSULES',
            'minimum_clearance_mm':None if math.isinf(minimum) else round(minimum*1000,3),
            'closest_pair':closest,'contacts':contacts[:24],
            'contact_count':len(contacts),'tcp_world_m':[round(x,5) for x in tcp_pos]}


def analyse_program(request):
    """Joint-interpolate v0.28 preview and check every generated intermediate pose.

    This is DISCRETE screening. Never report continuous swept-collision guarantees.
    """
    if not isinstance(request,dict) or not isinstance(request.get('station'),dict):
        raise ValueError('Expected station object')
    st=validate_station(request['station'])
    scene=validate_scene(st.get('collision_scene'))
    simulation=preview(st)
    traj=simulation['trajectory'];substeps=[];total_samples=1
    for a,b in zip(traj,traj[1:]):
        steps=max(1,int(math.ceil(max(abs(x-y) for x,y in zip(a['joints_rad'],b['joints_rad']))/scene['max_step_rad'])))
        substeps.append(steps);total_samples+=steps
    if total_samples>6500:raise ValueError('Robot collision analysis exceeds the 6500-pose limit')
    base=st['base_frame'];tool=st['tool_frame'];model=st['model']
    worst=math.inf;events=[];tested=0;contact_states=0;counts={'CONTACT':0,'MARGIN':0,'CLEAR_PROXY':0}
    def visit(q,t,idx):
        nonlocal worst,tested,contact_states
        result=check_configuration(q,model,base,tool,scene)
        tested+=1;counts[result['state']]+=1
        if result['state']!='CLEAR_PROXY':
            contact_states+=1
            if len(events)<60:
                events.append({'time_s':round(t,4),'instruction_index':idx,
                    'state':result['state'],'minimum_clearance_mm':result['minimum_clearance_mm'],
                    'pairs':result['contacts'][:5]})
        gap=result['minimum_clearance_mm']
        if gap is not None:worst=min(worst,gap)
    visit(traj[0]['joints_rad'],traj[0]['t_s'],-1)
    for a,b,n in zip(traj,traj[1:],substeps):
        for k in range(1,n+1):
            f=k/n
            q=[a['joints_rad'][i]+f*(b['joints_rad'][i]-a['joints_rad'][i]) for i in range(6)]
            visit(q,a['t_s']+f*(b['t_s']-a['t_s']),b['instruction_index'])
    status=('INCOMPLETE' if simulation['status']!='PREVIEWED' else
            'CONTACT' if counts['CONTACT'] else 'MARGIN' if counts['MARGIN'] else 'CLEAR_PROXY')
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'status':status,'program_status':simulation['status'],
            'preview_errors':simulation['errors'],'robot_model':model,
            'scene':scene,'checked_poses':tested,'max_joint_step_rad':scene['max_step_rad'],
            'sampled_contact_poses':counts['CONTACT'],'sampled_margin_poses':counts['MARGIN'],
            'minimum_clearance_mm':None if math.isinf(worst) else round(worst,3),
            'events':events,'event_list_truncated':contact_states>len(events),
            'evidence_warning':'Discrete sampled capsule/box proxy; not continuous collision detection or OEM CAD safety',
            'assumptions':['Capsule links use a uniform user-selected radius, not verified robot dimensions',
                           'Adjacent and second-neighbor links excluded from self-contact screening',
                           'Rotating tool/enclosure and dynamic obstacles are not modeled',
                           'A positive clearance does not guarantee the robot is collision-free between samples']}


def _halton(index,base):
    f=1.;r=0.
    while index>0:
        f/=base;r+=f*(index%base);index//=base
    return r


def reach_cloud(request):
    """Reproducible collision-colored FK samples; NOT workspace coverage or 6D IK map."""
    if not isinstance(request,dict) or not isinstance(request.get('station'),dict):
        raise ValueError('Expected station object')
    st=validate_station(request['station']);scene=validate_scene(st.get('collision_scene'))
    count=int(_number(request.get('samples',128),'samples',16,360))
    base=st['base_frame'];tool=st['tool_frame'];model=st['model']
    # Intentionally bounded joint sampling; user must not interpret omitted positions
    # as unreachable, nor assume a hit means an arbitrary TCP orientation is reachable.
    seed=st['start_joints_rad'];primes=(2,3,5,7,11,13)
    rows=[];clear=0
    for idx in range(count):
        q=seed if idx==0 else [max(LIMITS[k][0],min(LIMITS[k][1],seed[k]+(2*_halton(idx,primes[k])-1)*1.65)) for k in range(6)]
        result=check_configuration(q,model,base,tool,scene)
        if result['state']=='CLEAR_PROXY':clear+=1
        rows.append({'tcp_world_m':result['tcp_world_m'],'state':result['state'],
                     'joints_rad':[round(x,5) for x in q]})
    xyz=[x['tcp_world_m'] for x in rows]
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'model':model,'samples':count,'proxy_clear_samples':clear,
            'proxy_flagged_samples':count-clear,'points':rows,
            'sampled_envelope_m':{'min':[round(min(p[i] for p in xyz),4) for i in range(3)],
                                  'max':[round(max(p[i] for p in xyz),4) for i in range(3)]},
            'evidence_warning':'Forward-kinematic joint samples only. Not a voxel reachability map, 6D IK guarantee, or exhaustive workspace boundary. Collision proxy is uncalibrated.'}


def target_clearance(request):
    """Check one converged 6D IK target against the same capsule/fixture scene."""
    if not isinstance(request, dict) or not isinstance(request.get('station'),dict):
        raise ValueError('Expected station object')
    st=validate_station(request['station'])
    scene=validate_scene(st.get('collision_scene'))
    req={'model':st['model'],'seed_joints_rad':st['start_joints_rad'],
         'base_frame':st['base_frame'],'work_frame':st['work_frame'],
         'tool_frame':st['tool_frame'],'target_pose':request.get('target_pose')}
    ans=solve_target(req)
    check=None
    if ans['reachable']:
        check=check_configuration(ans['joints_rad'],st['model'],st['base_frame'],st['tool_frame'],scene)
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'status':check['state'] if check else 'IK_INCOMPLETE',
            'ik':ans,'clearance':check,
            'evidence_warning':'One solved target configuration checked against uncalibrated capsules/boxes; not a path or continuous collision guarantee.'}
