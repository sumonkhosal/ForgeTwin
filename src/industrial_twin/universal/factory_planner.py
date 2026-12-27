"""General-purpose automatic factory planner & engineering-study engine for ForgeTwin 3.0.

Given any valid project (blank/custom from Requirements Composer, existing user drafts, or
network models), produces Multiplant-grade hall spacing, domain machinery models, articulated
robot/CNC workcells (including paint/weld/press/assembly/inspection cells), aisle-cleared
operational conveyors, reviewed pedestrian/AGV corridors, named walking/working staff rosters,
and unified engineering studies.
"""
from __future__ import annotations

from copy import deepcopy
from importlib import resources
import json
import math
import re

from industrial_twin.robotics import cobot_paths
from industrial_twin.core import live_solvers
from industrial_twin.robotics import studio as robot_studio_v028
from industrial_twin.cam.smart_planner import plan_and_preview as smart_cam_preview
from .assets import unpack
from .autolayout import propose as autolayout_propose
from .coordination import apply as apply_coord, preview as preview_coord
from .geometry import asset_footprint, capture, layout_report, proxy
from .handoffs import apply as apply_handoff, preview as preview_handoff
from .lab_evidence import apply as apply_lab, digest as lab_digest, prepare as prepare_lab
from .layout_audit import audit as layout_audit, geometry_stamp
from .material_visuals import model_ids as product_model_ids
from .ports import apply as apply_port, preview as preview_port
from .project import validate
from .sequence import apply as apply_seq, preview as preview_seq
from .workcell_motion import apply as apply_motion, preview as preview_motion

STATIC_DIR = resources.files('industrial_twin').joinpath('static')

_ROBOT_POSES = {
    'ur5e': ([0.46, -1.32, 1.52, -0.42, 1.46, 0.24], [0.58, -1.24, 1.44, -0.48, 1.54, 0.36]),
    'ur10e': ([0.52, -1.35, 1.57, -0.43, 1.48, 0.28], [0.64, -1.27, 1.49, -0.49, 1.55, 0.38]),
    'ur16e': ([0.42, -1.30, 1.48, -0.40, 1.44, 0.22], [0.54, -1.21, 1.40, -0.46, 1.52, 0.34]),
}

_NON_OBSTACLES = ('wall', 'column', 'roof_panel', 'fence', 'aisle_marker')
_FLUID_RE = re.compile(r'blend|mix|premix|syrup|water|carb|boil|cook|ferment|pasteur|vat', re.I)
_TERMINAL_PLANT_RE = re.compile(r'dealer|port|warehouse|distribution|terminal', re.I)


def make_robot_export(model: str, tag: str, *, collision_scene: dict | None = None) -> dict:
    """Build deterministic sampled 6-axis robot workcell JSON export using live kinematics + safety solvers."""
    model = model if model in _ROBOT_POSES else 'ur10e'
    qa, qb = _ROBOT_POSES[model]
    return live_solvers.solve_robot_kinematics(
        model=model,
        tag=tag,
        waypoint_joints=[qa, qb],
        collision_scene=collision_scene,
    )


def make_cam_export(stock_mm: list[float] | tuple[float, float, float] | None = None) -> dict:
    """Build dynamically solved CNC CAM housing coupon report from stock bounds."""
    return live_solvers.solve_cam_toolpath(stock_mm=stock_mm)


def cycle_safe_stage_order(stations: list[dict]) -> list[dict]:
    """Order stations along process flow, breaking rework/recirculation cycles deterministically."""
    if not stations:
        return []
    remain = {s['id']: s for s in stations}
    done = []
    while remain:
        deps = {
            sid: sum(1 for t in remain.values() if t['id'] != sid and t['output'] in s.get('inputs', {}))
            for sid, s in remain.items()
        }
        ready = [remain[sid] for sid, count in deps.items() if count == 0]
        if not ready:
            min_dep = min(deps.values())
            ready = [remain[sid] for sid, count in deps.items() if count == min_dep][:1]
        for s in ready:
            done.append(s)
            del remain[s['id']]
    return done


def _grid_stage_coords(n: int, w: float, d: float, gap_x: float, gap_z: float):
    """Return relative (dx, dz) offsets and (span_w, span_d) for parallel machine slots."""
    if n <= 4:
        cols, rows = 1, n
    else:
        cols = math.ceil(n / 4)
        rows = math.ceil(n / cols)
    pitch_x = w + gap_x
    pitch_z = d + gap_z
    span_w = (cols - 1) * pitch_x + w
    span_d = (rows - 1) * pitch_z + d
    pts = []
    for i in range(n):
        c = i // rows
        r = i % rows
        col_rows = min(rows, n - c * rows)
        dx = (c - (cols - 1) / 2.0) * pitch_x
        dz = (r - (col_rows - 1) / 2.0) * pitch_z
        pts.append((dx, dz))
    return pts, span_w, span_d


def _perimeter_walls(W: float, D: float, H: float = 6.2) -> list[dict]:
    """Build schematic hall perimeter shell with clear South doorway opening."""
    hw, hd = W / 2.0, D / 2.0
    door_w = min(6.0, max(3.6, W * 0.10))
    side_seg = max(4.0, (W - 1.6 - door_w) / 2.0)
    return [
        {'id': 'build-wall-north', 'type': 'wall', 'name': 'North wall', 'x': 0.0, 'z': round(-hd + 0.7, 3), 'yaw': 0.0, 'params': {'width': round(W - 1.6, 3), 'depth': 0.2, 'height': H}},
        {'id': 'build-wall-west', 'type': 'wall', 'name': 'West wall', 'x': round(-hw + 0.7, 3), 'z': 0.0, 'yaw': 0.0, 'params': {'width': 0.2, 'depth': round(D - 1.6, 3), 'height': H}},
        {'id': 'build-wall-east', 'type': 'wall', 'name': 'East wall', 'x': round(hw - 0.7, 3), 'z': 0.0, 'yaw': 0.0, 'params': {'width': 0.2, 'depth': round(D - 1.6, 3), 'height': H}},
        {'id': 'build-wall-south-w', 'type': 'wall', 'name': 'South wall west', 'x': round(-(door_w / 2 + side_seg / 2), 3), 'z': round(hd - 0.7, 3), 'yaw': 0.0, 'params': {'width': round(side_seg, 3), 'depth': 0.2, 'height': H}},
        {'id': 'build-wall-south-e', 'type': 'wall', 'name': 'South wall east', 'x': round(door_w / 2 + side_seg / 2, 3), 'z': round(hd - 0.7, 3), 'yaw': 0.0, 'params': {'width': round(side_seg, 3), 'depth': 0.2, 'height': H}},
    ]


def segment_hits_box(p0, p1, box, pad=0.15) -> bool:
    """Check whether a polyline segment intersects an axis-aligned padded machine/rack AABB."""
    minx, maxx = box['cx'] - box['w'] / 2 - pad, box['cx'] + box['w'] / 2 + pad
    minz, maxz = box['cz'] - box['d'] / 2 - pad, box['cz'] + box['d'] / 2 + pad
    steps = max(8, int(math.ceil(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) * 4)))
    for k in range(steps + 1):
        f = k / steps
        x = p0[0] + (p1[0] - p0[0]) * f
        z = p0[1] + (p1[1] - p0[1]) * f
        if minx < x < maxx and minz < z < maxz:
            return True
    return False


