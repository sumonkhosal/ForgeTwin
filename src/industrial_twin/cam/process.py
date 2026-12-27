"""ForgeTwin v0.26 comparative multi-tool process study (simulation only).

Every candidate regenerates a bounded CAM toolpath. Timing is an explicit
scenario model, NOT a real CNC controller forecast or an NC execution permit.
"""
from __future__ import annotations

import copy
import math
from .toolpath import TOOLMAP, _n
from .smart_planner import plan_and_preview

VARIANTS = ('original', 'single_small', 'single_big', 'two_tool_detail', 'two_tool_detail_slow', 'corner_rest', 'corner_rest_slow')
LABELS = {
    'original': 'Current reviewed setup',
    'single_small': 'Single Ø6 end mill',
    'single_big': 'Single Ø10 end mill',
    'two_tool_detail': 'Ø10 broad pass → Ø6 detail re-pass',
    'two_tool_detail_slow': 'Ø10 broad pass → Ø6 reduced-feed re-pass',
    'corner_rest': 'Ø10 broad pass → Ø6 modeled corner cleanup',
    'corner_rest_slow': 'Ø10 broad pass → Ø6 slower corner cleanup',
}


def _assumptions(source):
    if source is None:
        source = {}
    if not isinstance(source, dict):
        raise ValueError('Timing assumptions must be an object')
    allowed = {'tool_change_s', 'misc_s', 'spindle_start_s', 'accel_mm_s2', 'timing_mode'}
    if set(source) - allowed:
        raise ValueError('Unknown timing assumption')
    mode = source.get('timing_mode', 'ideal_distance')
    if mode not in ('ideal_distance', 'stop_go'):
        raise ValueError('timing_mode must be ideal_distance or stop_go')
    return {
        'timing_mode': mode,
        'tool_change_s': _n(source.get('tool_change_s', 8), 'tool change time', 0, 180),
        'misc_s': _n(source.get('misc_s', 10), 'miscellaneous time', 0, 600),
        'spindle_start_s': _n(source.get('spindle_start_s', 0), 'spindle start time', 0, 60),
        'accel_mm_s2': _n(source.get('accel_mm_s2', 2000), 'acceleration', 50, 10000),
    }


def _variant_request(request, variant):
    if not isinstance(request, dict):
        raise ValueError('Process study requires a Smart CAM request object')
    if variant not in VARIANTS:
        raise ValueError('Unknown process variant')
    req = copy.deepcopy(request)
    # Explicitly ignore a caller's staged selection for the reference variant.
    if variant == 'original':
        return req
    req.pop('pocket_stages', None)
    req.pop('detail_feed_pct', None)
    has_pocket = False
    for feature in req.get('features', []):
        if not isinstance(feature, dict):
            continue
        if feature.get('type') != 'pocket':
            continue
        has_pocket = True
        if variant in ('single_small', 'single_big'):
            tid = 1 if variant == 'single_small' else 2
            feature['tool_id'] = tid
            feature['feed_mm_min'] = TOOLMAP[tid]['example_feed_mm_min']
            feature['rpm'] = min(5000, TOOLMAP[tid]['max_rpm'])
    if not has_pocket:
        raise ValueError('Process alternatives require at least one pocket feature')
    if variant.startswith('two_tool_') or variant.startswith('corner_rest'):
        req['pocket_stages'] = 'rough_rest' if variant.startswith('corner_rest') else 'rough_detail'
        req['detail_feed_pct'] = 70 if variant.endswith('_slow') else 100
    return req


def _segment_s(length, feed_mm_min, acceleration):
    """1D triangular/trapezoidal stop-to-stop profile; NOT axis-resolved kinematics."""
    if length <= 1e-12:
        return 0.
    v = feed_mm_min / 60.
    d_acc = v*v / acceleration
    if length <= d_acc:
        return 2. * math.sqrt(length / acceleration)
    return length / v + v / acceleration


