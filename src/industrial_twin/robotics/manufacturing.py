"""ForgeTwin v0.32: traceable *simulation-only* CAM -> robot motion feasibility study.

Rebuilds the CAM path from a validated 2.5D job; translates millimeter tool-center
points into world-frame TCP positions and attempts orientation-constrained UR DH IK.
Output is a research draft, never executable robot or CNC instructions.

Critical exclusions: workpiece contact/process forces, tool-axis suitability, rail
controller synchronization, continuous collision certification, OEM calibration.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from industrial_twin.cam.toolpath import SAMPLE_CAM, run_cam
from .cobot_paths import DEFAULT_START, LIMITS, ROBOT_MODELS, frames
from .studio import (IDENTITY, _matmul, _inv, _try_ik, _fk_world,
                                _checkvec, matrix_pose, pose_matrix, _number)
from .safety import check_configuration, validate_scene

SCHEMA = 'forgetwin-cam-robot-study-v032-1'
DISCLAIMER = ('Research-only sampled UR-class DH and capsule collision proxies. '
              'No OEM robot calibration, cutter/workpiece engagement, process force, '
              'continuous collision certification, robot/controller postprocessor or hardware command.')
MAX_MOTION_SEGMENTS = 100
MAX_IK_SAMPLES = 250


def _frame(value, name):
    if not isinstance(value,dict):
        raise ValueError(f'{name} must be a pose object')
    return {'translation_m': _checkvec(value.get('translation_m'),3,f'{name}.translation_m',5.),
            'rpy_deg':_checkvec(value.get('rpy_deg'),3,f'{name}.rpy_deg',3600.)}


def _validated_request(data):
    if not isinstance(data,dict):raise ValueError('Expected a CAM robot study object')
    if data.get('review_confirmed') is not True:
        raise ValueError('Confirm the CAM/robot mapping review before studying trajectories')
    job=data.get('cam_job')
    if not isinstance(job,dict):raise ValueError('cam_job must be the CAM source job, not a G-code or arbitrary trajectory')
    if data.get('cad_source'):
        if data.get('cad_review_confirmed') is not True:
            raise ValueError('CAD-derived jobs require explicit CAD geometry/orientation review')
        digest=data.get('cad_sha256')
        if not isinstance(digest,str) or len(digest)!=64 or any(v not in '0123456789abcdef' for v in digest):
            raise ValueError('Reviewed CAD source fingerprint required')
    cam=run_cam(job)  # Regenerate and revalidate on server; never trust submitted motion samples.
    if len(cam['toolpath'])>MAX_MOTION_SEGMENTS:
        raise ValueError(f'CAM job has more than {MAX_MOTION_SEGMENTS} motion segments; split the study')
    robot=data.get('robot')
    if not isinstance(robot,dict):raise ValueError('robot must be an object')
    model=robot.get('model','ur10e')
    if model not in ROBOT_MODELS:raise ValueError('Only demonstrated UR5e/UR10e/UR16e models supported')
    joints=_checkvec(robot.get('start_joints_rad'),6,'start_joints_rad',7.)
    if any(not a<=v<=b for v,(a,b) in zip(joints,LIMITS)):
        raise ValueError('Initial robot joint angle outside demonstrator limits')
    base=_frame(robot.get('base_frame',IDENTITY),'base_frame')
    tool=_frame(robot.get('tool_frame',IDENTITY),'tool_frame')
    work=_frame(data.get('workpiece_frame'),'workpiece_frame')
    tcp_rpy=_checkvec(data.get('tcp_orientation_rpy_deg'),3,'tcp_orientation_rpy_deg',3600.)
    options=data.get('rail_positions_m',[0.])
    if not isinstance(options,list) or not 1<=len(options)<=5:
        raise ValueError('Supply one to five X-rail placement offsets')
    shifts=[_number(v,'rail offset',-.9,.9) for v in options]
    if len(set(shifts))!=len(shifts):raise ValueError('Rail placements must be distinct')
    sample_step=_number(data.get('sample_step_mm',28),'sample_step_mm',10,65)
    max_rapid=_number(data.get('robot_rapid_mm_min',6500),'robot rapid speed',100,12000)
    speed_scale=_number(data.get('cutting_feed_scale',1.),'cutting feed scale',.1,2.0)
    joint_speed=_number(data.get('joint_speed_rad_s',1.1),'joint speed',.1,2.5)
    tool_change=_number(data.get('tool_change_s',14),'tool-change overhead',0,180)
    scene=validate_scene(data.get('collision_scene'))
    return {'cam':cam,'job':job,'model':model,'start':joints,'base':base,'tool':tool,
            'work':work,'tcp_rpy':tcp_rpy,'shifts':shifts,'step':sample_step,'rapid':max_rapid,
            'feed_scale':speed_scale,'joint_speed':joint_speed,'tool_change':tool_change,
            'scene':scene,'cad_sha256':data.get('cad_sha256') if data.get('cad_source') else None}


def _samples(cam, step):
    """Preserve all G0/G1 corners; add bounded interior chord samples, never truncate."""
    samples=[]
    for index,move in enumerate(cam['toolpath']):
        a,b=move['from_mm'],move['to_mm']
        count=max(1,math.ceil(math.dist(a,b)/step))
        if len(samples)+count>MAX_IK_SAMPLES:
            raise ValueError(f'CAM route needs >{MAX_IK_SAMPLES} IK samples; reduce scope, do not decimate cutting corners')
        for j in range(1,count+1):
            f=j/count
            samples.append({'xyz_mm':[a[k]+f*(b[k]-a[k]) for k in range(3)],
                            'mode':move['mode'],'tool_id':move['tool'],
                            'operation':move['operation'],'cam_segment':index+1,
                            'feed_mm_min':move['feed_mm_min'], 'boundary':j==count})
    return samples


def _tcp_target(sample, world_work, rotation):
    p=sample['xyz_mm']
    ret=[[float(i==j) for j in range(4)] for i in range(4)]
    for i in range(3):
        ret[i][3]=world_work[i][3]+sum(world_work[i][k]*p[k]/1000. for k in range(3))
        for j in range(3):ret[i][j]=rotation[i][j]
    return ret


def _translation(base, x):
    out=copy.deepcopy(base)
    out['translation_m'][0]+=x
    return out


def _simulate_placement(cfg,samples,offset):
    base=_translation(cfg['base'],offset)
    tbase=pose_matrix(base);work=pose_matrix(cfg['work']);tool=pose_matrix(cfg['tool'])
    orientation=pose_matrix({'translation_m':[0.,0.,0.],'rpy_deg':cfg['tcp_rpy']})
    q=list(cfg['start']);time_s=0.;last_tcp,_=_fk_world(q,cfg['model'],tbase,tool)
    trajectory=[]; min_gap=math.inf; contacts=0; margins=0
    missing=None; tool_previous=None; changes=0
    motion_time=0.;tool_change_time=0.;limit_peak=0.
    # Include the *start configuration* in screening; a robot already intersecting
    # a fixture must never disappear from the report merely because it moves out.
    initial=check_configuration(q,cfg['model'],base,cfg['tool'],cfg['scene'])
    if initial['minimum_clearance_mm'] is not None:
        min_gap=min(min_gap,initial['minimum_clearance_mm'])
    contacts+=initial['state']=='CONTACT';margins+=initial['state']=='MARGIN'
    for i,sample in enumerate(samples):
        desired=_tcp_target(sample,work,orientation)
        flange=_matmul(_matmul(_inv(tbase),desired),_inv(tool))
        solved=_try_ik(flange,q,cfg['model'])
        if not solved['reachable']:
            missing={'sample_index':i+1,'cam_segment':sample['cam_segment'],
                     'tool_id':sample['tool_id'],'position_error_mm':solved['position_error_mm'],
                     'orientation_error_deg':solved['orientation_error_deg'],
                     'why':'Seed-limited numerical 6D IK did not converge. This does not prove physical unreachability.'}
            break
        qnext=solved['joints_rad']
        if tool_previous is not None and sample['tool_id']!=tool_previous:
            changes+=1;tool_change_time+=cfg['tool_change'];time_s+=cfg['tool_change']
        tool_previous=sample['tool_id']
        distance=math.dist([last_tcp[k][3] for k in range(3)],[desired[k][3] for k in range(3)])*1000
        feed=cfg['rapid'] if sample['mode']=='G0' else min(12000,sample['feed_mm_min']*cfg['feed_scale'])
        cart_time=60.*distance/feed
        joint_time=max(abs(a-b) for a,b in zip(q,qnext))/cfg['joint_speed']
        duration=max(cart_time,joint_time)
        limit_peak=max(limit_peak,max(abs(a-b) for a,b in zip(q,qnext)))
        # Discrete joint interpolation for extra proxy screening. This is NOT a MoveL interpolation guarantee.
        subdivisions=max(1,math.ceil(max(abs(a-b) for a,b in zip(q,qnext))/cfg['scene']['max_step_rad']))
        for j in range(1,subdivisions+1):
            fraction=j/subdivisions
            qs=[a+(b-a)*fraction for a,b in zip(q,qnext)]
            checked=check_configuration(qs,cfg['model'],base,cfg['tool'],cfg['scene'])
            if checked['minimum_clearance_mm'] is not None:
                min_gap=min(min_gap,checked['minimum_clearance_mm'])
            contacts+=checked['state']=='CONTACT';margins+=checked['state']=='MARGIN'
        time_s+=duration;motion_time+=duration
        t_world,link_points=_fk_world(qnext,cfg['model'],tbase,tool)
        trajectory.append({'sample_index':i+1,'cam_segment':sample['cam_segment'],'operation':sample['operation'],
                           'mode':sample['mode'],'tool_id':sample['tool_id'],'feed_mm_min':round(feed,2),
                           'time_s':round(time_s,4),'joint_rad':[round(v,6) for v in qnext],
                           'tcp_world_m':[round(t_world[j][3],6) for j in range(3)],
                           'requested_world_m':[round(desired[j][3],6) for j in range(3)],
                           'cam_local_mm':[round(v,3) for v in sample['xyz_mm']],
                           'link_points_world_m':[[round(v,5) for v in p] for p in link_points],
                           'intermediate_proxy_samples':subdivisions,'corner':sample['boundary']})
        q=qnext;last_tcp=t_world
    # An empty fixture list MUST NOT be interpreted as a safe workcell.
    has_environment=bool(cfg['scene']['obstacles']) or cfg['scene']['floor_z_m'] is not None
    if missing:status='INCOMPLETE_IK'
    elif contacts:status='CONTACT_PROXY'
    elif margins:status='NEAR_PROXY'
    elif not has_environment:status='NO_FIXTURES_MODELED'
    else:status='SAMPLED_CLEAR_PROXY'
    return {'rail_offset_m':offset,'status':status,'completed':missing is None,
            'ik_targets_solved':len(trajectory),'ik_targets_required':len(samples),'failure':missing,
            'contact_proxy_samples':contacts,'margin_proxy_samples':margins,
            'minimum_proxy_clearance_mm':None if math.isinf(min_gap) else round(min_gap,3),
            'estimated_motion_s':round(motion_time,2),'tool_change_s':round(tool_change_time,2),
            'estimated_total_s':round(time_s,2) if missing is None else None,
            'tool_changes':changes,'maximum_joint_sample_change_rad':round(limit_peak,4),
            'trajectory':trajectory,'initial_proxy_state':initial['state'],'reference_base_frame':base,
            'exclusions':['No workpiece/cutter contact modeling','No process-force or payload constraints',
                          'Cartesian between sample points not guaranteed by joint interpolation']}


def study(request):
    cfg=_validated_request(request)
    samples=_samples(cfg['cam'],cfg['step'])
    results=[_simulate_placement(cfg,samples,shift) for shift in cfg['shifts']]
    # Never rank incomplete/colliding proxy results as usable; even a clear proxy is NOT certified.
    candidates=[r for r in results if r['status']=='SAMPLED_CLEAR_PROXY']
    fastest=min(candidates,key=lambda r:(r['estimated_total_s'],abs(r['rail_offset_m']))) if candidates else None
    fingerprint=hashlib.sha256(json.dumps(cfg['job'],sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()
    return {'schema_version':SCHEMA,'simulation_only':True,'hardware_output':False,
            'robot_program_generated':False,'safety_approved':False,
            'source_cam_job_sha256':fingerprint,'source_cad_sha256':cfg['cad_sha256'],
            'cad_source_hash_verified':False,'source_cam_schema':cfg['cam']['schema_version'],'toolpath_segments':len(cfg['cam']['toolpath']),
            'target_samples':len(samples),'cam_estimated_cycle_s':cfg['cam']['estimated_cycle_s'],
            'cam_tool_change_count':cfg['cam']['tool_changes'],
            'workpiece_frame':cfg['work'],'tcp_orientation_rpy_deg':cfg['tcp_rpy'],
            'model':cfg['model'],'robot_link_geometry':'DH chain with capsule collision proxies',
            'placements':results,'fastest_noncontact_proxy_offset_m':None if fastest is None else fastest['rail_offset_m'],
            'comparison_note':'Comparison excludes failed IK and proxy contacts; no positive result establishes a safe or feasible machining process.',
            'warnings':[DISCLAIMER,
              'CAM mm coordinates were mapped to a reviewed world workpiece frame; TCP orientation was held fixed.',
              'G0 and G1 both become research-only TCP position sequences. No NC G-code is executed.',
              'Motion time uses max(Cartesian distance/assumed speed, joint displacement/assumed speed), plus fixed tool change overhead.',
              'Rail offsets are alternative static robot placements; moving rail/gantry coordination is NOT included.',
              'If supplied, CAD hash is caller-provided and is NOT independently checked against STEP bytes by this study.',
              'The model screens interpolated joint configurations discretely; actual controller path and tool/fixture/workpiece geometry are not checked.',
              'Simulation results MUST NOT be exported to robot controllers or machines.']}


def demo():
    model='ur10e';q=[.52,-1.35,1.57,-.43,1.48,.28]
    fk=frames(q,model)['transform'];tcp=matrix_pose(fk)
    # Local 0,0,safe_z aligns with the demonstrator TCP. All geometry is small.
    work=[fk[i][3] for i in range(3)];work[2]-=.012
    job={'stock_mm':[180,120,20],'safe_z_mm':12,'rapid_mm_min':5000,
         'operations':[{'type':'drill','tool_id':4,'points_mm':[[25,25],[65,25]],'depth_mm':5,'feed_mm_min':180},
                       {'type':'contour','tool_id':2,'rect_mm':[28,20,62,35],'depth_mm':3,'stepdown_mm':3,'feed_mm_min':650}]}
    return {'cam_job':job,'robot':{'model':model,'start_joints_rad':q,'base_frame':copy.deepcopy(IDENTITY),
                                    'tool_frame':copy.deepcopy(IDENTITY)},
            'workpiece_frame':{'translation_m':work,'rpy_deg':[0.,0.,0.]},
            'tcp_orientation_rpy_deg':tcp['rpy_deg'],
            'rail_positions_m':[0.,.10,-.10],'sample_step_mm':30.,
            'robot_rapid_mm_min':6500.,'cutting_feed_scale':1.,
            'joint_speed_rad_s':1.1,'tool_change_s':14.,
            'collision_scene':{'obstacles':[],'self_collision':True,'floor_z_m':None},
            'review_confirmed':True}