def route_clear(start, end, obstacles, safe_z_lanes, W: float, D: float) -> list[list[float]]:
    """Route orthogonally between two hall-centred points avoiding machine/rack obstacles."""
    pts_direct = [start, end] if abs(start[0] - end[0]) < 1e-3 or abs(start[1] - end[1]) < 1e-3 else [start, [end[0], start[1]], end]
    if not any(segment_hits_box(a, b, box, pad=0.12) for a, b in zip(pts_direct, pts_direct[1:]) for box in obstacles):
        return [[round(x, 3), round(z, 3)] for x, z in pts_direct]
    pts_alt = [start, [start[0], end[1]], end]
    if not any(segment_hits_box(a, b, box, pad=0.12) for a, b in zip(pts_alt, pts_alt[1:]) for box in obstacles):
        return [[round(x, 3), round(z, 3)] for x, z in pts_alt]
    mid_x = round((start[0] + end[0]) / 2.0, 3)
    candidates = [
        [start, [mid_x, start[1]], [mid_x, end[1]], end],
    ] + [[start, [start[0], sz], [end[0], sz], end] for sz in sorted(safe_z_lanes, key=lambda v: abs(v - (start[1] + end[1]) / 2))]
    for path in candidates:
        clean = [path[0]]
        for pt in path[1:]:
            if pt != clean[-1]:
                clean.append(pt)
        if all(abs(p[0]) <= W / 2 - 0.5 and abs(p[1]) <= D / 2 - 0.5 for p in clean):
            if not any(segment_hits_box(a, b, box, pad=0.05) for a, b in zip(clean, clean[1:]) for box in obstacles):
                return [[round(x, 3), round(z, 3)] for x, z in clean]
    return [[round(x, 3), round(z, 3)] for x, z in pts_direct]


def _plant_obstacles(project: dict, pid: str) -> list[dict]:
    out = []
    for a in project.get('geometry', {}).get(pid, {}).get('assets', []):
        if a['type'] in _NON_OBSTACLES:
            continue
        aw, ad = asset_footprint(a)
        out.append({'id': a['id'], 'cx': a['x'], 'cz': a['z'], 'w': aw, 'd': ad})
    return out


def apply_domain_meshes(project: dict) -> dict:
    """Upgrade generic station visuals to UAV, Automotive/CNC, or Beverage domain equipment."""
    p = deepcopy(project)
    text_sig = (p.get('name', '') + ' ' + ' '.join(s['name'] + ' ' + s['kind'] for s in p['stations'])).lower()
    is_uav = any(k in text_sig for k in ('uav', 'airframe', 'gimbal', 'avionics', 'flight'))
    is_bev = any(k in text_sig for k in ('pulseforge', 'beverage', 'carbonat', 'premix', 'syrup', 'canning', 'bottl'))

    cat = json.loads(STATIC_DIR.joinpath('universal_mesh_catalog_v150.json').read_text(encoding='utf-8'))
    uav_rules = [
        (r'autoclave|layup|cure|composite|airframe', ('legacy_composite_chamber', 4.4, 2.4, 2.3)),
        (r'pcb|avionics|solder|harness|electronic|board', ('legacy_electronics_station', 4.6, 2.4, 2.0)),
        (r'optic|gimbal|sensor|camera|lens', ('legacy_optical_station', 3.6, 2.4, 2.3)),
        (r'qa|inspect|calibrat|vision', ('legacy_visual_inspection', 3.4, 2.4, 2.2)),
        (r'integrat|final|rig|bench|assembl', ('legacy_integration_bench', 4.4, 2.8, 2.2)),
        (r'burn|environ|chamber|stress', ('legacy_environment_chamber', 4.2, 2.8, 2.5)),
        (r'flight|test|quality|retest|check', ('legacy_qa_cell', 4.0, 2.8, 2.6)),
        (r'pdi|pack|ship|dispatch|dealer', ('legacy_shipping_case', 3.2, 2.4, 2.0)),
    ]
    bev_rules = [
        (r'mix|blend|premix|syrup|water|tank|boil', 'beverage_tank'),
        (r'carb', 'beverage_carbonator'),
        (r'fill|can', 'beverage_filler'),
        (r'qc|inspect|test', 'beverage_inspection'),
        (r'pack|carton|pallet|case', 'beverage_packer'),
        (r'pdi|ship|dispatch|dealer', 'beverage_dispatch'),
    ]
    gen_rules = [
        (r'\bpaint\b|coat|ecoat', ('legacy_paint_booth', 4.4, 3.0, 2.8)),
        (r'\bweld\b|chassis|body|frame', ('legacy_weld', 4.2, 2.8, 2.4)),
        (r'\bpress\b|stamp', ('legacy_press', 4.4, 3.0, 3.2)),
        (r'\blathe\b|shaft|turn', ('legacy_lathe', 3.8, 2.4, 2.1)),
        (r'\bcnc\b|mill|machin|engine|gearbox', ('legacy_cnc', 4.2, 2.8, 2.5)),
        (r'\btest\b|dyno|qc|inspect', ('legacy_test', 3.8, 2.6, 2.4)),
        (r'pdi|ship|dispatch', ('legacy_shipping_case', 3.4, 2.4, 2.1)),
        (r'assembl|trim|fit', ('legacy_bench', 3.8, 2.4, 2.1)),
    ]

    pl_map = {pl['id']: pl for pl in p['plants']}
    generic_types = {'machine', 'station_box', 'packager', 'oven', 'press', 'mill', 'lathe', 'weld', 'paint', 'assemble', 'inspect'}
    for pid, g in p.get('geometry', {}).items():
        pl = pl_map[pid]
        by_id = {a['id']: a for a in g.get('assets', [])}
        for st in [s for s in p['stations'] if s['plant'] == pid]:
            hay = f"{st['id']} {st['name']} {st['kind']}"
            for sl in p.get('machine_slots', {}).get(st['id'], []) or ([{'asset': g.get('bindings', {}).get(st['id'])}] if st['id'] in g.get('bindings', {}) else []):
                a = by_id.get(sl.get('asset'))
                if not a:
                    continue
                if str(a.get('type', '')).startswith(('beverage_', 'cobot', 'robot_')):
                    continue
                if is_bev:
                    btype = next((k for pat, k in bev_rules if re.search(pat, hay, re.I)), None)
                    if btype and a['type'] in generic_types:
                        a['type'] = btype
                        a.pop('mesh', None)
                    continue
                # Preserve non-legacy imported user meshes; upgrade generic placeholders or UAV legacy car proxies.
                mesh_name = str(a.get('mesh', {}).get('name', '')).lower()
                if a['type'] == 'custom_mesh' and not is_uav and 'legacy' not in mesh_name and 'proxy' not in mesh_name:
                    continue
                if a['type'] not in generic_types and not (is_uav and a['type'] == 'custom_mesh'):
                    continue
                spec = next((v for pat, v in (uav_rules if is_uav else gen_rules) if re.search(pat, hay, re.I)), None)
                if not spec or spec[0] not in cat:
                    continue
                key, w, d, h = spec
                a['type'] = 'custom_mesh'
                a['params'] = {'width': float(w), 'depth': float(d), 'height': float(h)}
                a['mesh'] = deepcopy(cat[key]['mesh'])
            primary = by_id.get(g.get('bindings', {}).get(st['id'], ''))
            if primary:
                st.update(proxy(primary, pl['width'], pl['depth']))
    return p


