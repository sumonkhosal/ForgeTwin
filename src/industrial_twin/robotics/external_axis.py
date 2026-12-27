"""ForgeTwin v0.31 external-axis motion *study*.

A 6R DH proxy mounted on a world-aligned rail X or XYZ gantry. Samples combined
axis/joint motion and checks v0.29's world-frame capsule/AABB collision model.
This is NOT a controller synchronizer, ISO-rated safety check, or MoveL planner.
"""
from __future__ import annotations

import copy
import math

from .cobot_paths import LIMITS
from .studio import (
    validate_station, pose_matrix, matrix_pose, _fk_world, _inv, _matmul,
    _try_ik, _number, _checkvec,
)
from .safety import validate_scene, check_configuration
from .planning import _axis_profile

SCHEMA = 'forgetwin-robot-external-axis-v031-1'
EVIDENCE = ('Bounded sampled 6R DH / translated-base simulation. '
            'Not continuous collision detection, controller-level synchronization, '
            'manufacturer CAD, dynamics, or robot/machine safety validation.')


def _vector(raw, n, name, low=-3., high=3.):
    if not isinstance(raw, list) or len(raw) != n:
        raise ValueError(f'{name} must contain exactly {n} values')
    return [_number(v, f'{name}[{i}]', low, high) for i, v in enumerate(raw)]


def validate_axis(raw):
    if not isinstance(raw, dict):
        raise ValueError('external_axis must be an object')
    kind = raw.get('kind', 'rail_x')
    if kind not in ('rail_x', 'gantry_xyz'):
        raise ValueError('External axis kind must be rail_x or gantry_xyz')
    n = 1 if kind == 'rail_x' else 3
    lower = _vector(raw.get('lower_m', [0.]*n), n, 'lower_m', -3., 3.)
    upper = _vector(raw.get('upper_m', ([1.8] if n == 1 else [1.8, 1.0, .45])), n, 'upper_m', -3., 3.)
    if any(not .05 <= hi-lo <= 3. for lo, hi in zip(lower, upper)):
        raise ValueError('Axis travel range must be between 0.05 and 3 m')
    start = _vector(raw.get('start_m', lower), n, 'start_m', -3., 3.)
    if any(not lo <= v <= hi for lo, v, hi in zip(lower, start, upper)):
        raise ValueError('External axis start outside travel bounds')
    velocity = _vector(raw.get('velocity_m_s', [.25]*n), n, 'velocity_m_s', .005, 1.)
    acceleration = _vector(raw.get('acceleration_m_s2', [.5]*n), n, 'acceleration_m_s2', .01, 4.)
    carriage = _vector(raw.get('carriage_half_extent_m', [.16, .16, .08]), 3, 'carriage_half_extent_m', .02, .5)
    offset = _vector(raw.get('carriage_offset_m', [0., 0., -.12]), 3, 'carriage_offset_m', -.6, .6)
    return {'kind': kind, 'lower_m': lower, 'upper_m': upper, 'start_m': start,
            'velocity_m_s': velocity, 'acceleration_m_s2': acceleration,
            'carriage_half_extent_m': carriage, 'carriage_offset_m': offset}


def _axes3(axis, position):
    return [position[0], 0., 0.] if axis['kind'] == 'rail_x' else list(position)


def _moving_base(st, axis, position):
    out = copy.deepcopy(st['base_frame'])
    shift = _axes3(axis, position)
    out['translation_m'] = [out['translation_m'][i] + shift[i] for i in range(3)]
    return out


def _box_gap(a_lo, a_hi, b_lo, b_hi):
    """AABB separation (m); negative on overlap; near contact treated as contact."""
    sep = [max(b_lo[i]-a_hi[i], a_lo[i]-b_hi[i], 0.) for i in range(3)]
    if any(x > 0 for x in sep):
        return math.sqrt(sum(x*x for x in sep))
    return -min(min(a_hi[i],b_hi[i])-max(a_lo[i],b_lo[i]) for i in range(3))


