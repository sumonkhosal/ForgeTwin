"""v2.10 optional industrial-layout review, not a regulatory or collision certification.

Uses conservative world-aligned bounding boxes from the same universal geometry as
2D editing and 3D rendering. Review parameters are *user assumptions*, not standards.
Reviewed draft walk/vehicle corridors are not motion/throughput constraints in the DES.
"""
from copy import deepcopy
from hashlib import sha256
import json
import math
import re

DEFAULT = {'pedestrian_m': 0.9, 'vehicle_m': 2.4, 'service_m': 1.0,
           'wall_m': 0.6, 'zones': {}}
SIDES = ('north', 'east', 'south', 'west')
KINDS = ('pedestrian', 'forklift', 'agv', 'manual_cart')
PASSIVE = {'roof_panel', 'aisle_marker', 'camera', 'rfid', 'forklift'}
ID = re.compile(r'^[A-Za-z0-9_.-]{1,64}$')


def _need(ok, why):
    if not ok:
        raise ValueError('Layout review: ' + why)


def _finite(v, low=0, high=1000):
    return type(v) in (int, float) and math.isfinite(v) and low <= v <= high


def policy_validate(p, plant, value):
    _need(type(plant) is str and plant in {r['id'] for r in p['plants']}, 'unknown plant')
    _need(isinstance(value, dict) and set(value) == set(DEFAULT), 'invalid policy fields')
    limits = {'pedestrian_m': (0, 8), 'vehicle_m': (0, 15), 'service_m': (0, 8), 'wall_m': (0, 8)}
    for field, bounds in limits.items():
        _need(_finite(value[field], *bounds), field + ' must be finite metres')
    zones = value['zones']
    _need(isinstance(zones, dict) and len(zones) <= 250, 'invalid service zone register')
    assets = {a['id'] for a in p.get('geometry', {}).get(plant, {}).get('assets', [])}
    for aid, entry in zones.items():
        _need(aid in assets and isinstance(entry, dict) and set(entry) == {'side', 'depth_m'}
              and entry['side'] in SIDES and _finite(entry['depth_m'], 0.1, 8),
              'service side requires a mapped asset, world-axis side, and 0.1–8 m depth')
    return value


