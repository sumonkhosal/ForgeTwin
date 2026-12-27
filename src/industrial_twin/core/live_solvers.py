"""Live deterministic engineering solvers for ForgeTwin 3.0.0.

Computes robot kinematics + RRT collision detours, 2.5D CAM toolpaths,
obstacle-free A* AGV routing, and DES bottleneck counterfactuals directly from
input parameters — replacing static pre-baked JSON payloads.
"""
from __future__ import annotations

from copy import deepcopy
import heapq
import math

from industrial_twin.cam import toolpath as cam_v013
from industrial_twin.robotics import cobot_paths
from industrial_twin.robotics import planning as robot_planning_v030
from industrial_twin.robotics import safety as robot_safety_v029
from industrial_twin.robotics import studio as robot_studio_v028
from industrial_twin.cam import smart_planner as smart_cam_v020
from industrial_twin.cam.nc_preflight import preflight
from industrial_twin.universal.geometry import asset_footprint

_NON_OBSTACLES = frozenset({'wall', 'column', 'roof_panel', 'fence', 'aisle_marker', 'pedestrian'})


def solve_robot_kinematics(
    *,
    model: str = 'ur10e',
    tag: str = 'CELL',
    base_frame: dict | None = None,
    work_frame: dict | None = None,
    tool_frame: dict | None = None,
    start_joints_rad: list[float] | None = None,
    waypoint_joints: list[list[float]] | None = None,
    target_poses: list[dict] | None = None,
    collision_scene: dict | None = None,
    speed_rad_s: float = 0.85,
    linear_speed_m_s: float = 0.10,
    dwell_s: float = 0.40,
    seed: int = 7,
) -> dict:
    """Dynamically solve 6-axis FK/IK trajectory, Jacobian singularity diagnostics,
    piecewise-quadratic proxy clearances, and RRT-Connect collision detours when obstructed.
    """
    chosen_model = model if model in cobot_paths.ROBOT_MODELS else 'ur10e'
    q0 = list(start_joints_rad or cobot_paths.DEFAULT_START)
    spec_limits = cobot_paths.LIMITS

    def clamp_q(q):
        return [max(lo + 1e-4, min(hi - 1e-4, float(v))) for v, (lo, hi) in zip(q, spec_limits)]

    q0 = clamp_q(q0)
    # Derive reach-scaled procedural waypoints when caller omits explicit targets
    reach_scale = 0.85 if chosen_model == 'ur5e' else 1.0 if chosen_model == 'ur10e' else 1.05
    if target_poses:
        instructions = []
        for idx, pose in enumerate(target_poses):
            instructions.append({
                'type': 'MoveL' if idx % 2 == 1 else 'MoveJ',
                'name': f'{tag} target {idx + 1}',
                'target_pose': pose,
                **({'speed_m_s': linear_speed_m_s} if idx % 2 == 1 else {'speed_rad_s': speed_rad_s}),
            })
        instructions.append({'type': 'Wait', 'name': f'{tag} dwell', 'seconds': dwell_s})
        instructions.append({'type': 'MoveJ', 'name': f'{tag} home', 'target_joints_rad': q0, 'speed_rad_s': speed_rad_s})
    else:
        qa = clamp_q(waypoint_joints[0] if waypoint_joints and len(waypoint_joints) >= 1 else [
            q0[0] + 0.16 * reach_scale, q0[1] + 0.10, q0[2] - 0.08, q0[3] + 0.03, q0[4] + 0.03, q0[5] + 0.12
        ])
        qb = clamp_q(waypoint_joints[1] if waypoint_joints and len(waypoint_joints) >= 2 else [
            q0[0] + 0.28 * reach_scale, q0[1] + 0.18, q0[2] - 0.16, q0[3] - 0.04, q0[4] + 0.08, q0[5] + 0.22
        ])
        pose_a = robot_studio_v028.matrix_pose(cobot_paths.frames(qa, chosen_model)['transform'])
        pose_b = robot_studio_v028.matrix_pose(cobot_paths.frames(qb, chosen_model)['transform'])
        instructions = [
            {'type': 'MoveJ', 'name': f'{tag} approach', 'target_joints_rad': qa, 'speed_rad_s': speed_rad_s},
            {'type': 'MoveL', 'name': f'{tag} engage', 'target_pose': pose_b, 'speed_m_s': min(0.25, linear_speed_m_s)},
            {'type': 'Wait', 'name': f'{tag} dwell', 'seconds': dwell_s},
            {'type': 'MoveL', 'name': f'{tag} depart', 'target_pose': pose_a, 'speed_m_s': min(0.25, linear_speed_m_s)},
            {'type': 'MoveJ', 'name': f'{tag} home', 'target_joints_rad': q0, 'speed_rad_s': speed_rad_s},
        ]

    station = robot_studio_v028.validate_station({
        'model': chosen_model,
        'start_joints_rad': q0,
        'base_frame': base_frame or robot_studio_v028.IDENTITY,
        'work_frame': work_frame or robot_studio_v028.IDENTITY,
        'tool_frame': tool_frame or robot_studio_v028.IDENTITY,
        'instructions': instructions,
    })
    prev = robot_studio_v028.preview(station)

    scene_in = deepcopy(collision_scene) if isinstance(collision_scene, dict) else {'obstacles': [], 'floor_z_m': -0.05}
    safety_payload = {'station': station, 'collision_scene': scene_in}
    safety_report = robot_safety_v029.analyse_program(safety_payload)

    # Auto-solve collision detour if direct MoveJ intersects declared fixture obstacles
    detour_plan = None
    if not safety_report.get('summary', {}).get('clear', True):
        for idx, ins in enumerate(station['instructions']):
            if ins.get('type') == 'MoveJ' and 'target_joints_rad' in ins:
                try:
                    cand = robot_planning_v030.plan_movej({
                        'station': station,
                        'instruction_index': idx,
                        'collision_scene': scene_in,
                        'seed': seed,
                        'max_iterations': 900,
                    })
                    clear_routes = [r for r in cand.get('candidate_routes', []) if r.get('status') == 'PROXY_CLEAR_SAMPLED']
                    if clear_routes:
                        detour_plan = cand
                        best = clear_routes[0]
                        committed = robot_planning_v030.commit_movej({
                            'station': station,
                            'instruction_index': idx,
                            'collision_scene': scene_in,
                            'waypoints_joints_rad': best['waypoints_joints_rad'],
                        })
                        station = committed['station']
                        prev = robot_studio_v028.preview(station)
                        safety_report = robot_safety_v029.analyse_program({'station': station, 'collision_scene': scene_in})
                        break
                except Exception:
                    continue

    diagnostics = robot_planning_v030.analyse_diagnostics({'station': station})
    return {
        'station': station,
        'preview': prev,
        'safety': safety_report,
        'diagnostics': diagnostics,
        'detour_plan': detour_plan,
        'origin': 'LIVE_SOLVER',
        'source': 'ForgeTwin v0.30 sampled robotics planning, no controller output',
        'solver_engine': 'ForgeTwin 3.0 live kinematics + RRT-Connect collision solver',
    }