def _check_state(st, axis, scene, q, position):
    base = _moving_base(st, axis, position)
    robot = check_configuration(q, st['model'], base, st['tool_frame'], scene)
    center = [base['translation_m'][i] + axis['carriage_offset_m'][i] for i in range(3)]
    lo = [center[i]-axis['carriage_half_extent_m'][i] for i in range(3)]
    hi = [center[i]+axis['carriage_half_extent_m'][i] for i in range(3)]
    carriage_gaps = [( _box_gap(lo, hi, ob['min_m'], ob['max_m']), ob['name']) for ob in scene['obstacles']]
    if scene['floor_z_m'] is not None:
        carriage_gaps.append((lo[2]-scene['floor_z_m'], 'Floor'))
    worst = min(carriage_gaps, default=(math.inf, None), key=lambda p:p[0])
    margin = scene['safety_margin_m']
    body_gap = robot['minimum_clearance_mm']
    carriage_gap_mm = None if math.isinf(worst[0]) else round(worst[0]*1000.,3)
    full_gap = min((x for x in (body_gap, carriage_gap_mm) if x is not None), default=None)
    state = ('CONTACT' if robot['state'] == 'CONTACT' or worst[0] <= 0 else
             'MARGIN' if robot['state'] == 'MARGIN' or worst[0] <= margin else
             'CLEAR_PROXY')
    return {'state': state, 'minimum_clearance_mm': full_gap,
            'robot_state': robot['state'], 'carriage_clearance_mm': carriage_gap_mm,
            'carriage_nearest': worst[1], 'tcp_world_m':robot['tcp_world_m']}


def _trace(st, axis, scene, q, axes, time_s, stage_index, motion):
    base = _moving_base(st, axis, axes)
    tcp, points = _fk_world(q, st['model'], pose_matrix(base), pose_matrix(st['tool_frame']))
    check = _check_state(st, axis, scene, q, axes)
    return {'t_s': round(time_s, 5), 'instruction_index': stage_index,
            'motion_type': motion, 'joints_rad': [round(x, 7) for x in q],
            'external_axes_m': [round(x, 6) for x in axes],
            'base_world_m': [round(v, 6) for v in base['translation_m']],
            'tcp_world_m': [round(tcp[i][3], 6) for i in range(3)],
            'tcp_pose_world': matrix_pose(tcp),
            'link_points_world_m': [[round(v,6) for v in p] for p in points],
            'clearance': check}


def validate_study(request):
    if not isinstance(request, dict) or not isinstance(request.get('station'), dict):
        raise ValueError('Expected station')
    st = validate_station(request['station'])
    axis = validate_axis(request.get('external_axis', {}))
    stages = request.get('stages')
    if not isinstance(stages, list) or not 1 <= len(stages) <= 8:
        raise ValueError('Expected 1–8 external-axis study stages')
    normalized=[]
    for i, item in enumerate(stages):
        if not isinstance(item, dict): raise ValueError(f'Stage {i+1} must be an object')
        name=item.get('name', f'Stage {i+1}')
        if not isinstance(name, str) or not 1 <= len(name) <= 65 or any(ord(c)<32 for c in name):
            raise ValueError('Invalid stage name')
        pos=_vector(item.get('target_axes_m'), len(axis['start_m']), f'Stage {i+1} axes')
        if any(not lo<=v<=hi for lo,v,hi in zip(axis['lower_m'],pos,axis['upper_m'])):
            raise ValueError(f'Stage {i+1} axes outside axis bounds')
        q=_checkvec(item.get('target_joints_rad'), 6, f'Stage {i+1} joints',7.)
        if any(not lo<=v<=hi for (lo,hi),v in zip(LIMITS,q)):
            raise ValueError(f'Stage {i+1} joint limits exceeded')
        normalized.append({'name':name,'target_axes_m':pos,'target_joints_rad':q})
    mode=request.get('mode','synchronized')
    if mode not in ('synchronized','sequential'):
        raise ValueError('mode must be synchronized or sequential')
    joint_speed=_number(request.get('joint_speed_rad_s',.8),'joint_speed_rad_s',.05,2.)
    max_joint_step=_number(request.get('max_joint_step_rad',.06),'max_joint_step_rad',.015,.15)
    max_axis_step=_number(request.get('max_axis_step_m',.025),'max_axis_step_m',.008,.10)
    return st,axis,normalized,mode,joint_speed,max_joint_step,max_axis_step