def replan_halls(project: dict, *, stage_gap: float = 7.8, lane_gap_z: float = 5.8, min_width: float = 54.0, min_depth: float = 38.0) -> dict:
    """Re-layout every plant with Multiplant-grade stage spacing, clean parallel lanes, storage rows and perimeter shell."""
    p = deepcopy(project)
    for stale in ('spatial_routes', 'detailed_scene', 'layout_policies', 'layout_paths', 'worker_walk_visuals', 'workforce_travel', 'traffic_control', 'mixed_crossings'):
        p.pop(stale, None)

    for pid in [pl['id'] for pl in p['plants']]:
        pl = next(x for x in p['plants'] if x['id'] == pid)
        g = p.get('geometry', {}).get(pid)
        if not g:
            continue
        stations = cycle_safe_stage_order([s for s in p['stations'] if s['plant'] == pid])
        kept = [a for a in g.get('assets', []) if a['type'] not in ('wall', 'column', 'roof_panel', 'fence')]
        by_id = {a['id']: a for a in kept}

        stage_blocks = []
        max_bank_d = 0.0
        for st in stations:
            slots = [by_id[s['asset']] for s in p.get('machine_slots', {}).get(st['id'], []) if s.get('asset') in by_id]
            if not slots and st['id'] in g.get('bindings', {}) and g['bindings'][st['id']] in by_id:
                slots = [by_id[g['bindings'][st['id']]]]
            if not slots:
                continue
            mw = max(asset_footprint(a)[0] for a in slots)
            md = max(asset_footprint(a)[1] for a in slots)
            pts, span_w, span_d = _grid_stage_coords(len(slots), mw, md, gap_x=4.0, gap_z=lane_gap_z)
            max_bank_d = max(max_bank_d, span_d)
            stage_blocks.append((st, slots, pts, span_w, span_d))

        total_bank_w = sum(b[3] for b in stage_blocks) + stage_gap * max(0, len(stage_blocks) - 1)

        plant_bufs = [b for b in p['buffers'] if b['plant'] == pid]
        out_bufs = {s['output'] for s in stations}
        store_assets = []
        seen_store = set()
        for b in plant_bufs:
            acc = p.get('buffer_access', {}).get(b['id'])
            aid = acc['asset'] if isinstance(acc, dict) else None
            a = by_id.get(aid)
            if a and a['id'] not in seen_store and a['type'] == 'storage_zone':
                seen_store.add(a['id'])
                a['params'] = {'width': 2.8, 'depth': 1.9, 'height': 2.4}
                store_assets.append((b['id'], a, b['id'] in out_bufs))
        for a in kept:
            if a['type'] == 'storage_zone' and a['id'] not in seen_store:
                seen_store.add(a['id'])
                a['params'] = {'width': 2.8, 'depth': 1.9, 'height': 2.4}
                store_assets.append((a['id'], a, True))

        north_stores = [item for item in store_assets if not item[2]]
        south_stores = [item for item in store_assets if item[2]]
        if not north_stores and len(south_stores) > 2:
            half = len(south_stores) // 2
            north_stores, south_stores = south_stores[:half], south_stores[half:]

        store_pitch_x = 4.6
        max_store_row_w = max(
            len(north_stores) * store_pitch_x - 1.8 if north_stores else 0,
            len(south_stores) * store_pitch_x - 1.8 if south_stores else 0,
        )

        # Size halls generously for Multiplant stage separation, clear north pedestrian aisles and south docks.
        W = max(float(pl.get('width', 40)), float(min_width if stage_blocks else 46.0), math.ceil((max(total_bank_w, max_store_row_w) + 20.0) / 2.0) * 2.0)
        south_extra = 9.0 if south_stores else 6.0
        north_extra = 9.0 if north_stores else 6.0
        D = max(float(pl.get('depth', 30)), float(min_depth), math.ceil((max_bank_d + north_extra + south_extra + 10.5) / 2.0) * 2.0)
        pl['width'], pl['depth'] = float(W), float(D)

        cursor_x = -total_bank_w / 2.0
        stage_cx = {}
        for st, slots, pts, span_w, _ in stage_blocks:
            cx = cursor_x + span_w / 2.0
            stage_cx[st['id']] = cx
            for a, (dx, dz) in zip(slots, pts):
                a['x'] = round(cx + dx, 3)
                a['z'] = round(dz, 3)
                a['yaw'] = 0.0
            cursor_x += span_w + stage_gap

        in_cx = {}
        out_cx = {}
        for st in stations:
            if st['id'] not in stage_cx:
                continue
            sx = stage_cx[st['id']]
            out_cx.setdefault(st['output'], []).append(sx)
            for ib in st.get('inputs', {}):
                in_cx.setdefault(ib, []).append(sx)

        def _spread_dock_row(items, target_map, row_z):
            if not items:
                return
            enriched = []
            for bid, a, is_out in items:
                pts_x = target_map.get(bid)
                tx = sum(pts_x) / len(pts_x) if pts_x else 0.0
                enriched.append((tx, bid, a))
            enriched.sort(key=lambda r: (r[0], r[1]))
            limit_x = max(2.0, W / 2.0 - 4.0)
            xs = [max(-limit_x, min(limit_x, r[0])) for r in enriched]
            for i in range(1, len(xs)):
                if xs[i] - xs[i - 1] < store_pitch_x:
                    xs[i] = xs[i - 1] + store_pitch_x
            if xs and xs[-1] > limit_x:
                shift = xs[-1] - limit_x
                xs = [v - shift for v in xs]
                for i in range(len(xs) - 2, -1, -1):
                    if xs[i + 1] - xs[i] < store_pitch_x:
                        xs[i] = xs[i + 1] - store_pitch_x
            for (_, _, a), xval in zip(enriched, xs):
                a['x'] = round(max(-limit_x, min(limit_x, xval)), 3)
                a['z'] = row_z
                a['yaw'] = 0.0

        north_z = round(-D / 2 + 3.8, 3)
        south_z = round(D / 2 - 3.8, 3)
        _spread_dock_row(north_stores, in_cx, north_z)
        _spread_dock_row(south_stores, out_cx, south_z)

        final_assets = kept + _perimeter_walls(W, D)
        updated = capture(p, pid, final_assets, g.get('bindings', {}))
        p.clear()
        p.update(updated)
    return p


