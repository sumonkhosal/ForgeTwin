"""ForgeTwin Robot Studio v0.30 -- deterministic *proxy-only* robot planning.

Includes dimensionally normalized Jacobian/SVD-like singularity indicators, an
independent joint stop/go timing study, and bounded bidirectional RRT-Connect
for MoveJ replacement. NO motion here is machine executable or safety validated.

MoveL orientation/straightness is never changed into a MoveJ detour implicitly.
Swept collision between samples, dynamics, geometry calibration, controller
blending, torque/payload and safety functions are NOT modeled.
"""
from __future__ import annotations

import copy
import math
import random

from .cobot_paths import LIMITS, _duration
from .studio import (_dh_jacobian, _number, _try_ik, _fk_world,
                                _ident, _inv, _matmul, pose_matrix, preview,
                                validate_station)
from .safety import check_configuration, validate_scene

SCHEMA = 'forgetwin-robot-planning-v030-1'
CHARACTERISTIC_LENGTH_M = .25


def _singular_values_6(mat):
    """Singular values of a small real 6x6 matrix via symmetric Jacobi rotations.

    Deterministic pure-Python implementation avoiding a new numpy runtime
    requirement. A=J^T J; Jacobi diagonalization; sqrt nonnegative eigenvalues.
    """
    n = 6
    a = [[sum(mat[k][i] * mat[k][j] for k in range(n)) for j in range(n)] for i in range(n)]
    for _ in range(120):
        p, q = max(((i, j) for i in range(n) for j in range(i+1, n)),
                   key=lambda ij: abs(a[ij[0]][ij[1]]))
        if abs(a[p][q]) < 1e-12:
            break
        tau = (a[q][q] - a[p][p]) / (2 * a[p][q])
        t = (1. if tau >= 0 else -1.) / (abs(tau) + math.sqrt(1 + tau*tau))
        c = 1 / math.sqrt(1 + t*t); s = t*c
        app, aqq, apq = a[p][p], a[q][q], a[p][q]
        a[p][p] = app - t*apq; a[q][q] = aqq + t*apq
        a[p][q] = a[q][p] = 0.
        for k in range(n):
            if k == p or k == q: continue
            akp, akq = a[k][p], a[k][q]
            a[k][p] = a[p][k] = c*akp - s*akq
            a[k][q] = a[q][k] = s*akp + c*akq
    return sorted((math.sqrt(max(0., a[i][i])) for i in range(n)), reverse=True)


def singularity_indicator(joints, model):
    jac = _dh_jacobian(joints, model)
    # Angular rows in rad/s, linear rows in m/s. Scale angular by a
    # documented characteristic length before forming dimensionless ratios.
    normalized = [[v if i < 3 else v*CHARACTERISTIC_LENGTH_M for v in row]
                  for i, row in enumerate(jac)]
    values = _singular_values_6(normalized)
    largest, smallest = values[0], values[-1]
    condition = float('inf') if smallest < 1e-9 else largest / smallest
    # An empirical *study flag* only, not a calibrated robot singularity bound.
    flag = condition >= 100. or smallest < 0.004
    return {'condition_number': None if not math.isfinite(condition) else round(condition, 2),
            'smallest_scaled_singular_value': round(smallest, 6),
            'largest_scaled_singular_value': round(largest, 6),
            'flag': 'NEAR_SINGULAR_PROXY' if flag else 'NO_FLAG_IN_SAMPLE',
            'characteristic_length_m': CHARACTERISTIC_LENGTH_M}