def _move_time(start, end, speed, acceleration):
    return max((_axis_profile(b-a,v,acc)['duration_s'] for a,b,v,acc in zip(start,end,speed,acceleration)), default=0.)


def _motion(st, axis, stages, mode, joint_speed, joint_step, axis_step, scene):
    q=list(st['start_joints_rad']);p=list(axis['start_m']);t=0.
    trajectory=[_trace(st,axis,scene,q,p,t,-1,'Start')]
    operations=[]
    for index, stage in enumerate(stages):
        destq=stage['target_joints_rad'];destp=stage['target_axes_m']
        jt=_move_time(q,destq,[joint_speed]*6,[st['acceleration_rad_s2']]*6)
        at=_move_time(p,destp,axis['velocity_m_s'],axis['acceleration_m_s2'])
        start_time=t
        if mode=='synchronized':
            pieces=[(q,destq,p,destp,max(at,jt),'Coordinated')]
        else:
            pieces=[(q,q,p,destp,at,'AxisOnly'),(q,destq,destp,destp,jt,'JointOnly')]
        count=0
        for aq,bq,ap,bp,duration,label in pieces:
            n=max(1,math.ceil(max(abs(b-a) for a,b in zip(aq,bq))/joint_step),
                  math.ceil(max(abs(b-a) for a,b in zip(ap,bp))/axis_step))
            if len(trajectory)+n>2200:
                raise ValueError('External-axis motion exceeds 2200 sampled configurations')
            for k in range(1,n+1):
                f=k/n
                qq=[a+f*(b-a) for a,b in zip(aq,bq)]
                pp=[a+f*(b-a) for a,b in zip(ap,bp)]
                trajectory.append(_trace(st,axis,scene,qq,pp,t+duration*f,index,label))
            count+=n;t+=duration
        operations.append({'index':index,'name':stage['name'],'type':'ExternalAxisMove',
                           'status':'STUDIED', 'start_s':round(start_time,4),
                           'end_s':round(t,4),'duration_s':round(t-start_time,4),
                           'axis_motion_s':round(at,4),'joint_motion_s':round(jt,4),
                           'samples':count,'motion_mode':mode})
        q=list(destq);p=list(destp)
    worst=min((r['clearance']['minimum_clearance_mm'] for r in trajectory
               if r['clearance']['minimum_clearance_mm'] is not None),default=None)
    count=sum(r['clearance']['state']=='CONTACT' for r in trajectory)
    warning=sum(r['clearance']['state']=='MARGIN' for r in trajectory)
    state=('CONTACT' if count else 'MARGIN' if warning else 'CLEAR_PROXY')
    events=[{'time_s':r['t_s'],'stage_index':r['instruction_index'],
             'state':r['clearance']['state'],'axes_m':r['external_axes_m'],
             'minimum_clearance_mm':r['clearance']['minimum_clearance_mm'],
             'carriage_nearest':r['clearance']['carriage_nearest']}
            for r in trajectory if r['clearance']['state']!='CLEAR_PROXY']
    return {'schema_version':SCHEMA,'status':state,'duration_s':round(t,4),
            'samples':len(trajectory),'trajectory':trajectory,'operations':operations,
            'errors':[],'origin':'SIMULATED', 'hardware_output':False,
            'controller_validated':False,'reference_program_executed':False,
            'contact_samples':count,'margin_samples':warning,
            'minimum_clearance_mm':worst,'events':events[:32],
            'events_truncated':len(events)>32,'assumptions':[EVIDENCE,
             'Synchronized timing is max(independent axis rest-to-rest estimates).',
             'Joint and stage positions interpolate linearly by shared normalized time; no dynamic blending.',
             'Carriage is world-aligned AABB; base orientation is fixed.']} 