def infer_robot_specs(project: dict) -> list[tuple[str, dict]]:
    """Select domain-appropriate robot and CNC workcells for any user-defined network."""
    pl_names = {pl['id']: pl['name'] for pl in project['plants']}
    specs = []
    # Put any CNC first if present, followed by paint, weld, press, assembly/inspection/packaging robots.
    for st in project['stations']:
        pid = st['plant']
        pname = pl_names.get(pid, '')
        if _TERMINAL_PLANT_RE.search(f'{pid} {pname}'):
            continue
        if not project.get('machine_slots', {}).get(st['id']):
            continue
        kind = st['kind'].strip().lower()
        hay = f"{st['id']} {st['name']} {kind}"
        if kind == 'paint':
            specs.append((st['id'], {'kind': 'robot', 'model': 'ur10e', 'sequence': False}))
        elif kind == 'weld':
            specs.append((st['id'], {'kind': 'robot', 'model': 'ur16e', 'sequence': False}))
        elif kind == 'press':
            specs.append((st['id'], {'kind': 'robot', 'model': 'ur16e', 'sequence': False}))
        elif kind == 'cnc':
            specs.append((st['id'], {'kind': 'cnc', 'sequence': False}))
        elif kind in ('robot', 'robot_heavy', 'lift', 'smt_placer', 'packaging_cell'):
            model = 'ur16e' if kind in ('robot_heavy', 'lift') else ('ur5e' if kind == 'smt_placer' else 'ur10e')
            specs.append((st['id'], {'kind': 'robot', 'model': model, 'sequence': False}))
        elif re.search(r'qc|qa|inspect|test|pack|carton|can|dress|cut|lathe|gear|transaxle|integrat|assembl|form|finish|glaze|mill|drill|stamping', hay, re.I):
            if _FLUID_RE.search(hay) or re.search(r'oven|cure', hay, re.I) or (st.get('workers', 0) == 0 and kind == 'oven'):
                continue
            model = 'ur5e' if re.search(r'qc|qa|inspect|test|optic|pcb|smt', hay, re.I) else ('ur16e' if re.search(r'pack|pallet|carton|heavy', hay, re.I) else 'ur10e')
            specs.append((st['id'], {'kind': 'robot', 'model': model, 'sequence': False}))

    # Put CNC (if present) or primary assembly/inspection robot first so tests & auto-focus land on it, enable sequence on 1 workcell max.
    specs.sort(key=lambda item: (0 if item[1]['kind'] == 'cnc' else 1))
    if specs:
        specs[0][1]['sequence'] = True
    return specs


def attach_workcells(project: dict, robot_specs: list[tuple[str, dict]] | None = None, *, preserve_cnc_evidence: bool = True) -> dict:
    """Attach source-bound robot/CNC evidence, motion overlays, handoffs and non-overlapping external staging ports."""
    p = deepcopy(project)
    saved_cnc_ev = deepcopy(p.get('lab_evidence', {})) if preserve_cnc_evidence else {}
    saved_cnc_wm = deepcopy(p.get('workcell_motion', {})) if preserve_cnc_evidence else {}
    for k in ('lab_evidence', 'workcell_motion', 'workcell_handoffs', 'workcell_ports', 'workcell_coordination', 'workcell_sequences'):
        p.pop(k, None)

    specs = robot_specs if robot_specs is not None else infer_robot_specs(p)
    sts = {s['id']: s for s in p['stations']}
    pl_map = {pl['id']: pl for pl in p['plants']}
    cam_cache = None

    for sid, spec in specs:
        if sid not in sts or not p.get('machine_slots', {}).get(sid):
            continue
        st = sts[sid]
        pid = st['plant']
        pl = pl_map[pid]
        aid = p['machine_slots'][sid][0]['asset']
        asset = next((a for a in p['geometry'][pid]['assets'] if a['id'] == aid), None)
        if not asset:
            continue
        w, d = asset_footprint(asset)

        if spec['kind'] == 'cnc':
            if sid in saved_cnc_ev and sid in saved_cnc_wm and saved_cnc_ev[sid].get('asset') == aid and saved_cnc_ev[sid]['kind'] == 'cam':
                ev = deepcopy(saved_cnc_ev[sid])
                ev['evidence_sha256'] = lab_digest({k: v for k, v in ev.items() if k != 'evidence_sha256'})
                wm = deepcopy(saved_cnc_wm[sid])
                wm['lab_evidence_sha256'] = ev['evidence_sha256']
                wm['review_sha256'] = lab_digest({k: v for k, v in wm.items() if k != 'review_sha256'})
                p.setdefault('lab_evidence', {})[sid] = ev
                p.setdefault('workcell_motion', {})[sid] = wm
            else:
                if cam_cache is None:
                    cam_cache = make_cam_export()
                cand = prepare_lab(
                    p, sid, 0, f'{sid}_cam_coupon_v013.json', cam_cache, f'{sid}-CAM-R01',
                    program_id=f'{sid}-PROG', machine_id=aid, fixture_id=f'{sid}-FIX',
                )['candidate']
                p = apply_lab(p, cand, acknowledge_mismatch=True)
                p = apply_motion(p, preview_motion(p, sid, report=cam_cache)['candidate'])
            mode = 'cnc_attended'
        else:
            model = spec.get('model', 'ur10e')
            rep = make_robot_export(model, sid)
            cand = prepare_lab(p, sid, 0, f'{sid}_{model}_workcell_v030.json', rep, f'{model.upper()}-CELL-R01')['candidate']
            p = apply_lab(p, cand, acknowledge_mismatch=True)
            p = apply_motion(p, preview_motion(p, sid)['candidate'])
            mode = 'robot_assisted'

        # Avoid starving fast or high-concurrency multi-bay banks with a single blocking apron lock unless requested.
        if (st['minutes'] >= 10 and st['positions'] <= 3) or spec.get('force_handoff'):
            h_cand = preview_handoff(
                p, sid, mode, 1, 1,
                f'Planned {mode} 1-min load and 1-min unload cycle on dedicated front staging apron.',
            )['candidate']
            p = apply_handoff(p, h_cand)

            apron_z = round(max(-pl['depth'] / 2 + 1.2, min(pl['depth'] / 2 - 1.2, asset['z'] + d / 2 + 0.75)), 3)
            pick_x = round(max(-pl['width'] / 2 + 1.2, min(pl['width'] / 2 - 2.6, asset['x'] - 0.95)), 3)
            drop_x = round(min(pl['width'] / 2 - 1.2, pick_x + 1.90), 3)
            p_cand = preview_port(
                p, sid, [pick_x, apron_z], [drop_x, apron_z], f'{pid}-{sid}-apron',
                'External machine-front pickup and dropoff staging pads outside machine footprint.',
            )['candidate']
            p = apply_port(p, p_cand)

            c_cand = preview_coord(p, sid, 'Serialized shared front-apron load and unload window (DES planning assumption).')['candidate']
            p = apply_coord(p, c_cand)

            if spec.get('sequence'):
                s_cand = preview_seq(p, sid, 1, 1, 'Virtual 1-min fixture confirmation and 1-min release check inside planned workcell.')['candidate']
                p = apply_seq(p, s_cand)
    return p