def geometry_stamp(p, plant):
    """A digest of layout inputs; altering a hall invalidates authored path review."""
    pl = next((x for x in p['plants'] if x['id'] == plant), None)
    _need(pl is not None, 'unknown plant')
    payload = {'plant': [pl['width'], pl['depth']],
               'assets': p.get('geometry', {}).get(plant, {}).get('assets', []),
               'bindings': p.get('geometry', {}).get(plant, {}).get('bindings', {}),
               'stations': [{k: s[k] for k in ('id', 'x', 'z', 'width', 'depth', 'height')}
                            for s in p['stations'] if s['plant'] == plant]}
    # JSON/JavaScript has one numeric type. Python 14.0 vs JavaScript 14 must
    # not invalidate a reviewed route on browser save/reload (v2.11 fix).
    # Older v2.10 digests based on uncanonicalized numbers can be flagged stale;
    # they must be explicitly reviewed again rather than silently trusted.
    def canonical(value):
        if type(value) is float and value.is_integer():return int(value)
        if isinstance(value,dict):return {k:canonical(v) for k,v in value.items()}
        if isinstance(value,list):return [canonical(v) for v in value]
        return value
    return sha256(json.dumps(canonical(payload), sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def validate_layout(p):
    policies = p.get('layout_policies', {})
    _need(isinstance(policies, dict) and len(policies) <= len(p['plants']), 'invalid policies')
    for plant, q in policies.items():
        policy_validate(p, plant, q)
    paths = p.get('layout_paths', [])
    _need(isinstance(paths, list) and len(paths) <= 100, 'maximum 100 reviewed paths')
    seen = set()
    plants = {pl['id']: pl for pl in p['plants']}
    for path in paths:
        _need(isinstance(path, dict) and set(path) == {
            'id', 'plant', 'kind', 'waypoints', 'width_m', 'grid_m', 'source_geometry_sha256', 'review_state'},
            'invalid reviewed path fields')
        rid = path['id']
        _need(isinstance(rid, str) and ID.fullmatch(rid) and rid not in seen, 'invalid/duplicate path ID')
        seen.add(rid)
        plant = plants.get(path['plant'])
        _need(plant is not None and path['kind'] in KINDS
              and path['review_state'] == 'user_reviewed_layout_only'
              and _finite(path['width_m'], 0.05, 10)
              and _finite(path['grid_m'], 0.25, 5)
              and isinstance(path['source_geometry_sha256'], str)
              and re.fullmatch('[0-9a-f]{64}', path['source_geometry_sha256']),
              'invalid path provenance, kind or width')
        pts = path['waypoints']
        _need(isinstance(pts, list) and 2 <= len(pts) <= 100
              and all(isinstance(pt, list) and len(pt) == 2 and
                      _finite(pt[0], -plant['width']/2, plant['width']/2) and
                      _finite(pt[1], -plant['depth']/2, plant['depth']/2) for pt in pts),
              'path points must be bounded in hall-centred metres')
        _need(any(math.dist(pts[i], pts[i+1]) > 1e-6 for i in range(len(pts)-1)),
              'path needs nonzero travel')
    # A visual-only, *recorded-assignment-gated* worker walk is tied to an
    # explicit pedestrian corridor. It never reserves labor or changes DES times.
    walks = p.get('worker_walk_visuals', {})
    _need(isinstance(walks, dict) and len(walks) <= 250, 'invalid worker movement visual registry')
    path_map = {r['id']: r for r in paths}
    roster_map = {w['id']: (pid, w) for pid, rows in p.get('worker_rosters', {}).items() for w in rows}
    stations = {s['id']: s for s in p['stations']}
    for wid, row in walks.items():
        _need(wid in roster_map and isinstance(row, dict) and
              set(row) == {'plant', 'station', 'path_id', 'duration_min'},
              'visual worker must be in a named roster; exact binding fields required')
        pid, worker = roster_map[wid]
        station = stations.get(row['station'])
        path = path_map.get(row['path_id'])
        _need(pid == row['plant'] and station is not None and station['plant'] == pid
              and ('*' in worker['skills'] or station['id'] in worker['skills']),
              'visual worker must be qualified for the station in the same plant')
        _need(path is not None and path['plant'] == pid and path['kind'] == 'pedestrian',
              'visual worker route must be a reviewed pedestrian corridor in the same plant')
        _need(_finite(row['duration_min'], 0.1, min(30, station['minutes'])),
              'visual movement duration must fit within the recorded operation')


def _boxes(p, plant):
    from .geometry import proxy
    pl = next(x for x in p['plants'] if x['id'] == plant)
    g = p.get('geometry', {}).get(plant, {'assets': [], 'bindings': {}})
    boxes = []
    mapped = set(g['bindings'])
    mapped.update(sid for sid, slots in p.get('machine_slots', {}).items()
                  if any(s.get('asset') for s in slots))
    for a in g['assets']:
        if a['type'] in PASSIVE or a['type'] in ('wall', 'fence'):
            # Wall/fence is kept as an *obstacle* for service access but excluded
            # from pairwise aisle reports, where adjacent wall pieces are noisy.
            role = 'boundary'
        else:
            role = 'equipment'
        if a['type'] in PASSIVE:
            continue
        b = proxy(a, pl['width'], pl['depth'])
        boxes.append({'id': a['id'], 'type': a['type'], 'role': role, **{k: b[k] for k in ('x', 'z', 'width', 'depth')}})
    for st in p['stations']:
        if st['plant'] == plant and st['id'] not in mapped:
            boxes.append({'id': 'operation:' + st['id'], 'type': 'station_proxy', 'role': 'equipment',
                          **{k: st[k] for k in ('x', 'z', 'width', 'depth')}})
    return boxes


def _overlap(a, b):
    return min(a['x']+a['width'], b['x']+b['width']) - max(a['x'], b['x']), \
           min(a['z']+a['depth'], b['z']+b['depth']) - max(a['z'], b['z'])


def service_rect(box, side, depth):
    if side == 'north':
        return {'x': box['x'], 'z': box['z']-depth, 'width': box['width'], 'depth': depth}
    if side == 'south':
        return {'x': box['x'], 'z': box['z']+box['depth'], 'width': box['width'], 'depth': depth}
    if side == 'west':
        return {'x': box['x']-depth, 'z': box['z'], 'width': depth, 'depth': box['depth']}
    return {'x': box['x']+box['width'], 'z': box['z'], 'width': depth, 'depth': box['depth']}


def audit(p, plant, proposed=None):
    from .project import validate
    validate(p)
    q = deepcopy(proposed if proposed is not None else p.get('layout_policies', {}).get(plant, DEFAULT))
    policy_validate(p, plant, q)
    pl = next(x for x in p['plants'] if x['id'] == plant)
    boxes = _boxes(p, plant)
    equipment = [b for b in boxes if b['role'] == 'equipment']
    rows, zones = [], []
    def issue(level, kind, a, b, value, required, note):
        rows.append({'severity': level, 'kind': kind, 'first': a, 'second': b,
                     'actual_m': round(value, 4), 'assumption_m': round(required, 4), 'advisory': note})
    for i, a in enumerate(boxes):
        if a['role'] != 'equipment':
            continue
        if q['wall_m']:
            margins = [a['x'], a['z'], pl['width']-a['x']-a['width'], pl['depth']-a['z']-a['depth']]
            clearance = min(margins)
            if clearance + 1e-6 < q['wall_m']:
                issue('review', 'perimeter', a['id'], 'hall boundary', clearance, q['wall_m'],
                      'Confirm wall-adjacent access; this may be intentional placement')
        for b in boxes[i+1:]:
            if b['role'] != 'equipment':
                continue
            overlap_x, overlap_z = _overlap(a, b)
            if overlap_x > 1e-6 and overlap_z > 1e-6:
                issue('conflict', 'bounding overlap', a['id'], b['id'], -min(overlap_x, overlap_z), 0,
                      'Axis-aligned equipment envelopes overlap; verify actual shapes')
            elif overlap_z > 1e-6 and overlap_x <= 0:
                gap = -overlap_x
                if gap < q['pedestrian_m']:
                    issue('review', 'potential passage X', a['id'], b['id'], gap, q['pedestrian_m'],
                          'Only relevant if a pedestrian passage is intended here')
                elif gap < q['vehicle_m']:
                    issue('info', 'potential vehicle passage X', a['id'], b['id'], gap, q['vehicle_m'],
                          'Only relevant if material vehicles must pass between these objects')
            elif overlap_x > 1e-6 and overlap_z <= 0:
                gap = -overlap_z
                if gap < q['pedestrian_m']:
                    issue('review', 'potential passage Z', a['id'], b['id'], gap, q['pedestrian_m'],
                          'Only relevant if a pedestrian passage is intended here')
                elif gap < q['vehicle_m']:
                    issue('info', 'potential vehicle passage Z', a['id'], b['id'], gap, q['vehicle_m'],
                          'Only relevant if material vehicles must pass between these objects')
    for aid, side_info in q['zones'].items():
        item = next(b for b in boxes if b['id'] == aid)
        rect = service_rect(item, side_info['side'], side_info['depth_m'])
        obstacles = sorted(b['id'] for b in boxes if b['id'] != aid and
                           _overlap(rect, b)[0] > 1e-6 and _overlap(rect, b)[1] > 1e-6)
        inside = rect['x'] >= 0 and rect['z'] >= 0 and rect['x']+rect['width'] <= pl['width'] and rect['z']+rect['depth'] <= pl['depth']
        entry = {'asset': aid, 'side': side_info['side'], 'depth_m': side_info['depth_m'],
                 'rect': {'x': round(rect['x']-pl['width']/2, 5), 'z': round(rect['z']-pl['depth']/2, 5),
                          'width': rect['width'], 'depth': rect['depth']},
                 'obstacles': obstacles, 'outside_hall': not inside,
                 'status': 'blocked' if obstacles or not inside else 'clear_within_declared_static_boxes'}
        zones.append(entry)
        if obstacles or not inside:
            issue('conflict', 'service side', aid, ', '.join(obstacles) or 'hall boundary', 0, side_info['depth_m'],
                  'Declared service rectangle intersects static envelope or hall perimeter')
    score = {'conflicts': sum(v['severity']=='conflict' for v in rows),
             'review': sum(v['severity']=='review' for v in rows),
             'info': sum(v['severity']=='info' for v in rows)}
    paths = [{'id': r['id'], 'kind': r['kind'], 'stale': r['source_geometry_sha256'] != geometry_stamp(p, plant)}
             for r in p.get('layout_paths', []) if r['plant'] == plant]
    return {'plant': plant, 'plant_name': pl['name'], 'boxes_checked': len(equipment),
            'policy': q, 'score': score, 'advisories': rows[:400], 'truncated': len(rows)>400,
            'zones': zones, 'paths': paths,
            'limits': ('Advisory AABB footprint geometry, world-axis service sides and user-entered widths. '
                       'Not a legal aisle assessment, fire/egress plan, ergonomic certification, '
                       'dynamic obstacle/vehicle-turning analysis or machine safeguarding validation. '
                       'Geometry edits can make stored routes stale; no DES capacity or travel time is changed.')}


def route_candidate(p, plant, kind, start, end, width_m=0.9, grid_m=0.5):
    from .geometry import native_route
    from .project import validate
    _need(kind in KINDS and _finite(width_m, .05, 15) and _finite(grid_m, .25, 5),
          'invalid route type, declared full width or grid')
    # native_route's `clearance` is radial around centreline, so half-width is used.
    # It is intentionally conservative and static, not a traffic or safety clearance.
    _need(width_m/2 <= 5, 'native route planner supports no more than 10 m full width')
    checked = validate(p)
    r = native_route(p, plant, start, end, width_m/2, grid_m, _validated=checked)
    _need(len(r['waypoints']) <= 100, 'route exceeds 100 saved waypoints; use a coarser grid')
    return {**r, 'kind': kind, 'width_m': width_m, 'source_geometry_sha256': geometry_stamp(p, plant),
            'review_state': 'candidate_only', 'policy': 'Explicitly user-reviewed path; advisory overlay only. Not autonomous dispatch or validated turning radius.'}