def solve_cam_toolpath(
    *,
    stock_mm: list[float] | tuple[float, float, float] | None = None,
    dimensions_mm: list[float] | tuple[float, float, float] | None = None,
    features: list[dict] | None = None,
    safe_z_mm: float = 12.0,
    rapid_mm_min: float = 5000.0,
    feed_mm_min: float | None = None,
    rpm: float | None = None,
    fixture_keepouts: list[dict] | None = None,
    smart_order: bool = True,
) -> dict:
    """Dynamically compute 2.5D CAM pocket/hole/contour toolpaths and preflight checks from inputs."""
    sx, sy, sz = (float(v) for v in (stock_mm or dimensions_mm or (180.0, 120.0, 22.0)))
    sx = max(40.0, min(450.0, sx))
    sy = max(40.0, min(350.0, sy))
    sz = max(6.0, min(160.0, sz))

    if not features:
        px = round(sx * 0.18, 2)
        py = round(sy * 0.22, 2)
        pw = round(max(24.0, sx * 0.42), 2)
        ph = round(max(20.0, sy * 0.46), 2)
        hx1 = round(sx * 0.78, 2)
        hy1 = round(sy * 0.25, 2)
        hy2 = round(sy * 0.75, 2)
        pocket = {
            'type': 'pocket',
            'x_mm': px,
            'y_mm': py,
            'width_mm': pw,
            'height_mm': ph,
            'depth_mm': round(min(6.0, sz * 0.45), 2),
            'pattern': 'raster',
        }
        if feed_mm_min is not None:
            pocket['feed_mm_min'] = float(feed_mm_min)
        if rpm is not None:
            pocket['rpm'] = float(rpm)
        hole1 = {'type': 'hole', 'x_mm': hx1, 'y_mm': hy1, 'diameter_mm': 5.0, 'depth_mm': round(min(10.0, sz * 0.7), 2)}
        hole2 = {'type': 'hole', 'x_mm': hx1, 'y_mm': hy2, 'diameter_mm': 5.0, 'depth_mm': round(min(10.0, sz * 0.7), 2)}
        features = [pocket, hole1, hole2]

    req = {
        'stock_mm': [sx, sy, sz],
        'safe_z_mm': float(safe_z_mm),
        'rapid_mm_min': float(rapid_mm_min),
        'strategy': 'smart' if smart_order else 'standard',
        'features': features,
        'fixture_keepouts': list(fixture_keepouts or []),
    }
    plan = smart_cam_v020.plan_and_preview(req)
    out = dict(plan)
    # Preserve forgetwin-cam-1 compatibility for lab_evidence / workcell_motion contracts
    # while surfacing smart planner fields.
    out['smart_schema_version'] = out.get('schema_version', 'forgetwin-smart-cam-020')
    out['schema_version'] = 'forgetwin-cam-1'
    out['stock_mm'] = [sx, sy, sz]
    out['safe_z_mm'] = float(safe_z_mm)
    out['rapid_mm_min'] = float(rapid_mm_min)
    out['features'] = features
    out['fixture_keepouts'] = list(fixture_keepouts or [])
    out['nc_preflight'] = preflight(plan['gcode'], safe_z_mm)
    out['origin'] = 'LIVE_SOLVER'
    return out


