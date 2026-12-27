"""Deterministic scenario comparison for ForgeTwin's unverified educational 2.5D CAM.

Compare full, independently generated toolpaths, not nominal pass-count guesses.  Does not
recommend a tool, material cutting data, or a machine-ready machining strategy.
"""
from __future__ import annotations

import copy
import math
from .toolpath import TOOLMAP, _n
from .smart_planner import plan_and_preview

PATTERNS = ('raster', 'raster_y', 'offset', 'oneway_x')
# A small exhaustive sweep, deliberately not a black-box cutting-data optimizer.
PROFILES = {'reference': 1.0, 'slower_assumption': 0.75}
IDS = ('original',) + tuple(f'{pattern}_t{tool}_{pace}'
                            for pattern in PATTERNS for tool in (1, 2)
                            for pace in PROFILES)


def _request_for_variant(payload: dict, variant: str) -> dict:
    if not isinstance(payload, dict):
        raise ValueError('Strategy study requires a CAM request object')
    if variant not in IDS:
        raise ValueError('Unknown strategy ID')
    req = copy.deepcopy(payload)
    if variant == 'original':
        return req
    # Suffix is _reference or _slower_assumption, so parse from an explicit allowlist.
    parsed = next(((p, t, pr) for p in PATTERNS for t in (1, 2)
                   for pr in PROFILES if variant == f'{p}_t{t}_{pr}'), None)
    if parsed is None:
        raise ValueError('Invalid strategy configuration')
    pattern, tool_id, profile = parsed
    factor = PROFILES[profile]
    for feature in req.get('features', []):
        if not isinstance(feature, dict):
            continue
        kind = feature.get('type')
        if kind == 'pocket':
            feature['pattern'] = pattern
            feature['tool_id'] = tool_id
        elif kind == 'face':
            feature['tool_id'] = tool_id
        if kind in ('pocket', 'face'):
            base_feed = _n(feature.get('feed_mm_min', TOOLMAP[tool_id]['example_feed_mm_min']),
                           'reference feed', 20, 2500)
            feature['feed_mm_min'] = round(max(20, base_feed * factor), 3)
            current_rpm = feature.get('rpm')
            if current_rpm is None or current_rpm > TOOLMAP[tool_id]['max_rpm']:
                feature['rpm'] = min(5000, TOOLMAP[tool_id]['max_rpm'])
            # The current reference planner's stepover/stepdown remains unchanged.
    return req


def _timing_breakdown(result: dict) -> dict:
    rapid_s = cut_s = plunge_s = 0.0
    rapid_mm = cut_mm = 0.0
    for move in result['toolpath']:
        a, b = move['from_mm'], move['to_mm']
        length = math.dist(a, b)
        duration = length / move['feed_mm_min'] * 60
        if move['mode'] == 'G0':
            rapid_mm += length
            rapid_s += duration
        elif abs(a[0]-b[0]) < 1e-8 and abs(a[1]-b[1]) < 1e-8:
            plunge_s += duration
            cut_mm += length
        else:
            cut_s += duration
            cut_mm += length
    changes = result['tool_changes']
    fixed_change_s = changes * 8.0
    fixed_other_s = 10.0
    total = rapid_s + cut_s + plunge_s + fixed_change_s + fixed_other_s
    return {
        'cutting_s': round(cut_s, 3), 'plunge_s': round(plunge_s, 3),
        'rapid_s': round(rapid_s, 3), 'assumed_tool_change_s': round(fixed_change_s, 3),
        'assumed_misc_s': fixed_other_s, 'cutting_distance_mm': round(cut_mm, 3),
        'rapid_distance_mm': round(rapid_mm, 3),
        'total_recomputed_s': round(total, 3),
    }


