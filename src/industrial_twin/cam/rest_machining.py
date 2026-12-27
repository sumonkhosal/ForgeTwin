"""ForgeTwin v0.27: restricted 2.5D, geometry-scored corner rest-cleanup study.

NOT industrial rest milling. Intended only for top-facing rectangular pockets, a
flat Ø10 roughing cutter and a flat Ø6 cleanup cutter. Explicitly models 2D
swept cutter disks at each roughing depth; tests whether short diagonal
corner paths remove a *positive subset* of the resulting planar leftover.

No material engagement, ramp/plunge clearance, tool rigidity, feed selection,
fixture/holder/machine-body verification, controller dynamics or real CNC validity.
"""
from __future__ import annotations

import math
from .toolpath import TOOLMAP, run_cam, _n, _check_rect


def _geometry():
    try:
        from shapely.geometry import Point, LineString, box
        from shapely.ops import unary_union
    except ImportError as exc:
        raise ValueError('Restricted rest study requires shapely >= 2; install requirements-cam-v027.txt') from exc
    return Point, LineString, box, unary_union


def _depth_levels(depth, step):
    levels = []
    z = 0.
    while z < depth - 1e-8:
        z = min(depth, z + step)
        levels.append(round(z, 7))
        if len(levels) > 80:
            raise ValueError('Restricted rest study exceeds 80 depth levels')
    return levels


def _cut_at_level(moves, tool_radius, depth):
    """Conservative XY swept disk of flat-endmill cutting at or below z=-depth.

    Includes stationary plunge disks only when a plunge reaches the plane. It
    deliberately does not model ballnose geometry, cutter deflection or wear.
    """
    Point, LineString, _, unary_union = _geometry()
    footprints = []
    for m in moves:
        if m['mode'] != 'G1':
            continue
        a, b = m['from_mm'], m['to_mm']
        if abs(a[0]-b[0]) < 1e-9 and abs(a[1]-b[1]) < 1e-9:
            if min(a[2], b[2]) <= -depth+1e-7:
                footprints.append(Point(a[0], a[1]).buffer(tool_radius, quad_segs=20))
        elif max(a[2],b[2]) <= -depth+1e-7:
            footprints.append(LineString([(a[0],a[1]), (b[0],b[1])]).buffer(tool_radius, quad_segs=20))
    if not footprints:
        raise ValueError('No rough cutter sweep reaches the requested rest depth')
    return unary_union(footprints)


def _corner_pairs(rect, rough_radius, detail_radius):
    x,y,w,h = rect
    return [
        ((x+rough_radius,y+rough_radius),(x+detail_radius,y+detail_radius)),
        ((x+w-rough_radius,y+rough_radius),(x+w-detail_radius,y+detail_radius)),
        ((x+w-rough_radius,y+h-rough_radius),(x+w-detail_radius,y+h-detail_radius)),
        ((x+rough_radius,y+h-rough_radius),(x+detail_radius,y+h-detail_radius)),
    ]