def _axis_profile(distance_rad, velocity_rad_s, accel_rad_s2):
    """Rest-to-rest triangular or trapezoidal axis profile, no jerk/blending."""
    d = abs(distance_rad)
    if d < 1e-12:
        return {'duration_s': 0., 'accel_s': 0., 'cruise_s': 0.,
                'peak_speed_rad_s': 0., 'type': 'STATIONARY'}
    threshold = velocity_rad_s * velocity_rad_s / accel_rad_s2
    if d <= threshold:
        accel_time = math.sqrt(d/accel_rad_s2)
        return {'duration_s': 2*accel_time, 'accel_s': accel_time,
                'cruise_s': 0., 'peak_speed_rad_s': accel_rad_s2*accel_time,
                'type': 'TRIANGULAR'}
    accel_time = velocity_rad_s / accel_rad_s2
    cruise = (d-threshold)/velocity_rad_s
    return {'duration_s': 2*accel_time+cruise, 'accel_s': accel_time,
            'cruise_s': cruise, 'peak_speed_rad_s': velocity_rad_s,
            'type': 'TRAPEZOIDAL'}


def analyse_diagnostics(request):
    """Sample joint Jacobians and contrast controller-agnostic timing assumptions.

    Results cover the generated path only. No 'safe' or controller claims.
    """
    if not isinstance(request, dict) or not isinstance(request.get('station'), dict):
        raise ValueError('Expected station')
    st = validate_station(request['station'])
    simulation = preview(st)
    stride = int(_number(request.get('stride', 3), 'stride', 1, 20))
    trajectory = simulation['trajectory']
    samples = list(range(0, len(trajectory), stride))
    if samples[-1] != len(trajectory)-1: samples.append(len(trajectory)-1)
    diagnostic = []
    for k in samples:
        point = trajectory[k]
        m = singularity_indicator(point['joints_rad'], st['model'])
        diagnostic.append({'sample_index': k, 'time_s': point['t_s'],
                           'instruction_index': point['instruction_index'], **m})
    flagged = [r for r in diagnostic if r['flag'] == 'NEAR_SINGULAR_PROXY']
    operation_rows = []
    stop_go_total = 0.
    for op in simulation['operations']:
        instruction = st['instructions'][op['index']]
        detail = {'index': op['index'], 'name': op['name'], 'type': op['type'],
                  'preview_duration_s': op['duration_s'], 'model': 'PREVIEW_HEURISTIC'}
        if op['type'] == 'MoveJ':
            entries = [p for p in trajectory if p['instruction_index'] == op['index']]
            earlier = [p for p in trajectory if p['instruction_index'] < op['index']]
            if entries and earlier:
                start, finish = earlier[-1]['joints_rad'], entries[-1]['joints_rad']
                axis = [_axis_profile(finish[i]-start[i], instruction['speed_rad_s'],
                                     st['acceleration_rad_s2']) for i in range(6)]
                detail['independent_axis_estimate_s'] = round(max(p['duration_s'] for p in axis), 4)
                detail['limiting_joint'] = max(range(6), key=lambda i: axis[i]['duration_s'])+1
                detail['limiting_profile'] = axis[detail['limiting_joint']-1]['type']
                detail['model'] = 'REST_TO_REST_AXIS_ESTIMATE'
        elif op['type'] == 'Wait':
            detail['model'] = 'PROGRAMMED_DWELL'
            detail['independent_axis_estimate_s'] = op['duration_s']
        else:
            detail['model'] = 'CARTESIAN_HEURISTIC_ONLY'
        stop_go_total += detail.get('independent_axis_estimate_s', op['duration_s'])
        operation_rows.append(detail)
    return {'schema_version': SCHEMA, 'origin': 'SIMULATED', 'hardware_output': False,
            'controller_validated': False, 'status': simulation['status'],
            'preview_errors': simulation['errors'], 'trajectory_count': len(trajectory),
            'sampled_jacobians': len(diagnostic), 'flagged_samples': len(flagged),
            'max_finite_condition_number': max((p['condition_number'] for p in diagnostic
                                                 if p['condition_number'] is not None), default=None),
            'diagnostics': diagnostic, 'operations': operation_rows,
            'time_comparison': {
                'original_preview_s': simulation['duration_s'],
                'independent_axis_stops_s': round(stop_go_total, 4),
                'warning': 'Independent axis estimates omit jerk, tool acceleration, blending, controller limits, payload and cycle overhead.'},
            'evidence_warning': 'Jacobian scaled with an assumed 0.25 m characteristic length. '
                                'Flag threshold is illustrative; finite trajectory samples only; '
                                'no safety or controller-level singularity certification.'}