def _scenario(payload, variant):
    req = _request_for_variant(payload, variant)
    preview = plan_and_preview(req)
    breakdown = _timing_breakdown(preview)
    if abs(breakdown['total_recomputed_s'] - preview['estimated_cycle_s']) > 0.015:
        raise ValueError('Timing reconciliation failed: scenario cannot be ranked')
    operations = preview['suggested_job']['operations']
    used = sorted({op['tool_id'] for op in operations})
    patterns = sorted({op.get('pattern', 'raster') for op in operations if op['type'] == 'pocket'})
    return req, preview, breakdown, used, patterns


def compare_strategies(payload: dict) -> dict:
    """Screen up to 17 explicitly defined cutter/path/feed combinations.

    Each candidate runs the same 2.5D planner with fixture exclusions and CAD-review gate.
    Candidates that cannot produce a valid reference path remain unavailable.
    """
    # Fail early on an invalid baseline or unreviewed CAD instead of hiding the error.
    baseline = _scenario(payload, 'original')
    base_time = baseline[1]['estimated_cycle_s']
    has_pockets = any(f.get('type') == 'pocket' for f in payload.get('features', []) if isinstance(f, dict))
    has_milling = any(f.get('type') in ('pocket', 'face') for f in payload.get('features', []) if isinstance(f, dict))
    variants = IDS if has_milling else ('original',)
    if has_milling and not has_pockets:
        variants = ('original', 'raster_t1_reference', 'raster_t2_reference',
                    'raster_t1_slower_assumption', 'raster_t2_slower_assumption')
    rows = []
    for variant in variants:
        try:
            req, result, parts, tools, patterns = baseline if variant == 'original' else _scenario(payload, variant)
            rows.append({'id': variant, 'available': True, 'cycle_s': result['estimated_cycle_s'],
                         'delta_vs_original_s': round(result['estimated_cycle_s'] - base_time, 2),
                         'timing_s': parts, 'tools': tools, 'pocket_patterns': patterns,
                         'operations': len(result['suggested_job']['operations']),
                         'tool_changes': result['tool_changes'], 'motion_segments': len(result['toolpath']),
                         'distance_mm': result['motion_distance_mm'],
                         'description': ('Current parameters' if variant == 'original' else
                                         'Illustrative alternative: '+variant.replace('_', ' '))})
        except (ValueError, TypeError, KeyError) as ex:
            rows.append({'id': variant, 'available': False, 'reason': str(ex)[:230]})
    best = min((r for r in rows if r['available']), key=lambda r: (r['cycle_s'], r['id']))
    return {'schema_version': 'forgetwin-cam-strategy-025', 'mode':'UNVERIFIED_COMPARATIVE_STUDY',
            'baseline_cycle_s': base_time, 'fastest_illustrative_id': best['id'],
            'fastest_illustrative_cycle_s': best['cycle_s'], 'candidates': rows,
            'machine_ready': False, 'requires_operator_review': True,
            'assumptions': [
                'All strategies use the same geometry, stock, setup and declared virtual keepouts; invalid ones are rejected.',
                'Every time is a reference distance/feed estimate plus 8 s per tool change and 10 s misc; no acceleration, dwell, tool wear, or actual CNC measurements.',
                'Tool diameters and illustrative feeds alter nominal travel time; surface finish, engagement, chips, holder and part reachability are NOT proven equivalent.',
                'Concentric, two-direction raster and one-way references are not engagement-controlled adaptive roughing.',
                'A fast estimate does NOT make a strategy safe or manufacturing-feasible; external CAM, fixturing and machinist approval remain mandatory.',
            ]}


def preview_variant(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError('Preview requires an object')
    variant = payload.get('variant_id')
    request = payload.get('request')
    if variant not in IDS:
        raise ValueError('Invalid strategy selection')
    req, result, parts, tools, patterns = _scenario(request, variant)
    result['strategy_study'] = {'schema_version': 'forgetwin-cam-strategy-025',
                                'variant_id': variant, 'timing_s': parts,
                                'machine_ready': False}
    result['scenario_features'] = req['features']
    return result
