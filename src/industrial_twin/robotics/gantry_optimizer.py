"""ForgeTwin v0.33: bounded operation-wise robot/transport-axis schedule study.

The robot base stays FIXED while executing any CAM operation. Between operations it
returns to the provided reference-joint posture, translates on a rail/XYZ gantry,
then starts the next operation. The samples are not controller MoveL, coordinated
9DOF control, continuous clearance proofs or machine-executable instructions.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .manufacturing import (
    _validated_request, _samples, _simulate_placement, SCHEMA as CAM_SCHEMA,
)
from .external_axis import validate_axis, _moving_base, _check_state, _move_time
from .studio import _number, _checkvec, _fk_world, pose_matrix

SCHEMA = 'forgetwin-robot-gantry-optimization-v033-1'
DISCLAIMER = ('Study-only operation-boundary rail/XYZ relocations, sampled DH/capsule and '
              'carriage proxies. No continuous collision guarantee, controller trajectory, '
              'OEM calibration, milling dynamics, tool/workpiece engagement, or machine output.')
MAX_OPERATIONS = 10
MAX_PLACEMENTS = 8
MAX_STATES = 2400


def _groups(samples):
    groups = []
    for sample in samples:
        if not groups or groups[-1]['operation'] != sample['operation']:
            groups.append({'operation': sample['operation'], 'tool_id': sample['tool_id'], 'samples': []})
        if groups[-1]['tool_id'] != sample['tool_id']:
            raise ValueError('An operation changes tool midstream; split the source CAM operation')
        groups[-1]['samples'].append(sample)
    if not 1 <= len(groups) <= MAX_OPERATIONS:
        raise ValueError(f'Expected 1 to {MAX_OPERATIONS} consecutive CAM operations')
    if len({g['operation'] for g in groups}) != len(groups):
        raise ValueError('Discontinuous CAM operation identifiers are unsupported')
    return groups


def _validate(request):
    cfg = _validated_request(request)
    raw_axis = request.get('external_axis')
    if raw_axis is None:
        raw_axis = {'kind': 'rail_x', 'lower_m': [-.25], 'upper_m': [1.15], 'start_m': [0.]}
    axis = validate_axis(raw_axis)
    raw = request.get('candidate_positions_m')
    if raw is None:
        raw = [[x] if axis['kind'] == 'rail_x' else [x, 0., 0.] for x in cfg['shifts']]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_PLACEMENTS:
        raise ValueError('Supply 1 to 8 candidate carriage positions')
    n = 1 if axis['kind'] == 'rail_x' else 3
    options = []
    for i, item in enumerate(raw):
        vals = _checkvec(item, n, f'candidate_positions_m[{i}]', 3.)
        if any(not lo <= v <= hi for lo, v, hi in zip(axis['lower_m'], vals, axis['upper_m'])):
            raise ValueError(f'Candidate {i+1} outside external-axis bounds')
        if tuple(vals) in (tuple(p) for p in options):
            raise ValueError('Duplicate external-axis candidate positions')
        options.append(vals)
    if not all(math.isfinite(v) for p in options for v in p):
        raise ValueError('Nonfinite candidate position')
    objective = request.get('objective', 'min_time')
    if objective not in ('min_time', 'min_axis_travel'):
        raise ValueError('objective must be min_time or min_axis_travel')
    axis_step = _number(request.get('max_axis_step_m', .035), 'max_axis_step_m', .008, .10)
    joint_step = _number(request.get('max_joint_step_rad', .07), 'max_joint_step_rad', .015, .15)
    return cfg, axis, options, objective, axis_step, joint_step


def _environment(cfg):
    return bool(cfg['scene']['obstacles']) or cfg['scene']['floor_z_m'] is not None


def _screen_return(cfg, axis, position, endq, step):
    park = cfg['start']; change = max(abs(a-b) for a, b in zip(endq, park))
    n = max(1, math.ceil(change / step))
    st = {'model': cfg['model'], 'base_frame': cfg['base'], 'tool_frame': cfg['tool']}
    contacts = margins = 0
    min_clear = math.inf
    trace = []
    for i in range(1, n+1):
        f = i/n
        q = [a+(b-a)*f for a,b in zip(endq,park)]
        check = _check_state(st, axis, cfg['scene'], q, position)
        contacts += check['state'] == 'CONTACT'
        margins += check['state'] == 'MARGIN'
        if check['minimum_clearance_mm'] is not None:
            min_clear=min(min_clear,check['minimum_clearance_mm'])
        base = _moving_base(st, axis, position)
        _, links = _fk_world(q,cfg['model'],pose_matrix(base),pose_matrix(cfg['tool']))
        trace.append({'external_axes_m':position,'joints_rad':q,'tcp_world_m':check['tcp_world_m'],
                      'link_points_world_m':links,'kind':'Park', 'clearance_state':check['state']})
    # v0.32 time is a simplified max-joint-speed bound, so use the same here.
    return {'duration_s':change/cfg['joint_speed'], 'contacts':contacts, 'margins':margins,
            'minimum_clearance_mm':None if math.isinf(min_clear) else min_clear, 'trace':trace}


def _transport(cfg, axis, from_pos, to_pos, step):
    """Screen moving carriage and stationary parked 6R model along sampled translation."""
    st={'model':cfg['model'],'base_frame':cfg['base'],'tool_frame':cfg['tool']}
    distance=sum(abs(a-b) for a,b in zip(from_pos,to_pos))
    n=max(1, math.ceil(max(abs(a-b) for a,b in zip(from_pos,to_pos))/step))
    contacts=margins=0;minimum=math.inf;trace=[]
    for i in range(n+1):
        f=i/n
        p=[a+(b-a)*f for a,b in zip(from_pos,to_pos)]
        check=_check_state(st,axis,cfg['scene'],cfg['start'],p)
        contacts+=check['state']=='CONTACT';margins+=check['state']=='MARGIN'
        if check['minimum_clearance_mm'] is not None:minimum=min(minimum,check['minimum_clearance_mm'])
        base = _moving_base(st, axis, p)
        _, links = _fk_world(cfg['start'],cfg['model'],pose_matrix(base),pose_matrix(cfg['tool']))
        trace.append({'external_axes_m':p,'joints_rad':list(cfg['start']),
                      'link_points_world_m':links,'tcp_world_m':check['tcp_world_m'], 'kind':'Transport','clearance_state':check['state']})
    return {'time_s':_move_time(from_pos,to_pos,axis['velocity_m_s'],axis['acceleration_m_s2']),
            'axis_travel_m':distance,'contacts':contacts,'margins':margins,
            'minimum_clearance_mm':None if math.isinf(minimum) else minimum,'trace':trace}


def _local(cfg, axis, group, position, joint_step):
    c = copy.deepcopy(cfg)
    st={'model':cfg['model'],'base_frame':cfg['base'],'tool_frame':cfg['tool']}
    c['base'] = _moving_base(st,axis,position)
    result = _simulate_placement(c,group['samples'],0.)
    if not result['completed']:
        return {'status':'INCOMPLETE_IK','failure':result['failure'],'targets_solved':result['ik_targets_solved'],
                'targets_required':result['ik_targets_required'],'time_s':None,'placement_m':position}
    parked=_screen_return(cfg,axis,position,result['trajectory'][-1]['joint_rad'],joint_step)
    contacts=result['contact_proxy_samples']+parked['contacts']
    margins=result['margin_proxy_samples']+parked['margins']
    state='CONTACT_PROXY' if contacts else 'NEAR_PROXY' if margins else ('SAMPLED_CLEAR_PROXY' if _environment(cfg) else 'NO_FIXTURES_MODELED')
    values=[v for v in (result['minimum_proxy_clearance_mm'],parked['minimum_clearance_mm']) if v is not None]
    return {'status':state,'failure':None,'targets_solved':result['ik_targets_solved'],
            'targets_required':result['ik_targets_required'],'placement_m':position,
            'time_s':round(result['estimated_total_s']+parked['duration_s'],5),
            'motion_s':result['estimated_motion_s'],'park_s':round(parked['duration_s'],5),
            'tool_id':group['tool_id'], 'operation':group['operation'],
            'minimum_clearance_mm':min(values) if values else None,
            'contacts':contacts,'margins':margins,'trajectory':result['trajectory'],
            'return_trace':parked['trace']}


def _feasible(x):
    return x['status'] in ('SAMPLED_CLEAR_PROXY','NO_FIXTURES_MODELED')


def _select(cost, obj):
    return (round(cost['time_s'],8),round(cost['axis_travel_m'],8)) if obj=='min_time' else (round(cost['axis_travel_m'],8),round(cost['time_s'],8))


def _optimize(local, transfers, options, cfg, objective):
    """DP across operation-boundary placements; never claims continuous feasibility."""
    rows=[]
    for i, candidates in enumerate(local):
        row={}
        for j, stage in enumerate(candidates):
            if not _feasible(stage):continue
            predecessor = [] if i==0 else rows[i-1].items()
            paths=[(None, {'time_s':0.,'axis_travel_m':0.,'indices':[]})] if i==0 else list(predecessor)
            for k, prev in paths:
                transfer=transfers[(i,k,j)]
                if transfer['contacts'] or transfer['margins']:continue
                overhead=cfg['tool_change'] if i and local[i-1][k]['tool_id']!=stage['tool_id'] else 0.
                new={'time_s':prev['time_s']+transfer['time_s']+stage['time_s']+overhead,
                     'axis_travel_m':prev['axis_travel_m']+transfer['axis_travel_m'],
                     'indices':prev['indices']+[j]}
                old=row.get(j)
                if old is None or _select(new,objective)<_select(old,objective):row[j]=new
        rows.append(row)
    if not rows[-1]:return None
    best=min(rows[-1].values(),key=lambda cost:_select(cost,objective))
    return {'indices':best['indices'],'estimated_total_s':round(best['time_s'],3),
            'axis_travel_m':round(best['axis_travel_m'],5)}


def _trace_schedule(selection, local, transfers, options, cfg):
    if selection is None:return [],[]
    events=[];playback=[];t=0.;prev=None
    for i,j in enumerate(selection['indices']):
        tr=transfers[(i,prev,j)];op=local[i][j];start_t=t
        # Transport trajectory: each point timestamp is a preview interpolation, not controller timing.
        for k,p in enumerate(tr['trace']):
            playback.append({**p,'t_s':round(t+tr['time_s']*k/max(1,len(tr['trace'])-1),4),
                             'operation':None})
        t+=tr['time_s'];
        if i and local[i-1][prev]['tool_id']!=op['tool_id']:
            t+=cfg['tool_change']
        processing_start=t
        for p in op['trajectory']:
            playback.append({'t_s':round(t+p['time_s'],4),'kind':'Process',
                             'operation':op['operation'],'external_axes_m':options[j],
                             'joints_rad':p['joint_rad'],'tcp_world_m':p['tcp_world_m'],
                             'link_points_world_m':p['link_points_world_m'], 'clearance_state':op['status'],'mode':p['mode']})
        # _simulate_placement time ends when last path sample finishes; park afterward.
        local_process=op['time_s']-op['park_s']
        t+=local_process
        for k,p in enumerate(op['return_trace']):
            playback.append({**p,'t_s':round(t+op['park_s']*(k+1)/max(1,len(op['return_trace'])),4),
                             'operation':op['operation']})
        t+=op['park_s']
        events.append({'operation':op['operation'],'tool_id':op['tool_id'],
                       'placement_m':options[j],'start_s':round(start_t,4),
                       'process_start_s':round(processing_start,4),'end_s':round(t,4),
                       'transport_s':round(tr['time_s'],4),'processing_and_park_s':round(op['time_s'],4),
                       'tool_change_s':cfg['tool_change'] if i and local[i-1][prev]['tool_id']!=op['tool_id'] else 0.,
                       'transport_contacts':tr['contacts'],'stage_status':op['status'],
                       'targets_solved':op['targets_solved']})
        prev=j
    if len(playback)>MAX_STATES:raise ValueError('Optimized preview exceeds sampled state limit')
    return events,playback


def study(request):
    cfg,axis,options,objective,axis_step,joint_step=_validate(request)
    samples=_samples(cfg['cam'],cfg['step'])
    groups=_groups(samples)
    loc=[[ _local(cfg,axis,g,p,joint_step) for p in options] for g in groups]
    # Full returned routes are only kept for the chosen schedule; per-candidate table is compact.
    transfers={}
    for i in range(len(groups)):
        prev_indices=[None] if i==0 else range(len(options))
        for k in prev_indices:
            start=axis['start_m'] if k is None else options[k]
            for j,p in enumerate(options):
                transfers[(i,k,j)]=_transport(cfg,axis,start,p,axis_step)
    optimal=_optimize(loc,transfers,options,cfg,objective)
    static_options=[]
    for j,p in enumerate(options):
        # Evaluate static layouts under *identical* parked-between-operations assumptions.
        if not all(_feasible(row[j]) for row in loc):continue
        tr0=transfers[(0,None,j)]
        if tr0['contacts'] or tr0['margins']:continue
        cost=tr0['time_s']+sum(row[j]['time_s'] for row in loc)
        for i in range(1,len(loc)):
            tr=transfers[(i,j,j)]
            if tr['contacts'] or tr['margins']:break
            cost+=tr['time_s']
            if loc[i-1][j]['tool_id']!=loc[i][j]['tool_id']:cost+=cfg['tool_change']
        else:
            static_options.append({'placement_m':p,'estimated_total_s':round(cost,3),
                                   'initial_transport_s':round(tr0['time_s'],3)})
    static_best=min(static_options,key=lambda r:r['estimated_total_s']) if static_options else None
    events,playback=_trace_schedule(optimal,loc,transfers,options,cfg)
    profile=cfg['scene'].get('link_geometry')
    if profile and playback:
        from .link_geometry import articulation
        st={'base_frame':cfg['base']}
        for state in playback:
            base=_moving_base(st,axis,state['external_axes_m'])
            visual=articulation(state['joints_rad'],cfg['model'],base,cfg['tool'],profile,include_visual=True)
            state['link_spheres_world']=visual['spheres_world']
            state['link_visual_triangles_world']=visual['preview_triangles_world']
    table=[]
    for i,group in enumerate(groups):
        table.append({'operation':group['operation'],'tool_id':group['tool_id'],
                      'targets':len(group['samples']),
                      'candidates':[{k:v for k,v in result.items() if k not in ('trajectory','return_trace')}
                                    for result in loc[i]]})
    evidence=bool(_environment(cfg))
    possible_saving=(static_best['estimated_total_s']-optimal['estimated_total_s'] if optimal and static_best else None)
    fingerprint=hashlib.sha256(json.dumps(cfg['job'],sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()
    return {'schema_version':SCHEMA,'source_cam_schema':CAM_SCHEMA,'source_cam_job_sha256':fingerprint,
            'source_cad_sha256':cfg['cad_sha256'],'source_cad_hash_verified':False,'simulation_only':True,
            'hardware_output':False,'controller_program_generated':False,'machine_safety_approved':False,
            'objective':objective,'external_axis':axis,'candidate_positions_m':options,
            'operation_count':len(groups),'target_count':len(samples),'operations':table,
            'optimized_schedule':optimal,'events':events,'playback':playback,
            'static_candidates':static_options,'best_static_schedule':static_best,
            'modeled_time_difference_vs_static_s':None if possible_saving is None else round(possible_saving,3),
            'environment_fixtures_declared':evidence,
            'collision_geometry_mode':('MESH_BOUNDED_SPHERES' if profile else 'PER_LINK_CAPSULES' if cfg['scene'].get('link_radii_m') else 'UNIFORM_CAPSULES'),
            'source_link_hashes':[link['sha256'] for link in profile['links']] if profile else [],
            'geometry_safety_certified':False,
            'comparison_status':('NO_ELIGIBLE_SAMPLED_SCHEDULE' if optimal is None else
                                 'MODELLED_WITH_FIXTURES_UNVERIFIED' if evidence else 'NO_ENVIRONMENT_FIXTURES'),
            'sampled_transition_count':sum(len(t['trace']) for t in transfers.values()),
            'warnings':[DISCLAIMER,
                'Robot stays at one fixed base for each CAM operation; no simultaneous rail and cutting motion.',
                'Transport happens only at operation boundaries with robot in an assumed parked joint posture.',
                'Park is NOT a geometrically verified retract, and the actual part/tool/holder is absent from collision screening.',
                'Candidate IK solutions and joint-sampled proxy contact checks cannot prove continuous MoveL or robot safety.',
                'Timing is illustrative; optimizer cannot authorize controller programs or manufacturing.',
                'v0.34: Per-link capsules and source-derived bounding spheres are non-certified conservative approximations; imported assets do not prove calibrated frames or correct mesh dimensions.']}


def demo():
    """A reproducible two-operation CAM task with a bounded X rail."""
    from .manufacturing import demo as cam_demo
    req=copy.deepcopy(cam_demo())
    req['rail_positions_m']=[0.,.20,.45]
    req['external_axis']={'kind':'rail_x','lower_m':[-.1],'upper_m':[.8],
                          'start_m':[0.],'velocity_m_s':[.27],'acceleration_m_s2':[.55]}
    req['candidate_positions_m']=[[0.],[.20],[.45]]
    req['objective']='min_time'
    return req


def relocation_demo():
    """Deterministic teaching fixture creates a real position-dependent proxy conflict.

    Fixture is specifically positioned relative to the reference UR10e DH link model;
    it is NOT a real workcell and should not be reused with another robot calibration.
    """
    req=demo()
    req['cam_job']['stock_mm'][0]=450
    req['cam_job']['operations'][1]['rect_mm'][0]=310
    center=[.016656,.013976,.67038]
    size=.016
    req['collision_scene']['obstacles']=[{
        'name':'Reference elbow clearance demonstration fixture',
        'min_m':[v-size for v in center], 'max_m':[v+size for v in center],
    }]
    return req