def _qdist(a, b):
    return math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))


def _valid_q(q):
    return all(lo <= x <= hi and math.isfinite(x) for x, (lo, hi) in zip(q,LIMITS))


def _route_screen(path, st, scene, cap=6000):
    """Sample every edge at or below angular step; require strict CLEAR_PROXY."""
    tested = 0
    min_gap = float('inf')
    for j, (a, b) in enumerate(zip(path, path[1:])):
        increments = max(1, math.ceil(max(abs(x-y) for x,y in zip(a,b)) / scene['max_step_rad']))
        if tested + increments + 1 > cap:
            return {'clear': False, 'reason': 'SAMPLE_CAP', 'tested': tested}
        for k in range(0 if j == 0 else 1, increments+1):
            f = k/increments
            q = [x + f*(y-x) for x,y in zip(a,b)]
            if not _valid_q(q):
                return {'clear': False, 'reason': 'JOINT_LIMIT', 'tested': tested}
            result = check_configuration(q,st['model'],st['base_frame'],st['tool_frame'],scene)
            tested += 1
            if result['minimum_clearance_mm'] is not None:
                min_gap = min(min_gap,result['minimum_clearance_mm'])
            if result['state'] != 'CLEAR_PROXY':
                return {'clear': False, 'reason': result['state'], 'tested': tested}
    return {'clear': True, 'min_clearance_mm': None if not math.isfinite(min_gap)
            else round(min_gap, 3), 'tested': tested}


def _rrt_path(start, goal, st, scene, *, seed, max_iterations, step=.38):
    """Bounded bidirectional RRT-Connect in 6D joint space; proxy-only samples."""
    rng = random.Random(seed)
    starts = [{'q': start[:], 'parent': -1}]
    goals = [{'q': goal[:], 'parent': -1}]
    checked = 0

    def sample():
        p = rng.random()
        if p < .14: return (start if rng.random() < .5 else goal)[:]
        if p < .82:
            # Restrict most samples to the local neighborhood of the requested joint move.
            return [min(LIMITS[i][1],max(LIMITS[i][0],
                        rng.uniform(min(start[i],goal[i])-.95,max(start[i],goal[i])+.95))) for i in range(6)]
        return [rng.uniform(*LIMITS[i]) for i in range(6)]

    def nearest(tree, q):
        return min(range(len(tree)), key=lambda i:sum((x-y)**2 for x,y in zip(tree[i]['q'],q)))

    def extend(tree,q):
        nonlocal checked
        idx = nearest(tree,q)
        old = tree[idx]['q']
        dist = _qdist(old,q)
        if dist < 1e-8: return None
        fraction = min(1.,step/dist)
        candidate = [x + fraction*(y-x) for x,y in zip(old,q)]
        screened = _route_screen([old,candidate], st,scene,cap=600)
        checked += screened['tested']
        if not screened['clear']:return None
        tree.append({'q':candidate,'parent':idx})
        return len(tree)-1

    def root_to(tree,idx):
        seq = []
        while idx >= 0:
            seq.append(tree[idx]['q']);idx = tree[idx]['parent']
        seq.reverse();return seq

    for iteration in range(max_iterations):
        # Alternate which tree is extended to keep both connected components growing.
        forward = iteration%2 == 0
        primary = starts if forward else goals
        secondary = goals if forward else starts
        idx = extend(primary,sample())
        if idx is None:continue
        anchor = primary[idx]['q']
        for _ in range(34):
            other_idx = extend(secondary,anchor)
            if other_idx is None:break
            if _qdist(secondary[other_idx]['q'],anchor) < 1e-7:
                if forward:
                    return (root_to(primary,idx) + list(reversed(root_to(secondary,other_idx)))[1:],
                            iteration+1, checked)
                return (root_to(secondary,other_idx) + list(reversed(root_to(primary,idx)))[1:],
                        iteration+1, checked)
    return None,max_iterations,checked