def add_conveyor_link(project: dict, sid: str, tid: str, bid: str, belt_id: str, *, interval_min: int = 4, batch_units: int = 2, capacity_units: int = 16) -> dict:
    """Wire a single intra-plant sequential stage link through an obstacle-cleared operational conveyor belt."""
    p = deepcopy(project)
    if len(p.get('conveyor_lines', [])) >= 12:
        return p
    sts = {s['id']: s for s in p['stations']}
    if sid not in sts or tid not in sts:
        return p
    s, t = sts[sid], sts[tid]
    if bid not in t['inputs'] or s['plant'] != t['plant']:
        return p
    pid = s['plant']
    pl = next(x for x in p['plants'] if x['id'] == pid)
    source = next((b for b in p['buffers'] if b['id'] == bid), None)
    if not source:
        return p

    target = deepcopy(source)
    target['id'] = bid + '-belt'
    if any(b['id'] == target['id'] for b in p['buffers']):
        return p
    target['initial'] = 0
    target['capacity'] = max(target['capacity'], 120)
    p['buffers'].append(target)
    t['inputs'][target['id']] = t['inputs'].pop(bid)

    g = p['geometry'][pid]
    assets = g['assets']
    by_id = {a['id']: a for a in assets}
    s_slots = p.get('machine_slots', {}).get(sid, [])
    t_slots = p.get('machine_slots', {}).get(tid, [])
    if not s_slots or not t_slots:
        return p
    s_asset = by_id[s_slots[0]['asset']]
    t_asset = by_id[t_slots[0]['asset']]
    sw, sd = asset_footprint(s_asset)
    tw, td = asset_footprint(t_asset)

    south_stores = [a for a in assets if a['type'] == 'storage_zone' and a['z'] > 0]
    new_x = (max((a['x'] for a in south_stores), default=-4.0) + 4.4) if south_stores else 0.0
    if abs(new_x) > pl['width'] / 2 - 4.0:
        north_stores = [a for a in assets if a['type'] == 'storage_zone' and a['z'] < 0]
        new_x = max((a['x'] for a in north_stores), default=-4.0) + 4.4
        new_z = round(-pl['depth'] / 2 + 3.8, 3)
    else:
        new_z = round(pl['depth'] / 2 - 3.8, 3)
    belt_asset_id = f'auto-buffer-{target["id"]}'
    assets.append({
        'id': belt_asset_id, 'type': 'storage_zone',
        'name': f'Belt transfer staging ({target["id"]})',
        'x': round(new_x, 3), 'z': new_z, 'yaw': 0.0,
        'params': {'width': 2.2, 'depth': 1.6, 'height': 1.8},
    })
    p.setdefault('buffer_access', {})[target['id']] = {'asset': belt_asset_id, 'x': 0, 'z': 1.1}
    p = capture(p, pid, assets, g.get('bindings', {}))

    obstacles = _plant_obstacles(p, pid)
    dx = t_asset['x'] - s_asset['x']
    dz = t_asset['z'] - s_asset['z']
    if abs(dx) >= abs(dz):
        sgn = 1 if dx >= 0 else -1
        p_start = [round(s_asset['x'] + sgn * (sw / 2 + 0.45), 3), round(s_asset['z'], 3)]
        p_end = [round(t_asset['x'] - sgn * (tw / 2 + 0.45), 3), round(t_asset['z'], 3)]
    else:
        sgn = 1 if dz >= 0 else -1
        p_start = [round(s_asset['x'], 3), round(s_asset['z'] + sgn * (sd / 2 + 0.45), 3)]
        p_end = [round(t_asset['x'], 3), round(t_asset['z'] - sgn * (td / 2 + 0.45), 3)]

    hd = pl['depth'] / 2.0
    lane_candidates = [round(-hd + 6.0, 2), round(-hd + 8.0, 2), -6.5, 0.0, 6.5, round(hd - 8.0, 2), round(hd - 6.0, 2)]
    waypoints = route_clear(p_start, p_end, obstacles, lane_candidates, pl['width'], pl['depth'])
    p.setdefault('conveyor_lines', []).append({
        'id': belt_id, 'plant': pid, 'source': bid, 'destination': target['id'],
        'waypoints': waypoints, 'speed_m_min': 9.0,
        'load_min': 1, 'unload_min': 1,
        'capacity_units': capacity_units, 'batch_units': batch_units, 'interval_min': interval_min,
        'assumption': 'Planned aisle-cleared conveyor transfer between sequential process stages (assumed belt speed/capacity).',
    })
    return p


def infer_and_wire_conveyors(project: dict, belt_specs: list[tuple[str, str, str, str]] | None = None, *, skip_fluid: bool = True) -> dict:
    """Connect intra-plant sequential stages using unobstructed operational conveyor lines."""
    p = deepcopy(project)
    if p.get('conveyor_lines') and belt_specs is None:
        return p

    if belt_specs is None:
        links = []
        for pl in p['plants']:
            pid = pl['id']
            sts = cycle_safe_stage_order([s for s in p['stations'] if s['plant'] == pid])
            by_out = {s['output']: s for s in sts if not (skip_fluid and _FLUID_RE.search(s['id'] + ' ' + s['name'] + ' ' + s['kind']))}
            seen_pairs = set()
            for t in sts:
                for bid in list(t.get('inputs', {})):
                    s = by_out.get(bid)
                    if not s or s['id'] == t['id']:
                        continue
                    pair = (s['id'], t['id'], bid)
                    if pair in seen_pairs:
                        continue
                    # Avoid creating conveyors back into rework/retest loops.
                    if re.search(r'rework|scrap', s['id'] + ' ' + s['name'] + ' ' + t['id'] + ' ' + t['name'], re.I):
                        continue
                    seen_pairs.add(pair)
                    links.append((s['id'], t['id'], bid, f'BELT_{s["id"]}_{t["id"]}'))
        belt_specs = links[:12]

    belt_specs = list(belt_specs)[:12]
    n_belts = max(1, len(belt_specs))
    total_min = max(1440, int(p.get('days', 21)) * 1440)
    # Keep total simulation belt polling reviews <= ~90,000 events across the whole horizon.
    adaptive_interval = max(3, min(10, math.ceil((n_belts * total_min) / 85000)))
    for sid, tid, bid, belt_id in belt_specs:
        p = add_conveyor_link(p, sid, tid, bid, belt_id, interval_min=adaptive_interval, batch_units=2, capacity_units=16)
    return p