def solve_agv_routing(
    plant: dict,
    assets: list[dict],
    start_xy: tuple[float, float],
    goal_xy: tuple[float, float],
    *,
    speed_m_min: float = 36.0,
    clearance_m: float = 0.85,
    grid_m: float = 0.75,
    load_min: float = 1.0,
    unload_min: float = 1.0,
) -> dict:
    """Compute a deterministic obstacle-free A* AGV route on the discretized hall grid."""
    hw = max(6.0, float(plant.get('width', 40.0)) / 2.0 - 0.8)
    hd = max(6.0, float(plant.get('depth', 30.0)) / 2.0 - 0.8)
    g = max(0.35, min(2.0, float(grid_m)))
    nx = max(4, int(round((2.0 * hw) / g)))
    nz = max(4, int(round((2.0 * hd) / g)))

    obstacles = []
    for a in assets or []:
        if a.get('type') in _NON_OBSTACLES:
            continue
        fw, fd = asset_footprint(a)
        yaw = math.radians(float(a.get('yaw', 0.0)))
        ca, sa = abs(math.cos(yaw)), abs(math.sin(yaw))
        rw, rd = ca * fw + sa * fd, sa * fw + ca * fd
        ax, az = float(a.get('x', 0.0)), float(a.get('z', 0.0))
        x0, x1, z0, z1 = ax - rw * 0.5, ax + rw * 0.5, az - rd * 0.5, az + rd * 0.5
        # Do not block small start/goal dock pads
        sx, sz = float(start_xy[0]), float(start_xy[1])
        gx, gz = float(goal_xy[0]), float(goal_xy[1])
        if (x0 - 0.3 <= sx <= x1 + 0.3 and z0 - 0.3 <= sz <= z1 + 0.3) or (
            x0 - 0.3 <= gx <= x1 + 0.3 and z0 - 0.3 <= gz <= z1 + 0.3
        ):
            continue
        obstacles.append((x0 - clearance_m, x1 + clearance_m, z0 - clearance_m, z1 + clearance_m))

    def to_cell(pt: tuple[float, float]) -> tuple[int, int]:
        ix = max(0, min(nx, int(round((pt[0] + hw) / g))))
        iz = max(0, min(nz, int(round((pt[1] + hd) / g))))
        return (ix, iz)

    def to_world(cell: tuple[int, int]) -> tuple[float, float]:
        return (round(-hw + cell[0] * g, 2), round(-hd + cell[1] * g, 2))

    def blocked(cell: tuple[int, int]) -> bool:
        wx, wz = to_world(cell)
        return any(x0 <= wx <= x1 and z0 <= wz <= z1 for x0, x1, z0, z1 in obstacles)

    sc = to_cell(start_xy)
    gc = to_cell(goal_xy)

    # Search shortest collision-free orthogonal + diagonal path
    pq: list[tuple[float, float, tuple[int, int]]] = [(0.0, 0.0, sc)]
    came_from: dict[tuple[int, int], tuple[int, int] | None] = {sc: None}
    cost_so_far: dict[tuple[int, int], float] = {sc: 0.0}
    dirs = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]

    found = False
    while pq:
        _, cur_g, cur = heapq.heappop(pq)
        if cur == gc:
            found = True
            break
        if cur_g > cost_so_far.get(cur, math.inf) + 1e-9:
            continue
        for dx, dz, w in dirs:
            nb = (cur[0] + dx, cur[1] + dz)
            if not (0 <= nb[0] <= nx and 0 <= nb[1] <= nz):
                continue
            if nb != sc and nb != gc and blocked(nb):
                continue
            ng = cur_g + w * g
            if ng + 1e-9 < cost_so_far.get(nb, math.inf):
                cost_so_far[nb] = ng
                came_from[nb] = cur
                h = math.hypot((gc[0] - nb[0]) * g, (gc[1] - nb[1]) * g)
                heapq.heappush(pq, (ng + h, ng, nb))

    if found:
        cells = []
        node: tuple[int, int] | None = gc
        while node is not None:
            cells.append(node)
            node = came_from[node]
        cells.reverse()
        raw_pts = [[round(start_xy[0], 2), round(start_xy[1], 2)]]
        for c in cells[1:-1]:
            raw_pts.append(list(to_world(c)))
        raw_pts.append([round(goal_xy[0], 2), round(goal_xy[1], 2)])
    else:
        mid_z = round(max(-hd + 1.0, -hd + 2.2), 2)
        raw_pts = [
            [round(start_xy[0], 2), round(start_xy[1], 2)],
            [round(start_xy[0], 2), mid_z],
            [round(goal_xy[0], 2), mid_z],
            [round(goal_xy[0], 2), round(goal_xy[1], 2)],
        ]

    # Simplify collinear points
    waypoints = [raw_pts[0]]
    for idx in range(1, len(raw_pts) - 1):
        pt = raw_pts[idx]
        ax, az = waypoints[-1]
        bx, bz = pt
        cx, cz = raw_pts[idx + 1]
        if abs((bx - ax) * (cz - az) - (bz - az) * (cx - ax)) > 0.08:
            waypoints.append(pt)
    if waypoints[-1] != raw_pts[-1]:
        waypoints.append(raw_pts[-1])

    # Line-of-sight string-pulling to keep turns obstacle-free and compact (2..24 waypoints)
    def _los_clear(p0: list[float], p1: list[float]) -> bool:
        steps = max(4, int(math.ceil(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) * 3.0)))
        for k in range(1, steps):
            f = k / steps
            wx = p0[0] + (p1[0] - p0[0]) * f
            wz = p0[1] + (p1[1] - p0[1]) * f
            if any(x0 <= wx <= x1 and z0 <= wz <= z1 for x0, x1, z0, z1 in obstacles):
                return False
        return True

    if len(waypoints) > 2:
        pruned = [waypoints[0]]
        cur_idx = 0
        while cur_idx < len(waypoints) - 1:
            nxt = cur_idx + 1
            for cand in range(len(waypoints) - 1, cur_idx + 1, -1):
                if _los_clear(waypoints[cur_idx], waypoints[cand]):
                    nxt = cand
                    break
            pruned.append(waypoints[nxt])
            cur_idx = nxt
        waypoints = pruned

    if len(waypoints) > 24:
        step = (len(waypoints) - 1) / 23.0
        waypoints = [waypoints[int(round(k * step))] for k in range(23)] + [waypoints[-1]]
    if len(waypoints) < 2:
        gx, gz = waypoints[-1]
        waypoints.append([round(gx + (0.5 if gx + 0.5 <= hw else -0.5), 2), gz])

    dist_m = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(waypoints, waypoints[1:]))
    move_min = round(dist_m / max(1.0, float(speed_m_min)), 3)
    return {
        'waypoints': waypoints,
        'distance_m': round(dist_m, 3),
        'travel_min': move_min,
        'round_trip_min': round(load_min + unload_min + 2.0 * move_min, 3),
        'grid_routed': found,
        'origin': 'LIVE_SOLVER',
    }