def _shortcuts(path,st,scene):
    """Deterministic farthest-visible greedy shortcutting; keeps endpoints fixed."""
    if len(path) <= 2:return path
    out=[path[0]];i=0
    while i<len(path)-1:
        j=len(path)-1
        while j>i+1:
            if _route_screen([path[i],path[j]],st,scene,cap=800)['clear']:break
            j-=1
        i=j;out.append(path[i])
    return out


def _route_time(path,speed,accel):
    return sum(max(_axis_profile(b[i]-a[i],speed,accel)['duration_s'] for i in range(6))
               for a,b in zip(path,path[1:]))


def _choose_segment(st, index):
    op=st['instructions'][index]
    if op['type'] != 'MoveJ':
        raise ValueError('Alternative collision detours are supported ONLY for MoveJ, never MoveL')
    p = preview(st)
    # Need a valid motion preview at least through selected instruction.
    earlier = [sample for sample in p['trajectory'] if sample['instruction_index'] < index]
    selected = [sample for sample in p['trajectory'] if sample['instruction_index'] == index]
    if not earlier or not selected or not any(o['index']==index for o in p['operations']):
        raise ValueError('Selected MoveJ has no solved starting and ending joint states')
    return earlier[-1]['joints_rad'], selected[-1]['joints_rad'],p


def _planning_request(request):
    if not isinstance(request,dict) or not isinstance(request.get('station'),dict):
        raise ValueError('Expected station')
    st=validate_station(request['station'])
    index=request.get('instruction_index')
    if type(index) is not int or not 0<=index<len(st['instructions']):
        raise ValueError('Select a valid program instruction_index')
    if st['instructions'][index]['type']!='MoveJ':
        raise ValueError('Detours can only replace a joint-space MoveJ instruction')
    if 'target_joints_rad' not in st['instructions'][index]:
        raise ValueError('Detours require an explicit MoveJ joint-angle target; pose-target MoveJ needs separate branch review')
    return st,index,validate_scene(st.get('collision_scene'))