def wire_workforce_and_aisles(project: dict, *, extra_agv_routes: list[dict] | None = None, include_agv: bool = False) -> dict:
    """Build obstacle-free pedestrian corridors, named worker rosters, workforce_travel and visual walking routes."""
    p = deepcopy(project)
    for key in ('layout_policies', 'layout_paths', 'worker_walk_visuals', 'workforce_travel', 'traffic_control', 'mixed_crossings'):
        p.pop(key, None)

    layout_policies = {}
    layout_paths = []
    rosters = {}
    workforce_travel = {}
    worker_walk_visuals = {}

    for pl in p['plants']:
        pid = pl['id']
        W, D = pl['width'], pl['depth']
        sts = cycle_safe_stage_order([s for s in p['stations'] if s['plant'] == pid])
        staffed = [s for s in sts if s.get('workers', 0) > 0 and p.get('machine_slots', {}).get(s['id'])]
        if not staffed or not p.get('geometry', {}).get(pid):
            continue
        assets = {a['id']: a for a in p['geometry'][pid]['assets']}
        obstacles = _plant_obstacles(p, pid)

        policy = {'pedestrian_m': 0.9, 'vehicle_m': 2.4, 'service_m': 1.0, 'wall_m': 0.6, 'zones': {}}
        first_aid = p['machine_slots'][staffed[0]['id']][0]['asset']
        for side in ('west', 'south', 'east', 'north'):
            policy['zones'][first_aid] = {'side': side, 'depth_m': 1.0}
            layout_policies[pid] = policy
            p['layout_policies'] = layout_policies
            if layout_audit(p, pid)['score']['conflicts'] == 0:
                break
        else:
            policy['zones'] = {}
            layout_policies[pid] = policy
            p['layout_policies'] = layout_policies

        stamp = geometry_stamp(p, pid)
        n_workers = max(2 if len(staffed) >= 2 else 1, int(pl.get('workers', 4)))
        roles = [
            'inspector' if re.search(r'inspect|test|qc|qa', s['kind'] + ' ' + s['name'], re.I)
            else 'assembler' if re.search(r'assembl|pack|paint|weld', s['kind'] + ' ' + s['name'], re.I)
            else 'operator'
            for s in staffed
        ]
        staffed_ids = [s['id'] for s in staffed]
        rosters[pid] = [
            {'id': f'{pid}-W{i+1:02d}', 'role': roles[i % len(roles)], 'skills': list(staffed_ids)}
            for i in range(n_workers)
        ]

        bank_assets = [assets[sl['asset']] for st in sts for sl in p.get('machine_slots', {}).get(st['id'], []) if sl.get('asset') in assets]
        bank_min_z = min((a['z'] - asset_footprint(a)[1] / 2 for a in bank_assets), default=-4.0)
        bank_max_z = max((a['z'] + asset_footprint(a)[1] / 2 for a in bank_assets), default=4.0)
        north_ped_z = round(max(-D / 2 + 5.8, bank_min_z - 1.8), 3)
        south_ped_z = round(min(D / 2 - 5.8, bank_max_z + 1.8), 3)
        safe_zs = [north_ped_z, south_ped_z]

        links = []
        if len(staffed) >= 2:
            for s1, s2 in zip(staffed, staffed[1:]):
                a1 = assets[p['machine_slots'][s1['id']][0]['asset']]
                a2 = assets[p['machine_slots'][s2['id']][0]['asset']]
                d1, d2 = asset_footprint(a1)[1], asset_footprint(a2)[1]
                p1 = [round(a1['x'], 3), round(max(north_ped_z, a1['z'] - d1 / 2 - 1.1), 3)]
                p2 = [round(a2['x'], 3), round(max(north_ped_z, a2['z'] - d2 / 2 - 1.1), 3)]
                pts = [p1, [p1[0], north_ped_z], [p2[0], north_ped_z], p2]
                if any(segment_hits_box(u, v, box, pad=0.05) for u, v in zip(pts, pts[1:]) for box in obstacles):
                    pts = route_clear(p1, p2, obstacles, safe_zs, W, D)
                clean = [pts[0]]
                for pt in pts[1:]:
                    if math.dist(pt, clean[-1]) > 1e-3:
                        clean.append(pt)
                if sum(math.dist(u, v) for u, v in zip(clean, clean[1:])) < 0.2:
                    clean = [p1, [round(p1[0] + 1.5, 3), north_ped_z], p2]
                path_id = f'{pid}-walk-{s1["id"]}-{s2["id"]}'
                layout_paths.append({
                    'id': path_id, 'plant': pid, 'kind': 'pedestrian',
                    'waypoints': clean, 'width_m': 1.1, 'grid_m': 0.5,
                    'source_geometry_sha256': stamp, 'review_state': 'user_reviewed_layout_only',
                })
                links.append({'from': s1['id'], 'to': s2['id'], 'path_id': path_id})

            # Seat workers across stations while placing at least 1/3 at upstream stage 0 so floor walking activates during production.
            weighted = [st['id'] for st in staffed for _ in range(max(1, st['positions'] * st['workers']))]
            homes = {w['id']: weighted[i % len(weighted)] for i, w in enumerate(rosters[pid])}
            all_ids = sorted(homes)
            for k in all_ids[:max(1, len(all_ids) // 2)]:
                homes[k] = staffed[0]['id']
            workforce_travel[pid] = {'speed_m_min': 60.0, 'home_stations': homes, 'links': links}
            for idx, link in enumerate(links[:2]):
                wid = rosters[pid][idx]['id']
                target_st = next(s for s in staffed if s['id'] == link['to'])
                worker_walk_visuals[wid] = {
                    'plant': pid, 'station': target_st['id'],
                    'path_id': link['path_id'], 'duration_min': round(min(2.0, float(target_st['minutes']) * 0.35), 2),
                }
        else:
            slots = [assets[s['asset']] for s in p.get('machine_slots', {}).get(staffed[0]['id'], []) if s.get('asset') in assets]
            if slots:
                xs = sorted(a['x'] for a in slots)
                sd0 = asset_footprint(slots[0])[1]
                y_lane = round(max(north_ped_z, slots[0]['z'] - sd0 / 2 - 1.2), 3)
                pts = [[round(xs[0] - 2.0, 3), y_lane], [round(xs[-1] + 2.0, 3), y_lane]]
                path_id = f'{pid}-patrol'
                layout_paths.append({
                    'id': path_id, 'plant': pid, 'kind': 'pedestrian',
                    'waypoints': pts, 'width_m': 1.1, 'grid_m': 0.5,
                    'source_geometry_sha256': stamp, 'review_state': 'user_reviewed_layout_only',
                })
                worker_walk_visuals[rosters[pid][0]['id']] = {
                    'plant': pid, 'station': staffed[0]['id'],
                    'path_id': path_id, 'duration_min': round(min(2.5, float(staffed[0]['minutes']) * 0.4), 2),
                }

    if include_agv and extra_agv_routes is None:
        # Automatically wire AGV outfeed routes on final finishing/packing stations when south storage buffer exists.
        extra_agv_routes = []
        for pl in p['plants']:
            pid = pl['id']
            sts = cycle_safe_stage_order([s for s in p['stations'] if s['plant'] == pid])
            if not sts:
                continue
            last_st = sts[-1]
            if last_st['output'] in p.get('buffer_access', {}) and p.get('machine_slots', {}).get(last_st['id']):
                extra_agv_routes.append({'plant': pid, 'station': last_st['id'], 'buffer': last_st['output'], 'carriers': 2, 'speed_m_min': 36.0})

    if extra_agv_routes:
        p['local_handling'] = {}
        p['handling_routes'] = {}
        p['traffic_control'] = {}
        for cfg in extra_agv_routes:
            pid, sid, dst_buf = cfg['plant'], cfg['station'], cfg['buffer']
            if sid not in p.get('machine_slots', {}) or dst_buf not in p.get('buffer_access', {}):
                continue
            pl = next(x for x in p['plants'] if x['id'] == pid)
            D = pl['depth']
            assets = {a['id']: a for a in p['geometry'][pid]['assets']}
            sa = assets[p['machine_slots'][sid][0]['asset']]
            ba = assets[p['buffer_access'][dst_buf]['asset']]
            sw, _ = asset_footprint(sa)
            _, bd = asset_footprint(ba)
            dock_x = round(sa['x'] + sw / 2 + 1.5, 3)
            buf_dock_z = round(ba['z'] - bd / 2 - 1.5, 3)
            agv_res = live_solvers.solve_agv_routing(
                pl,
                p['geometry'][pid]['assets'],
                (dock_x, round(sa['z'], 3)),
                (round(ba['x'], 3), buf_dock_z),
                speed_m_min=cfg['speed_m_min'],
                clearance_m=1.4,
                grid_m=0.5,
            )
            waypoints = agv_res['waypoints']
            p['local_handling'][pid] = {'carriers': cfg['carriers'], 'minutes': 3, 'stations': [sid]}
            p['handling_routes'][sid] = {'waypoints': waypoints, 'speed_m_min': cfg['speed_m_min'], 'load_min': 1, 'unload_min': 1}
            path_id = f'{pid}-{sid}-agv'
            layout_paths.append({
                'id': path_id, 'plant': pid, 'kind': 'agv',
                'waypoints': deepcopy(waypoints), 'width_m': 2.4, 'grid_m': 0.5,
                'source_geometry_sha256': geometry_stamp(p, pid), 'review_state': 'user_reviewed_layout_only',
            })
            p['traffic_control'][pid] = {'station_paths': {sid: path_id}, 'conflict_groups': [], 'headway_min': 1}
    elif extra_agv_routes == []:
        pass
    else:
        p.pop('local_handling', None)
        p.pop('handling_routes', None)
        p.pop('traffic_control', None)

    p['worker_rosters'] = rosters
    p['layout_paths'] = layout_paths
    p['workforce_travel'] = workforce_travel
    p['worker_walk_visuals'] = worker_walk_visuals
    return p


def infer_material_visuals(project: dict) -> dict:
    """Bind automotive and UAV materials to real multi-part 3D catalog product models."""
    p = deepcopy(project)
    text_sig = (
        p.get('name', '')
        + ' '
        + ' '.join(m.get('id', '') + ' ' + m.get('name', '') for m in p.get('materials', []))
        + ' '
        + ' '.join(s.get('name', '') + ' ' + s.get('kind', '') for s in p.get('stations', []))
    ).lower()
    is_uav = any(k in text_sig for k in ('uav', 'drone', 'airframe', 'gimbal', 'avionics', 'flight'))
    is_bev = any(k in text_sig for k in ('pulseforge', 'beverage', 'carbonat', 'premix', 'syrup', 'canning', 'bottl'))
    is_car = not is_uav and not is_bev and any(
        k in text_sig for k in ('classic', 'car', 'vehicle', 'engine', 'gear', 'transaxle', 'axle', 'chassis', 'floorpan', 'bare_shell', 'body')
    )
    if not (is_uav or is_car):
        return p

    valid = product_model_ids()
    mv = dict(p.get('material_visuals') or {})
    uav_rules = [
        (r'electronics|pcb|avionics', ('electronics_tray', 0.85)),
        (r'module|propul|motor', ('module_tray', 0.78)),
        (r'imaging|camera|gimbal|optic|sensor', ('survey_camera', 1.0)),
        (r'power|rotor', ('survey_rotors', 0.52)),
        (r'integrated|environment_reviewed', ('survey_arms', 0.62)),
        (r'rework|repaired|landing|skid', ('survey_feet', 0.85)),
        (r'airframe|frame|shell', ('survey_shell', 0.75)),
        (r'finished|packaging|shipping|dispatch', ('shipping_case', 0.56)),
    ]
    car_rules = [
        (r'married|untested|finished|repaired|rework|final_kit|vehicle|\bcar\b', ('classic_complete', 0.35)),
        (r'rolling_chassis|chassis|wheel_kit', ('rolling_chassis', 0.36)),
        (r'coated|painted_shell|trimmed_shell|trim_kit', ('classic_painted', 0.34)),
        (r'subshell|bare_shell|prepared|painted|frame', ('classic_body', 0.34)),
        (r'pan_steel|pans|platform|floorpan', ('floorpan', 0.36)),
        (r'body_steel|panels|panel_kit', ('panel_kit', 0.65)),
        (r'castings|engine_parts|longblock|engines|engine|motor', ('boxer_engine', 0.75)),
        (r'gear_castings|gear_steel|bearings|housing|gearset|gearboxes|gear|transaxle|transmission', ('transaxle', 0.78)),
        (r'axle_steel|brake_kit|beam|axles|axle|suspension', ('axle_set', 0.68)),
        (r'steel|metal|chem|paint_chem|material|sheet|kit', ('material_kit', 0.65)),
    ]
    rules = uav_rules if is_uav else car_rules
    for m in p.get('materials', []):
        mid = m['id']
        if mid in mv:
            continue
        hay = f"{mid} {m.get('name', '')}"
        hit = next((val for pat, val in rules if re.search(pat, hay, re.I) and val[0] in valid), None)
        if hit:
            mv[mid] = {'model': hit[0], 'scale': float(hit[1])}
    if mv:
        p['material_visuals'] = mv
    return p


def plan_factory(
    project: dict,
    *,
    stage_gap: float = 7.8,
    lane_gap_z: float = 5.8,
    include_robots: bool = True,
    include_conveyors: bool = True,
    include_workers: bool = True,
    include_agv: bool = False,
    agv_routes: list[dict] | None = None,
    robot_specs: list[tuple[str, dict]] | None = None,
    belt_specs: list[tuple[str, str, str, str]] | None = None,
) -> dict:
    """Automatically plan spacious Multiplant-grade halls, domain equipment, robots, conveyors, and moving staff."""
    if isinstance(project, dict) and project.get('format') == 'forgetwin-asset-package-1':
        project = unpack(project)
    validate(project)
    p = deepcopy(project)
    if not p.get('plants'):
        raise ValueError('Add at least one plant before auto-planning the factory')

    # 1. Populate missing equipment slots & buffer storage pads if user built a logical network first.
    if any(len(p.get('machine_slots', {}).get(s['id'], [])) != s['positions'] for s in p['stations']) or any(pl['id'] not in p.get('geometry', {}) for pl in p['plants']):
        p = autolayout_propose(p, clearance=1.0, mesh=True, buffers=True, motion=True)['project']
    p = apply_domain_meshes(p)
    p = infer_material_visuals(p)

    # 2. Enforce Multiplant-grade inter-stage and parallel-lane hall spacing without overlapping assets or racks.
    p = replan_halls(p, stage_gap=stage_gap, lane_gap_z=lane_gap_z)

    # 3. Wire obstacle-free intra-plant conveyor lines.
    if include_conveyors:
        p = infer_and_wire_conveyors(p, belt_specs=belt_specs)

    # 4. Attach paint/weld/press/assembly/inspection robots and CNC CAM workcells.
    if include_robots:
        p = attach_workcells(p, robot_specs=robot_specs)

    # 5. Wire obstacle-free North pedestrian aisles, named rosters, travel policies & optional AGVs.
    if include_workers:
        p = wire_workforce_and_aisles(p, extra_agv_routes=agv_routes, include_agv=include_agv)

    p['detail_playback'] = True
    p['traceability'] = True
    p['playback_event_limit'] = max(int(p.get('playback_event_limit', 20000)), 100000)

    validate(p)
    rep = layout_report(p)
    audits = []
    for pl in p['plants']:
        if p.get('geometry', {}).get(pl['id']):
            a = layout_audit(p, pl['id'])
            audits.append({'plant': pl['id'], 'conflicts': a['score']['conflicts']})

    summary = {
        'plants': len(p['plants']),
        'stations': len(p['stations']),
        'machine_slots': sum(s['positions'] for s in p['stations']),
        'robots': sum(1 for v in p.get('workcell_motion', {}).values() if v.get('kind') == 'robot'),
        'cnc_cells': sum(1 for v in p.get('workcell_motion', {}).values() if v.get('kind') != 'robot'),
        'conveyors': len(p.get('conveyor_lines', [])),
        'workers': sum(len(v) for v in p.get('worker_rosters', {}).values()),
        'walk_corridors': sum(1 for lp in p.get('layout_paths', []) if lp.get('kind') == 'pedestrian'),
        'agv_routes': len(p.get('handling_routes', {})),
        'overlaps': len(rep.get('overlaps', [])),
        'audit_conflicts': sum(x['conflicts'] for x in audits),
    }
    plants_rows = [
        {
            'plant': pl['id'],
            'width_m': pl['width'],
            'depth_m': pl['depth'],
            'stations': sum(1 for s in p['stations'] if s['plant'] == pl['id']),
            'slots': sum(s['positions'] for s in p['stations'] if s['plant'] == pl['id']),
            'robots': sum(1 for v in p.get('workcell_motion', {}).values() if v.get('plant') == pl['id']),
            'conveyors': sum(1 for c in p.get('conveyor_lines', []) if c.get('plant') == pl['id']),
            'workers': len(p.get('worker_rosters', {}).get(pl['id'], [])) or pl.get('workers', 0),
            'walk_corridors': sum(1 for lp in p.get('layout_paths', []) if lp.get('plant') == pl['id'] and lp.get('kind') == 'pedestrian'),
        }
        for pl in p['plants']
    ]
    return {
        'project': p,
        'summary': summary,
        'plants': plants_rows,
        'audits': audits,
        'limits': 'Deterministic schematic layout, robot overlays, assumed conveyor speeds, and walking durations for DES exploration; not OEM CAD or certified safety approval.',
    }


_ROBOT_META = {
    'ur5e': ('UR5e (5 kg precision)', 5.0, 850),
    'ur10e': ('UR10e (10 kg industrial)', 12.5, 1300),
    'ur16e': ('UR16e (16 kg heavy)', 16.0, 900),
}


def engineering_study(project: dict | None = None, *, kind: str = 'robot', station: str | None = None, model: str = 'ur10e') -> dict:
    """Compute a CAM toolpath or 6D MoveJ/MoveL robot reference study for any station in any project."""
    if isinstance(project, dict) and project.get('format') == 'forgetwin-asset-package-1':
        project = unpack(project)
    st = None
    if isinstance(project, dict) and station:
        st = next((s for s in project.get('stations', []) if s['id'] == station), None)
    plant_id = st['plant'] if st else (project['plants'][0]['id'] if isinstance(project, dict) and project.get('plants') else '')
    if kind == 'cam':
        stock_x = max(140, min(400, int((st['width'] if st else 2.2) * 80)))
        stock_y = max(100, min(300, int((st['depth'] if st else 1.8) * 65)))
        request = {
            'stock_mm': [stock_x, stock_y, 30],
            'safe_z_mm': 12,
            'strategy': 'smart',
            'features': [
                {'type': 'face', 'x_mm': 18, 'y_mm': 16, 'width_mm': stock_x - 36, 'height_mm': stock_y - 32, 'depth_mm': 0.5},
                {'type': 'pocket', 'x_mm': round(stock_x * 0.22), 'y_mm': round(stock_y * 0.28), 'width_mm': round(stock_x * 0.34), 'height_mm': round(stock_y * 0.38), 'depth_mm': 5, 'pattern': 'offset'},
                {'type': 'hole', 'x_mm': round(stock_x * 0.68), 'y_mm': round(stock_y * 0.72), 'diameter_mm': 5, 'depth_mm': 8},
                {'type': 'hole', 'x_mm': round(stock_x * 0.78), 'y_mm': round(stock_y * 0.30), 'diameter_mm': 5, 'depth_mm': 8},
            ],
        }
        result = smart_cam_preview(request)
        tp = result.get('toolpath', [])
        path = []
        cut_mm = 0.0
        for mv in tp:
            fm, tm = mv.get('from_mm'), mv.get('to_mm')
            if not path and fm and len(fm) >= 2:
                path.append([round(float(fm[0]), 2), round(float(fm[1]), 2)])
            if tm and len(tm) >= 2:
                path.append([round(float(tm[0]), 2), round(float(tm[1]), 2)])
            if fm and tm and mv.get('mode') != 'G0':
                cut_mm += math.hypot(tm[0] - fm[0], tm[1] - fm[1])
        cyc = round(float(result['estimated_cycle_s']), 2)
        return {
            'kind': 'cam',
            'plant': plant_id,
            'station': station or 'E10',
            'stage': station or 'E10',
            'model': '3-axis CNC coupon',
            'cycle_seconds': cyc,
            'duration_s': result['estimated_cycle_s'],
            'path': path,
            'summary': {'tool': f'{stock_x}x{stock_y}mm smart pocket endmill', 'cut_mm': round(cut_mm, 1), 'moves': len(tp)},
            'request': request,
            'raw_cam': make_cam_export([stock_x, stock_y, 30]),
            'evidence': {k: v for k, v in result.items() if k in ('segments', 'toolpath', 'motions', 'motion_segments', 'estimated_cycle_s', 'process_plan', 'assumptions', 'machine_ready', 'safe_z_mm', 'stock_mm', 'operations')},
            'scope': 'Representative CAM coupon study only; does not alter DES station minutes unless applied.',
        }
    if kind == 'robot':
        chosen_model = model if model in _ROBOT_POSES else ('ur16e' if st and st.get('kind') in ('weld', 'press', 'lift', 'robot_heavy') else ('ur5e' if st and re.search(r'qc|qa|inspect|test|smt', st['id'] + st['name'] + st['kind'], re.I) else 'ur10e'))
        exp = make_robot_export(chosen_model, station or 'CELL')
        traj = exp['preview'].get('trajectory', [])
        path = [[round(float(pt['tcp_world_m'][0]) * 1000.0, 1), round(float(pt['tcp_world_m'][1]) * 1000.0, 1)] for pt in traj if len(pt.get('tcp_world_m', [])) >= 2]
        rname, payload, reach = _ROBOT_META[chosen_model]
        cyc = round(float(exp['preview']['duration_s']), 2)
        return {
            'kind': 'robot',
            'plant': plant_id,
            'station': station or 'CELL',
            'stage': station or 'CELL',
            'model': chosen_model,
            'cycle_seconds': cyc,
            'duration_s': exp['preview']['duration_s'],
            'path': path,
            'summary': {'robot_name': rname, 'payload_kg': payload, 'reach_mm': reach, 'points': len(path)},
            'request': exp['station'],
            'raw_robot': exp,
            'evidence': exp['preview'],
            'scope': f'Reference {chosen_model.upper()} 6-axis MoveJ/MoveL study; does not override DES station minutes.',
        }
    raise ValueError('Engineering study kind must be "cam" or "robot"')
