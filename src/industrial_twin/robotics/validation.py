"""ForgeTwin v0.35 Robot Program Validation Studio.

Composes *existing* v0.28/v0.29/v0.30 simulated evidence. Nothing in this
module validates OEM envelopes, uninterrupted sweeps, controller programs,
workcell completeness, payload dynamics, or actual robot safety.
"""
from __future__ import annotations

import hashlib
import json
import math
from .studio import preview, validate_station
from .safety import analyse_program, validate_scene
from .planning import analyse_diagnostics
from .cobot_paths import LIMITS

SCHEMA = 'forgetwin-robot-program-validation-v035-1'
MAX_EVENTS = 160


def _event(kind, level, detail, instruction_index=None, time_s=None, **extra):
    return {'code': kind, 'severity': level, 'message': detail,
            'instruction_index': instruction_index, 'time_s': time_s, **extra}


def validate_program(request):
    """Conservatively audit a station using bounded *sampled* simulations.

    Validation is intentionally not controller or hardware approval. A scene
    with no fixtures or floor cannot be interpreted as collision-clear.
    """
    if not isinstance(request, dict) or not isinstance(request.get('station'), dict):
        raise ValueError('Expected station object')
    st = validate_station(request['station'])
    scene = validate_scene(st.get('collision_scene'))
    sim = preview(st)
    # Both components intentionally produce their own full traces, so the
    # delivered report is directly comparable to their public APIs.
    safety = analyse_program({'station': st})
    stride = request.get('diagnostic_stride', 3)
    if isinstance(stride, bool) or not isinstance(stride, int) or not 1 <= stride <= 20:
        raise ValueError('diagnostic_stride must be an integer from 1 to 20')
    diag = analyse_diagnostics({'station': st, 'stride': stride})

    events = []
    def record(*args, **kwargs):
        if len(events) < MAX_EVENTS:
            events.append(_event(*args, **kwargs))

    if not scene['obstacles']:
        record('SCENE_NO_FIXTURES', 'REVIEW',
               'No fixture/workpiece obstacles defined. Collision coverage is incomplete.')
    if scene['floor_z_m'] is None:
        record('SCENE_NO_FLOOR', 'REVIEW', 'Floor plane is disabled; floor contact is not checked.')
    if not scene['self_collision']:
        record('SELF_COLLISION_DISABLED', 'REVIEW', 'Robot self-collision screening is disabled.')
    record('PROXY_MODEL', 'REVIEW',
           'Collision geometry is approximate; link meshes are visual or bounded proxies, not validated OEM bodies.')

    for item in sim['errors']:
        record('INCOMPLETE_PROGRAM', 'ERROR', item['reason'], item.get('index'),
               **({'sample_index': item['sample']} if 'sample' in item else {}))

    for item in safety['events']:
        pair = item['pairs'][0] if item['pairs'] else None
        phrase = ((pair['source'] + ' ↔ ' + pair['target']) if pair else 'Robot proxy')
        record('PROXY_CONTACT' if item['state'] == 'CONTACT' else 'CLEARANCE_MARGIN',
               'ERROR' if item['state'] == 'CONTACT' else 'WARNING',
               f"{phrase}: modeled {item['minimum_clearance_mm']:.1f} mm clearance",
               item['instruction_index'], item['time_s'],
               clearance_mm=item['minimum_clearance_mm'], pair=pair)

    for item in diag['diagnostics']:
        if item['flag'] == 'NEAR_SINGULAR_PROXY':
            record('JACOBIAN_WARNING', 'WARNING',
                   'Sampled Jacobian is poorly conditioned under the model threshold.',
                   item['instruction_index'], item['time_s'],
                   condition_number=item['condition_number'])

    # Existing station validator rejects out-of-limit instruction targets.
    # Check the generated trajectory for numerical excursions as well.
    violations = 0
    min_joint_headroom_deg = math.inf
    for sample in sim['trajectory']:
        joints = sample['joints_rad']
        for axis, (q, (lo, hi)) in enumerate(zip(joints, LIMITS)):
            distance = min(q-lo, hi-q)
            min_joint_headroom_deg = min(min_joint_headroom_deg, math.degrees(distance))
            if distance < -1e-8:
                violations += 1
                if violations <= 8:
                    record('JOINT_LIMIT', 'ERROR', f'Joint {axis+1} outside reference study limits.',
                           sample['instruction_index'], sample['t_s'], joint=axis+1)
    if 0 <= min_joint_headroom_deg < 2:
        record('NEAR_JOINT_LIMIT', 'WARNING',
               f'Minimum modeled joint-limit headroom is {min_joint_headroom_deg:.2f}°.')

    incomplete = sim['status'] != 'PREVIEWED' or safety['status'] == 'INCOMPLETE'
    has_contact = safety['sampled_contact_poses'] > 0
    has_margin = safety['sampled_margin_poses'] > 0
    unmodeled_scene = not scene['obstacles'] or scene['floor_z_m'] is None
    blocking = incomplete or has_contact or violations > 0
    if blocking:
        status = 'ISSUES_FOUND'
    elif has_margin or diag['flagged_samples'] > 0:
        status = 'WARNINGS_FOUND'
    else:
        status = 'REVIEW_REQUIRED'

    per_instruction = []
    for idx, op in enumerate(st['instructions']):
        operation = next((x for x in sim['operations'] if x['index'] == idx), None)
        local = [e for e in events if e['instruction_index'] == idx]
        severity = ('ERROR' if any(e['severity'] == 'ERROR' for e in local) else
                    'WARNING' if any(e['severity'] == 'WARNING' for e in local) else
                    'NOT_EVALUATED' if operation is None else 'PROXY_REVIEW')
        per_instruction.append({'index': idx, 'name': op['name'], 'type': op['type'],
                                'status': severity, 'issue_count': len(local),
                                'start_s': operation['start_s'] if operation else None,
                                'end_s': operation['end_s'] if operation else None,
                                'duration_s': operation['duration_s'] if operation else None})

    digest = hashlib.sha256(json.dumps(st, sort_keys=True, ensure_ascii=True,
                                       separators=(',', ':')).encode()).hexdigest()
    counts = {name: sum(x['severity'] == name for x in events)
              for name in ('ERROR','WARNING','REVIEW')}
    return {'schema_version': SCHEMA, 'origin': 'SIMULATED', 'hardware_output': False,
            'controller_validated': False, 'physical_approval': False,
            'status': status, 'station_sha256': digest, 'robot_model': st['model'],
            'program_complete': not incomplete, 'scene_completeness':
                'INCOMPLETE' if unmodeled_scene else 'DECLARED_ONLY',
            'collision_geometry': ('SOURCE_BOUNDED_PROXY' if scene['link_geometry'] else
                                   'PER_LINK_PROXY' if scene['link_radii_m'] else 'UNIFORM_PROXY'),
            'summary': {'instructions': len(st['instructions']),
                        'previewed_instructions': len(sim['operations']),
                        'trajectory_samples': len(sim['trajectory']),
                        'collision_samples': safety['checked_poses'],
                        'contact_samples': safety['sampled_contact_poses'],
                        'margin_samples': safety['sampled_margin_poses'],
                        'singularity_samples': diag['flagged_samples'],
                        'min_clearance_mm': safety['minimum_clearance_mm'],
                        'min_joint_headroom_deg': (round(min_joint_headroom_deg, 3)
                                                    if math.isfinite(min_joint_headroom_deg) else None),
                        'reference_duration_s': sim['duration_s'],
                        'axis_stop_estimate_s': diag['time_comparison']['independent_axis_stops_s'],
                        'counts': counts},
            'instructions': per_instruction, 'events': events,
            'events_truncated': len(events) == MAX_EVENTS or safety['event_list_truncated'],
            'trajectory': sim['trajectory'],
            'operation_timing': diag['operations'],
            'unverified': ['Actual robot CAD and controller calibration',
                           'Continuous collision checking between sampled poses',
                           'Tools, cables, payload, dynamics and process forces',
                           'Workcell geometry and installation clearances',
                           'Controller timing and controller-specific robot programs',
                           'Safe retracts, operator safety and physical testing'],
            'notice': 'Reference simulation and review only. REVIEW_REQUIRED is not a pass; '
                      'even no reported contacts does not authorize robot motion.'}