def plan_movej(request):
    st,index,scene = _planning_request(request)
    max_iterations = int(_number(request.get('iterations',240),'iterations',20,650))
    tries = int(_number(request.get('tries',2),'tries',1,3))
    seed = int(_number(request.get('seed',17),'seed',0,999999))
    start,goal,original=_choose_segment(st,index)
    start_check=_route_screen([start,start],st,scene)
    goal_check=_route_screen([goal,goal],st,scene)
    op=st['instructions'][index]
    direct=_route_screen([start,goal],st,scene)
    routes=[]
    if direct['clear']:
        routes.append({'id':'direct','waypoints_joints_rad':[start,goal],
                       'strategy':'DIRECT_MOVEJ','search_iterations':0,'screened_poses':direct['tested']})
    # Attempt detours only when a clearance violation was found. There is no
    # reason to replace a direct clear joint movement with a longer proposal.
    if not direct['clear'] and start_check['clear'] and goal_check['clear']:
        for k in range(tries):
            path,iterations,screened = _rrt_path(start,goal,st,scene,
                seed=seed+k*7919,max_iterations=max_iterations)
            if path is None:continue
            short=_shortcuts(path,st,scene)
            if len(short)>16:continue
            if all(_qdist(p,q)>1e-8 for p,q in zip(short,short[1:])):
                routes.append({'id':f'rrt-{k+1}','waypoints_joints_rad':short,
                               'strategy':'BOUNDED_RRT_CONNECT_SHORTCUT',
                               'search_iterations':iterations,'screened_poses':screened})
    for result in routes:
        path=result['waypoints_joints_rad']
        safety=_route_screen(path,st,scene)
        result.update({'status':'PROXY_CLEAR_SAMPLED' if safety['clear'] else 'REJECTED',
                       'minimum_clearance_mm':safety.get('min_clearance_mm'),
                       'final_screen_poses':safety['tested'],
                       'estimated_stop_go_s':round(_route_time(path,op['speed_rad_s'],st['acceleration_rad_s2']),4),
                       'joint_length_rad':round(sum(_qdist(a,b) for a,b in zip(path,path[1:])),5),
                       'additional_instructions':max(0,len(path)-2),
                       'can_commit':len(path)-2+len(st['instructions'])<=16})
        # Route content is a reference preview only; endpoint revalidates before commit.
        result['waypoints_joints_rad'] = [[round(x,7) for x in q] for q in path]
    routes.sort(key=lambda r:(r['estimated_stop_go_s'],r['joint_length_rad'],r['id']))
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'status': 'ENDPOINT_BLOCKED' if not(start_check['clear'] and goal_check['clear']) else
                      'CANDIDATES' if routes else 'NO_DETOUR_FOUND',
            'instruction_index':index,'instruction_name':op['name'],
            'original_status':original['status'], 'original_preview_duration_s':original['duration_s'],
            'start_proxy_status':'CLEAR_PROXY' if start_check['clear'] else start_check['reason'],
            'goal_proxy_status':'CLEAR_PROXY' if goal_check['clear'] else goal_check['reason'],
            'direct_proxy_status':'CLEAR_PROXY' if direct['clear'] else direct['reason'],
            'candidate_routes':routes,
            'search_budget':{'iterations_per_try':max_iterations,'tries':tries,'seed':seed},
            'evidence_warning':'Only bounded sampled 6D joint-space MoveJ proxy detours; no continuous collision proof, '
                               'Cartesian MoveL rerouting, OEM geometry, dynamics, timing certification, '
                               'real robot code or operational safety guarantee.'}


def commit_movej(request):
    """Validate client-proposed intermediate joints before making new station draft.

    Does not save, send robot commands, or bypass the 16 instruction cap.
    """
    st,index,scene=_planning_request(request)
    start,goal,_=_choose_segment(st,index)
    path=request.get('waypoints_joints_rad')
    if not isinstance(path,list) or not 2<=len(path)<=16:
        raise ValueError('Expected 2–16 joint-space waypoints including endpoints')
    points=[]
    for i,q in enumerate(path):
        if not isinstance(q,list) or len(q)!=6:
            raise ValueError(f'Joint waypoint {i} must have six values')
        q=[_number(x,f'waypoint {i}',-7.,7.) for x in q]
        if not _valid_q(q):raise ValueError('Joint waypoint outside demonstrator limits')
        points.append(q)
    if _qdist(points[0],start)>0.00005 or _qdist(points[-1],goal)>0.00005:
        raise ValueError('Proposed route changes original MoveJ endpoints')
    if len(st['instructions'])+len(points)-2>16:
        raise ValueError('Route exceeds station 16-operation limit')
    check=_route_screen(points,st,scene)
    if not check['clear']:
        raise ValueError('Rejected route: sampled proxy collision/margin, limit, or sample cap')
    op=st['instructions'][index]
    inserted=[]
    for k,q in enumerate(points[1:-1],1):
        inserted.append({'type':'MoveJ','name':f'Detour {k} / {op["name"]}'[:65],
                         'target_joints_rad':q,'speed_rad_s':op['speed_rad_s']})
    new = copy.deepcopy(st)
    new['instructions'][index:index] = inserted
    new=validate_station(new)
    result=preview(new)
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,
            'status':result['status'],'station':new,'preview_duration_s':result['duration_s'],
            'added_operations':len(inserted),'screened_poses':check['tested'],
            'minimum_clearance_mm':check.get('min_clearance_mm'),
            'warning':'Draft program only. Screen only covers the substituted segment. '
                      'Re-run complete-program collision analysis; no continuous safety guarantee.'}