def build_corner_rest(rough_op, *, stock_mm, safe_z_mm=12, rapid_mm_min=5000,
                      fixture_keepouts=None, detail_feed_pct=100):
    """Produce optional rest_pocket op and quantified planar/cumulative residual.

    For each *roughing depth*, generate at most one short diagonal for each
    corner if and only if geometric subtraction predicts it improves the modeled
    remaining pocket area. The entry point is checked against the known cutter
    footprint at that plane; the preview still cannot certify safe physical entry.
    """
    if not isinstance(rough_op, dict) or rough_op.get('type') != 'pocket' or rough_op.get('tool_id') != 2:
        raise ValueError('Restricted rest cleanup requires a Ø10 flat-endmill pocket roughing operation')
    if not isinstance(stock_mm, (list,tuple)) or len(stock_mm) != 3:
        raise ValueError('stock_mm must be [X, Y, Z]')
    stock = [_n(stock_mm[i],f'stock {i}',lo,hi) for i,(lo,hi) in enumerate(((20,450),(20,350),(2,160)))]
    rough_tool, detail_tool = TOOLMAP[2], TOOLMAP[1]
    rr = rough_tool['diameter_mm']/2
    dr = detail_tool['diameter_mm']/2
    x,y,w,h = _check_rect(rough_op['rect_mm'], stock, rr)
    if min(w,h) <= 2*rr+1e-6:
        raise ValueError('Ø10 cutter cannot enter this pocket')
    depth = _n(rough_op['depth_mm'],'pocket depth', .2, stock[2])
    stepdown = _n(rough_op.get('stepdown_mm',2),'rough stepdown',.2,15)
    feed_pct = _n(detail_feed_pct,'detail feed percent',40,100)/100
    if not 0 < dr < rr:
        raise ValueError('Cleanup cutter must have a smaller radius than rough cutter')
    Point, LineString, box, _ = _geometry()
    target = box(x,y,x+w,y+h)
    # Use the existing engine and its setup/fixture gates rather than invent a
    # disconnected roughing path geometry.
    rough_probe = run_cam({'stock_mm':stock,'safe_z_mm':safe_z_mm,
                           'rapid_mm_min':rapid_mm_min,'fixture_keepouts':fixture_keepouts or [],
                           'operations':[rough_op]})
    levels = _depth_levels(depth,stepdown)
    if len(levels) > 24 or len(rough_probe['toolpath']) > 1200:
        raise ValueError('Restricted corner rest study exceeds 24 depth planes or 1,200 roughing moves; simplify the job')
    corners = _corner_pairs((x,y,w,h),rr,dr)
    all_paths = []
    sheets = []
    accumulated_before = accumulated_after = accumulated_unreachable = 0.
    previous = 0.
    for level in levels:
        sweep = _cut_at_level(rough_probe['toolpath'],rr,level)
        remaining = target.difference(sweep)
        before_area = max(0.,remaining.area)
        updated = remaining
        stage_paths = []
        for start,end in corners:
            # A Ø6 disk at the entry point must be wholly inside the modeled
            # cleared Ø10 rough footprint; otherwise refuse this study.
            clearance = Point(*start).buffer(dr,quad_segs=20).difference(sweep).area
            if clearance > .02:
                raise ValueError('Corner entry was not fully cleared by the roughing footprint')
            segment = LineString([start,end])
            cut = segment.buffer(dr,quad_segs=20)
            improvement = updated.intersection(cut).area
            # Suppress tool motions that do not measurably improve the modeled
            # residual. Do not generate paths merely to fill a visual sequence.
            if improvement <= .01:
                continue
            updated = updated.difference(cut)
            points = [[round(v,6) for v in start], [round(v,6) for v in end]]
            stage_paths.append({'depth_mm':level,'points_mm':points})
            all_paths.append({'depth_mm':level,'points_mm':points})
        after_area = max(0., updated.area)
        if after_area > before_area + 1e-7:
            raise ValueError('Rest cutter geometry cannot increase residual')
        # Sharp rectangular corners cannot be reached by a cylindrical cutter.
        reachable = box(x+dr,y+dr,x+w-dr,y+h-dr).buffer(dr,quad_segs=20)
        unreachable = max(0.,target.difference(reachable).area)
        slice_thickness = level - previous
        accumulated_before += before_area * slice_thickness
        accumulated_after += after_area * slice_thickness
        accumulated_unreachable += unreachable * slice_thickness
        sheets.append({'depth_mm':level,'slice_thickness_mm':round(slice_thickness,5),
                       'before_mm2':round(before_area,4),'after_mm2':round(after_area,4),
                       'unreachable_with_small_tool_mm2':round(unreachable,4),
                       'cleanup_paths':len(stage_paths)})
        previous = level
    removed = max(0.,accumulated_before-accumulated_after)
    evidence = {
        'schema_version':'forgetwin-restricted-corner-rest-027',
        'scope':'RECTANGULAR_POCKET_FLAT_ENDMILLS_2_5D',
        'model':'Planar disk-buffer cutter sweeps at each stepdown; XY geometry intersection only',
        'rough_tool_id':2,'detail_tool_id':1,
        'pocket_rect_mm':[x,y,w,h], 'depth_mm':depth,
        'modeled_leftover_before_mm3':round(accumulated_before,4),
        'modeled_leftover_after_mm3':round(accumulated_after,4),
        'modeled_residual_reduction_mm3':round(removed,4),
        'modeled_unreachable_with_detail_tool_mm3':round(accumulated_unreachable,4),
        'cleanup_strokes':len(all_paths), 'depth_slices':sheets,
        'physical_stock_verified':False,'machine_ready':False,
        'rest_scope':'Corner-focused residual reduction; NOT full stock-aware rest milling or equivalence to a complete finish pass',
        'warnings':[
            'This is a bounded geometric corner-cleanup estimate; side-wall finish, depth-to-volume and real cutter engagement are unverified.',
            'The smaller flat endmill cannot make mathematically sharp internal corners; modeled residual remains.',
            'The model assumes each rough depth has the simulated planar cutter footprint; it is not a measured stock map.',
            'Vertical entry, holder, clamps, chips, cutter engagement and machine kinematics require independent validation.',
        ],
    }
    operation = None
    if all_paths:
        operation = {
            'type':'rest_pocket', 'tool_id':1, 'rect_mm':[x,y,w,h],
            'depth_mm':depth,'feed_mm_min':round(detail_tool['example_feed_mm_min']*feed_pct,3),
            'rpm':min(5000,detail_tool['max_rpm']), 'paths':all_paths,
        }
    return operation, evidence