def study(request):
    st,axis,stages,mode,joint_speed,jstep,astep=validate_study(request)
    scene=validate_scene(st.get('collision_scene'))
    main=_motion(st,axis,stages,mode,joint_speed,jstep,astep,scene)
    other_mode='sequential' if mode=='synchronized' else 'synchronized'
    other=_motion(st,axis,stages,other_mode,joint_speed,jstep,astep,scene)
    main['external_axis']=axis
    main['mode']=mode
    main['stages']=stages
    main['comparison']={'selected_mode':mode,'selected_duration_s':main['duration_s'],
        'alternative_mode':other_mode,'alternative_duration_s':other['duration_s'],
        'alternative_status':other['status'], 'alternative_contact_samples':other['contact_samples'],
        'warning':'Approximate stop–go bounds, not controller or plant measurements. Modes have different joint/base swept paths.'}
    main['evidence_warning']=EVIDENCE
    return main


def placement_sweep(request):
    """Fixed world-target 6D IK at a bounded set of rail positions; not path planning."""
    st,axis,stages,mode,_,_,_=validate_study(request)
    if axis['kind']!='rail_x':raise ValueError('Placement sweep is restricted to X rails')
    count=int(_number(request.get('samples',9),'samples',3,15))
    target=request.get('target_pose_world')
    if target is None:
        # Use the FK TCP at first stage's joint target / stage position as a reproducible target.
        b=_moving_base(st,axis,stages[0]['target_axes_m'])
        target,_=_fk_world(stages[0]['target_joints_rad'],st['model'],pose_matrix(b),pose_matrix(st['tool_frame']))
    else:
        from .studio import _xyz_rpy
        target=pose_matrix(_xyz_rpy(target,'target_pose_world'))
    scene=validate_scene(st.get('collision_scene'))
    result=[];seed=list(st['start_joints_rad'])
    for i in range(count):
        x=axis['lower_m'][0]+(axis['upper_m'][0]-axis['lower_m'][0])*i/(count-1)
        base=_moving_base(st,axis,[x]);t=_matmul(_matmul(_inv(pose_matrix(base)),target),_inv(pose_matrix(st['tool_frame'])))
        sol=_try_ik(t,seed,st['model'])
        status='UNREACHABLE_IK'
        clearance=None
        if sol['reachable']:
            check=_check_state(st,axis,scene,sol['joints_rad'],[x]);status=check['state']
            clearance=check['minimum_clearance_mm'];seed=sol['joints_rad']
        result.append({'position_m':round(x,5),'status':status,'reachable_ik':sol['reachable'],
                       'ik_position_error_mm':sol['position_error_mm'],
                       'ik_orientation_error_deg':sol['orientation_error_deg'],
                       'minimum_clearance_mm':clearance})
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'target_pose_world':matrix_pose(target),'samples':result,
            'reachable_count':sum(x['reachable_ik'] for x in result),
            'proxy_clear_count':sum(x['status']=='CLEAR_PROXY' for x in result),
            'evidence_warning':'Deterministic 6D IK using a few seeds; failure is not proof of unreachable placement. No inter-placement motion checking. '+EVIDENCE}


def demo_study(kind='rail_x'):
    from .studio import demo
    if kind not in ('rail_x','gantry_xyz'):raise ValueError('Unsupported demo axis')
    st=demo('ur10e')
    axis=validate_axis({'kind':kind})
    def p(x,y=0,z=0):return [x] if kind=='rail_x' else [x,y,z]
    return {'station':st,'external_axis':axis,'mode':'synchronized',
            'joint_speed_rad_s':.8,
            'stages':[{'name':'Translate & approach','target_axes_m':p(.65,.20,.08),
                       'target_joints_rad':[.52,-1.35,1.57,-.43,1.48,.28]},
                      {'name':'Work zone B','target_axes_m':p(1.20,.55,.19),
                       'target_joints_rad':[.56,-1.31,1.54,-.45,1.52,.32]},
                      {'name':'Return to home','target_axes_m':p(0.,0.,0.),
                       'target_joints_rad':list(st['start_joints_rad'])}]}