def solve_capacity_bottlenecks(project: dict) -> dict:
    """Dynamically simulate the project, rank bottlenecks, and test +1 slot mitigation."""
    from industrial_twin.universal.project import simulate

    base = simulate(deepcopy(project))
    ranked = sorted(
        base.get('stations', []),
        key=lambda r: (r.get('utilization_pct', 0.0), r.get('busy_min', 0.0)),
        reverse=True,
    )
    bn_id = ranked[0]['id'] if ranked else (project['stations'][0]['id'] if project.get('stations') else None)

    counterfactual = None
    if bn_id:
        cand = deepcopy(project)
        st = next((s for s in cand['stations'] if s['id'] == bn_id), None)
        if st:
            st['positions'] = int(st.get('positions', 1)) + 1
            if bn_id in cand.get('machine_slots', {}):
                cand['machine_slots'][bn_id].append({'asset': '', 'outages': []})
            for k in ('lab_evidence', 'workcell_motion', 'workcell_handoffs', 'workcell_ports', 'workcell_coordination', 'workcell_sequences'):
                if isinstance(cand.get(k), dict):
                    cand[k].pop(bn_id, None)
            alt = simulate(cand)
            counterfactual = {
                'station': bn_id,
                'delta_delivered': alt['summary']['delivered'] - base['summary']['delivered'],
                'baseline_summary': base['summary'],
                'expanded_summary': alt['summary'],
            }

    return {
        'baseline': base['summary'],
        'bottleneck_station': bn_id,
        'ranked_stages': ranked[:8],
        'counterfactual': counterfactual,
        'origin': 'LIVE_SOLVER',
    }