def _timing(preview, assumptions):
    model = _assumptions(assumptions)
    operations = preview['suggested_job']['operations']
    processes = preview['process_plan']
    if len(operations) != len(processes):
        raise ValueError('Process operation records do not align')
    rows = []
    for index, (op, info) in enumerate(zip(operations, processes), 1):
        rows.append({
            'operation': index, 'stage': info['stage'], 'kind': op['type'],
            'tool_id': op['tool_id'], 'tool_name': TOOLMAP[op['tool_id']]['name'],
            'tool_diameter_mm': TOOLMAP[op['tool_id']]['diameter_mm'],
            'rpm': op.get('rpm', min(5000, TOOLMAP[op['tool_id']]['max_rpm'])),
            'feed_mm_min': op.get('feed_mm_min', TOOLMAP[op['tool_id']]['example_feed_mm_min']),
            'source_features': info.get('source_features', []),
            'motion_count': 0, 'ideal_motion_s': 0., 'stop_go_motion_s': 0.,
            'rapid_s': 0., 'feed_s': 0., 'distance_mm': 0., 'fixed_s': 0.,
        })
    for move in preview['toolpath']:
        i = move['operation'] - 1
        if not 0 <= i < len(rows):
            raise ValueError('Toolpath operation index outside process plan')
        row = rows[i]
        length = math.dist(move['from_mm'], move['to_mm'])
        ideal = length * 60 / move['feed_mm_min']
        row['distance_mm'] += length
        row['motion_count'] += 1
        row['ideal_motion_s'] += ideal
        row['stop_go_motion_s'] += _segment_s(length, move['feed_mm_min'], model['accel_mm_s2'])
        row['rapid_s' if move['mode'] == 'G0' else 'feed_s'] += ideal
    prev_tool = None
    elapsed_ideal = elapsed_stop_go = 0.
    for row in rows:
        change = model['tool_change_s'] if prev_tool is not None and prev_tool != row['tool_id'] else 0.
        # Spindle start per operation is a declared upper-level assumption, not inferred M-code timing.
        row['fixed_s'] = change + model['spindle_start_s']
        row['tool_change_s'] = change
        row['start_ideal_s'] = elapsed_ideal
        row['start_stop_go_s'] = elapsed_stop_go
        row['ideal_total_s'] = row['ideal_motion_s'] + row['fixed_s']
        row['stop_go_total_s'] = row['stop_go_motion_s'] + row['fixed_s']
        elapsed_ideal += row['ideal_total_s']
        elapsed_stop_go += row['stop_go_total_s']
        prev_tool = row['tool_id']
    ideal_total = elapsed_ideal + model['misc_s']
    stop_total = elapsed_stop_go + model['misc_s']
    for row in rows:
        row['start_s'] = row['start_stop_go_s'] if model['timing_mode'] == 'stop_go' else row['start_ideal_s']
        row['duration_s'] = row['stop_go_total_s'] if model['timing_mode'] == 'stop_go' else row['ideal_total_s']
        for key, val in list(row.items()):
            if key.endswith('_s') or key == 'distance_mm':
                row[key] = round(val, 3)
    chosen = stop_total if model['timing_mode'] == 'stop_go' else ideal_total
    return {
        'assumptions': model,
        'nominal_legacy_s': preview['estimated_cycle_s'],
        'ideal_distance_s': round(ideal_total, 3),
        'stop_go_s': round(stop_total, 3),
        'modeled_total_s': round(chosen, 3),
        'acceleration_penalty_s': round(stop_total - ideal_total, 3),
        'operations': rows,
        'tool_changes': preview['tool_changes'],
        'unique_tools': sorted(set(op['tool_id'] for op in operations)),
        'motion_segments': len(preview['toolpath']),
    }


def _scenario(request, variant, assumptions):
    req = _variant_request(request, variant)
    result = plan_and_preview(req)
    timing = _timing(result, assumptions)
    return req, result, timing


def compare_processes(payload):
    if not isinstance(payload, dict):
        raise ValueError('Process comparison must be an object')
    request = payload.get('request')
    assumptions = _assumptions(payload.get('assumptions'))
    # A blocked or unreviewed original program invalidates the study as a whole.
    _, _, baseline_timing = _scenario(request, 'original', assumptions)
    baseline = baseline_timing['modeled_total_s']
    has_pocket = any(isinstance(f, dict) and f.get('type') == 'pocket'
                     for f in request.get('features', []))
    candidates = []
    for variant in VARIANTS if has_pocket else ('original',):
        try:
            req, result, time = _scenario(request, variant, assumptions)
            candidates.append({
                'id': variant, 'label': LABELS[variant], 'available': True,
                'modeled_cycle_s': time['modeled_total_s'],
                'ideal_distance_s': time['ideal_distance_s'],
                'stop_go_s': time['stop_go_s'],
                'delta_vs_baseline_s': round(time['modeled_total_s'] - baseline, 3),
                'tool_changes': time['tool_changes'],
                'unique_tools': time['unique_tools'],
                'operations': len(time['operations']),
                'motion_segments': time['motion_segments'],
                'stage_sequence': [o['stage'] for o in time['operations']],
                'rest_evidence': result.get('rest_evidence', []),
            })
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            candidates.append({'id': variant, 'label': LABELS[variant],
                               'available': False, 'reason': str(exc)[:230]})
    fastest = min((r for r in candidates if r['available']), key=lambda r: (r['modeled_cycle_s'], r['id']))
    return {
        'schema_version': 'forgetwin-cam-process-027',
        'mode': 'UNVERIFIED_COMPARATIVE_PROCESS_STUDY',
        'timing_assumptions': assumptions,
        'baseline_modeled_s': baseline,
        'fastest_illustrative_id': fastest['id'],
        'candidates': candidates,
        'machine_ready': False,
        'requires_operator_review': True,
        'warnings': [
            'Full-area two-tool detail remains a complete second pocket sweep, NOT verified finishing.',
            'Corner-rest alternatives use 2D swept-area subtraction only for rectangular pockets, Ø10 -> Ø6; they do NOT implement general rest milling.',
            'Cutters, feeds, stepover and machining order lack actual material/engagement/stock-equivalence validation.',
            'Stop-go timing assumes every move starts and ends at rest with one linear acceleration; it is not real machine kinematics.',
            'No controller, cutting force, tool wear, thermal load, holder geometry or actual tool-change durations are proven.',
            'No candidate may be run on a physical CNC; external CAM and machinist approval are required.',
        ],
    }


def preview_process(payload):
    if not isinstance(payload, dict):
        raise ValueError('Process preview must be an object')
    variant = payload.get('candidate_id')
    assumptions = _assumptions(payload.get('assumptions'))
    _, result, timing = _scenario(payload.get('request'), variant, assumptions)
    result['process_study'] = {
        'schema_version': 'forgetwin-cam-process-027',
        'candidate_id': variant, 'label': LABELS[variant],
        'timing': timing,
        'machine_ready': False, 'requires_operator_review': True,
        'detail_operation_is_rest_machining': False,
        'restricted_stock_scored_corner_cleanup': variant.startswith('corner_rest'),
    }
    return result
