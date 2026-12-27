"""Unified CAD-to-Godot Pipeline CLI for ForgeTwin 3.0.0.

Consolidates standalone heavy-robot, fenced-cell, gantry, reference-cell, and
Foodworks equipment build/export scripts into one deterministic pipeline with:
  1. CAD/GLB procedural generation (CadQuery + Trimesh)
  2. Automated polygon/face budget decimation (--max-faces)
  3. Y-up coordinate normalization, floor contact check, and AABB collision audit
  4. Canonical asset publishing to assets/cad/glb/ and godot_factory/assets/models/
  5. SHA-256 verified asset_manifest.json emission & Godot plant profile sync
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import trimesh

ASSETS_GLB = ROOT / "assets" / "cad" / "glb"
ASSETS_STEP = ROOT / "assets" / "cad" / "step"
GODOT_MODELS = ROOT / "godot_factory" / "assets" / "models"
GODOT_DATA = ROOT / "godot_factory" / "data"
STATIC_DIR = ROOT / "src" / "industrial_twin" / "static"

HEAVY_ROBOTS = [
    ("kuka_kr210", "KUKA", "KR 210 R2700-2", 210, 2701, 6, "https://my.kuka.com/s/category/detail/0ZG1i000000boCTGAY?language=de"),
    ("kuka_kr500", "KUKA", "KR 500 R2830", 500, 2826, 6, "https://www.kuka.com/en-de/products/robot-systems/industrial-robots/kr-500-fortec"),
    ("kuka_titan", "KUKA", "KR 1000 titan", 1000, 3202, 6, "https://www.kuka.com/en-de/products/robotics-systems/industrial-robots/kr-1000-titan"),
    ("abb_irb6700", "ABB", "IRB 6700-235/2.65", 235, 2650, 6, "https://library.e.abb.com/public/3163c2167f66491d87ea19da30eab930/3HAC044265%20PS%20IRB%206700%20on%20IRC5-en.pdf"),
    ("abb_irb8700", "ABB", "IRB 8700-800/3.50", 800, 3500, 6, "https://www.abb.com/global/en/areas/robotics/products/robots/articulated-robots/large-robots/irb-8700"),
    ("fanuc_m900", "FANUC", "M-900iB/360", 360, 2655, 6, "https://www.fanuc.eu/~/media/files/pdf/products/robots/robots-datasheets-en/m-900ib/datasheet%20m-900ib-360.pdf?la=en"),
    ("fanuc_m2000", "FANUC", "M-2000iA/900L", 900, 4683, 6, "https://www.fanuc.eu/eu-en/product/robot/m-2000ia900l"),
    ("fanuc_m410", "FANUC", "M-410iC/315", 315, 3143, 4, "https://www.fanuc.eu/eu-en/product/robot/m-410ic315"),
    ("yaskawa_gp225", "Yaskawa Motoman", "GP225", 225, 2702, 6, "https://www.motoman.com/en-us/products/robots/industrial/assembly-handling/gp-series/gp225"),
    ("kawasaki_bx200l", "Kawasaki", "BX200L", 200, 2597, 6, "https://kawasakirobotics.com/products-robots/bx200l/"),
]

BRAND_COLORS = {
    "KUKA": [240, 105, 25, 255],
    "ABB": [232, 115, 52, 255],
    "FANUC": [243, 202, 34, 255],
    "Yaskawa Motoman": [40, 129, 214, 255],
    "Kawasaki": [52, 161, 104, 255],
}


def _scene_face_count(scene: trimesh.Scene) -> int:
    return int(sum(len(g.faces) for g in scene.geometry.values() if hasattr(g, "faces")))


def decimate_scene(scene: trimesh.Scene, max_faces: int) -> tuple[trimesh.Scene, bool]:
    """Deterministically decimate scene meshes exceeding max_faces."""
    total_faces = _scene_face_count(scene)
    if max_faces <= 0 or total_faces <= max_faces:
        return scene, False

    ratio = max(0.01, float(max_faces) / float(max(1, total_faces)))
    out = trimesh.Scene()
    for node_name in scene.graph.nodes_geometry:
        transform, geom_name = scene.graph[node_name]
        geom = scene.geometry[geom_name].copy()
        if hasattr(geom, "faces") and len(geom.faces) > 24:
            target = max(12, int(round(len(geom.faces) * ratio)))
            decimated = None
            for fn_name in ("simplify_quadric_decimation",):
                fn = getattr(geom, fn_name, None)
                if callable(fn):
                    try:
                        decimated = fn(face_count=target)
                    except TypeError:
                        try:
                            decimated = fn(target)
                        except Exception:
                            decimated = None
                    except Exception:
                        decimated = None
            if decimated is not None and len(getattr(decimated, "faces", [])) >= 4:
                geom = decimated
            elif len(geom.faces) > target:
                step = max(2, int(math.ceil(len(geom.faces) / target)))
                sampled_faces = geom.faces[::step]
                if len(sampled_faces) >= 4:
                    geom = trimesh.Trimesh(vertices=geom.vertices, faces=sampled_faces, process=True)
        out.add_geometry(geom, transform=transform, node_name=node_name, geom_name=geom_name)
    return out, True


def inspect_glb_geometry(glb_path: Path) -> dict:
    """Load a GLB scene and extract exact triangles, vertices, AABB bounds, and floor/mount clearance."""
    scene = trimesh.load(glb_path, force="scene")
    bounds = scene.bounds
    if bounds is None:
        mn = [0.0, 0.0, 0.0]
        mx = [0.0, 0.0, 0.0]
    else:
        mn = [round(float(v), 4) for v in bounds[0]]
        mx = [round(float(v), 4) for v in bounds[1]]
    extents = [round(mx[i] - mn[i], 4) for i in range(3)]
    verts = int(sum(len(g.vertices) for g in scene.geometry.values() if hasattr(g, "vertices")))
    faces = _scene_face_count(scene)
    is_overhead = glb_path.stem.startswith("cnc_head_")
    grounded_ok = (mn[1] >= -1.5) if is_overhead else (mn[1] >= -0.25)
    return {
        "parts": len(scene.geometry),
        "vertices": verts,
        "faces": faces,
        "bounds_min_m": mn,
        "bounds_max_m": mx,
        "extents_m": extents,
        "mount_type": "overhead_spindle" if is_overhead else "floor",
        "grounded_y": grounded_ok,
    }


def _publish_glb(name: str, raw_bytes: bytes, *, max_faces: int = 0) -> tuple[bytes, dict]:
    ASSETS_GLB.mkdir(parents=True, exist_ok=True)
    GODOT_MODELS.mkdir(parents=True, exist_ok=True)
    if max_faces > 0:
        scene = trimesh.load(trimesh.util.wrap_as_stream(raw_bytes), file_type="glb", force="scene")
        dec, changed = decimate_scene(scene, max_faces)
        if changed:
            raw_bytes = dec.export(file_type="glb")
    dst_canon = ASSETS_GLB / name
    dst_godot = GODOT_MODELS / name
    dst_canon.write_bytes(raw_bytes)
    dst_godot.write_bytes(raw_bytes)
    stats = inspect_glb_geometry(dst_canon)
    stats["sha256"] = hashlib.sha256(raw_bytes).hexdigest()
    stats["bytes"] = len(raw_bytes)
    return raw_bytes, stats


def build_fenced_heavy_robot(*, max_faces: int = 25000) -> dict:
    """Build generic 6-axis heavy robot with fenced floor workcell."""
    scene = trimesh.Scene()
    colors = {
        "orange": [224, 101, 32, 255],
        "orange2": [242, 150, 44, 255],
        "black": [40, 45, 51, 255],
        "steel": [128, 140, 147, 255],
        "light": [218, 220, 216, 255],
        "floor": [109, 115, 112, 255],
        "yellow": [245, 191, 52, 255],
        "blue": [65, 93, 118, 255],
    }

    def add(mesh, name, col, translation=None):
        mesh.visual.face_colors = colors[col]
        if translation is not None:
            mesh.apply_translation(translation)
        scene.add_geometry(mesh, node_name=name, geom_name=name)

    def box(name, pos, size, col):
        add(trimesh.creation.box(extents=size), name, col, pos)

    def ball(name, pos, r, col):
        add(trimesh.creation.icosphere(subdivisions=2, radius=r), name, col, pos)

    def rod(name, a, b, r, col):
        a = np.array(a, dtype=float)
        b = np.array(b, dtype=float)
        delta = b - a
        length = float(np.linalg.norm(delta))
        mesh = trimesh.creation.cylinder(radius=r, height=length, sections=20)
        matrix = trimesh.geometry.align_vectors([0, 0, 1], delta / length)
        mesh.apply_transform(matrix)
        add(mesh, name, col, (a + b) / 2)

    box("floor_pad", [0, -0.055, 0], [5.9, 0.11, 5.9], "floor")
    for x in (-2.85, 2.85):
        for z in (-2.85, 2.85):
            box(f"corner_post_{x}_{z}", [x, 1.45, z], [0.095, 2.9, 0.095], "steel")
    for z in (-2.85, 2.85):
        for h in (0.27, 1.35, 2.82):
            box(f"rail_z{z}_h{h}", [0, h, z], [5.65, 0.048, 0.05], "steel")
    for x in (-2.85, 2.85):
        for h in (0.27, 1.35, 2.82):
            box(f"rail_x{x}_h{h}", [x, h, 0], [0.05, 0.048, 5.65], "steel")
    for x in np.linspace(-2.75, 2.75, 16):
        for z in (-2.85, 2.85):
            box(f"mesh_front_{round(float(x), 3)}_{z}", [float(x), 1.48, z], [0.009, 2.55, 0.018], "steel")
    for z in np.linspace(-2.75, 2.75, 16):
        for x in (-2.85, 2.85):
            box(f"mesh_side_{round(float(z), 3)}_{x}", [x, 1.48, float(z)], [0.018, 2.55, 0.009], "steel")
    box("gate_frame", [2.84, 1.1, 1.25], [0.1, 2.1, 1.6], "yellow")
    box("interlock_sensor", [2.75, 1.65, 1.9], [0.14, 0.21, 0.14], "blue")
    box("e_stop_cabinet", [-2.57, 0.75, -2.38], [0.52, 1.3, 0.42], "light")
    box("control_panel", [-2.57, 1.0, -2.15], [0.45, 0.35, 0.08], "black")
    box("control_screen", [-2.57, 1.07, -2.1], [0.32, 0.18, 0.016], "blue")
    box("foundation", [0, 0.14, 0], [0.94, 0.28, 0.95], "black")
    box("turntable", [0, 0.40, 0], [0.74, 0.27, 0.74], "orange")
    ball("shoulder", [0, 0.78, 0], 0.35, "orange")
    rod("upper_arm", [0, 0.85, 0], [0.80, 1.68, 0.02], 0.26, "orange2")
    ball("elbow", [0.8, 1.68, 0.02], 0.29, "orange")
    rod("forearm", [0.8, 1.7, 0.02], [1.62, 2.17, 0.34], 0.21, "orange2")
    ball("wrist", [1.64, 2.17, 0.34], 0.205, "black")
    rod("wrist_axis", [1.64, 2.17, 0.34], [1.99, 2.12, 0.45], 0.145, "steel")
    box("gripper_base", [2.1, 2.1, 0.46], [0.20, 0.19, 0.24], "black")
    for z in (0.27, 0.64):
        box("gripper_finger_" + str(z), [2.35, 2.04, z], [0.29, 0.09, 0.07], "steel")
    box("fixture_table", [1.4, 0.45, -1.45], [1.3, 0.90, 1.1], "steel")
    box("large_workpiece", [1.4, 0.97, -1.45], [0.72, 0.21, 0.68], "orange")
    box("base_marker", [0, 0.012, 0], [0.43, 0.024, 0.43], "yellow")
    ball("tool_marker", [2.34, 2.1, 0.46], 0.05, "yellow")

    _, stats = _publish_glb("heavy_robot_fenced_reference.glb", scene.export(file_type="glb"), max_faces=max_faces)
    return {"heavy_robot_fenced_reference": stats}


def build_heavy_robot_catalog(*, max_faces: int = 25000, export_step: bool = True) -> dict:
    """Build 10 high-payload industrial arms + update canonical heavy robot catalogs."""
    import cadquery as cq
    from cadquery import exporters

    ASSETS_STEP.mkdir(parents=True, exist_ok=True)
    rows = []
    manifest_entries = {}
    for mid, brand, name, payload, reach_mm, axes, url in HEAVY_ROBOTS:
        reach = reach_mm / 1000.0
        scale = max(0.8, min(1.9, (payload / 250.0) ** 0.5))
        color = BRAND_COLORS[brand]
        scene = trimesh.Scene()
        sol = []

        def add(mesh, n, col, cad=None):
            mesh.visual.face_colors = col
            scene.add_geometry(mesh, node_name=f"{n}_{len(scene.geometry)}", geom_name=f"{n}_{len(scene.geometry)}")
            if cad is not None:
                sol.append(cad)

        def box(n, p, size, col):
            mesh = trimesh.creation.box(extents=size)
            mesh.apply_translation(p)
            sx, sy, sz = size
            x, y, z = p
            add(mesh, n, col, cq.Solid.makeBox(sx, sz, sy, cq.Vector(x - sx / 2, -z - sz / 2, y - sy / 2)) if export_step else None)

        def rod(n, a, b, r, col, step=True):
            a = np.asarray(a, dtype=float)
            b = np.asarray(b, dtype=float)
            v = b - a
            length = float(np.linalg.norm(v))
            if length <= 1e-6:
                return
            mesh = trimesh.creation.cylinder(radius=r, height=length, sections=18)
            mesh.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], v / length))
            mesh.apply_translation((a + b) * 0.5)
            solid = cq.Solid.makeCylinder(r, length, cq.Vector(a[0], -a[2], a[1]), cq.Vector(v[0], -v[2], v[1]).normalized()) if (step and export_step) else None
            add(mesh, n, col, solid)

        metal = [142, 153, 161, 255]
        trim = [45, 52, 58, 255]
        sh = np.array([0, 0.90 + 0.06 * scale, 0])
        el = np.array([reach * 0.31, 1.1 + reach * 0.31, 0])
        wr = np.array([reach * 0.72, 1.17 + reach * 0.25, 0])
        th = 0.17 + 0.085 * scale

        box("foundation", [0, 0.15, 0], [0.80 + 0.15 * scale, 0.30, 0.78 + 0.15 * scale], trim)
        rod("rotating_base", [0, 0.30, 0], [0, 0.83, 0], 0.32 + 0.07 * scale, color)
        rod("shoulder_axis", sh + [0, 0, -0.28], sh + [0, 0, 0.28], th * 1.15, trim)
        rod("upper_structural_arm", sh, el, th, color)
        rod("upper_cover", sh * 0.8 + el * 0.2, sh * 0.2 + el * 0.8, th * 0.72, metal)
        rod("elbow_joint", el + [0, 0, -0.24], el + [0, 0, 0.24], th * 0.9, trim)
        rod("forearm", el, wr, th * 0.79, color)
        rod("forearm_cover", el * 0.8 + wr * 0.2, el * 0.2 + wr * 0.8, th * 0.60, metal)
        rod("wrist_motor", wr, wr + [0.15 * scale, -0.02, 0], th * 0.6, trim)
        if axes == 4:
            tip = wr + [0.15 * scale, -0.36, 0]
            rod("pallet_tool_column", wr + [0.15 * scale, -0.02, 0], tip, th * 0.35, metal)
            rod("parallelogram_upper", sh + [0, 0.15, -0.15], el + [0, 0.15, -0.15], th * 0.12, trim)
            rod("parallelogram_forearm", el + [0, 0.15, -0.15], wr + [0, 0.15, -0.15], th * 0.12, trim)
        else:
            tip = wr + [0.42 * scale, -0.04, 0]
            rod("wrist_pitch", wr + [0.15 * scale, -0.02, 0], wr + [0.30 * scale, -0.035, 0], th * 0.42, metal)
            rod("flange", wr + [0.30 * scale, -0.035, 0], tip, th * 0.3, trim)
        box("gripper_carriage", tip + [0.10, 0, 0], [0.20, 0.15, 0.22], trim)
        for sgn in (-1, 1):
            box("gripper_finger", tip + [0.27, -0.03, 0.08 * sgn], [0.27, 0.06, 0.04], metal)
        box("counterweight", sh + [-0.20, 0.07, 0], [0.41 + 0.18 * scale, 0.35 + 0.08 * scale, 0.4], color)

        _, stats = _publish_glb(f"{mid}.glb", scene.export(file_type="glb"), max_faces=max_faces)
        if export_step and sol:
            exporters.export(cq.Compound.makeCompound(sol), str(ASSETS_STEP / f"{mid}.step"), exportType="STEP")

        cell = math.ceil(max(6.5, reach * 2 + 1.25) * 2) / 2
        rows.append({
            "id": mid, "name": f"{brand} {name}", "manufacturer": brand, "model": name,
            "payload_kg": payload, "reach_m": reach, "axes": axes, "source_url": url,
            "suggested_cell_size_m": cell, "approx_visual_parts": stats["parts"], "cad_solids": len(sol),
            "model_path": f"res://assets/models/{mid}.glb",
            "geometry_accuracy": "SCHEMATIC_ONLY", "motion_validated": False, "sha256": stats["sha256"],
        })
        manifest_entries[mid] = stats

    doc = {
        "schema": "forge-heavy-robots-v1",
        "models": rows,
        "note": "Nominal manufacturer published payload and reach, procedural shapes. No OEM CAD or safety certification.",
    }
    (STATIC_DIR / "heavy_robot_catalog_v017.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    (ROOT / "assets" / "cad" / "heavy_robot_catalog.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
    GODOT_DATA.mkdir(parents=True, exist_ok=True)
    (GODOT_DATA / "heavy_robots_v017.json").write_text(json.dumps({
        "assets": [
            {
                "id": r["id"], "name": r["name"], "category": "Heavy Robots",
                "footprint_m": [r["suggested_cell_size_m"]] * 2, "nominal_height_m": 3.7,
                "model_path": r["model_path"], "accuracy": "SCHEMATIC_ONLY",
                "payload_kg": r["payload_kg"], "reach_m": r["reach_m"], "axes": r["axes"],
            }
            for r in rows
        ]
    }, indent=2), encoding="utf-8")
    return manifest_entries


def build_overhead_gantry(*, max_faces: int = 25000, export_step: bool = True) -> dict:
    """Build manufacturer-neutral 8m x 4.5m x 2.8m overhead XYZ gantry (Y-up GLB + Z-up STEP)."""
    import cadquery as cq

    ASSETS_STEP.mkdir(parents=True, exist_ok=True)
    parts = []

    def add(name, dims, pos, color):
        obj = cq.Workplane("XY").box(*dims).translate(pos).val()
        parts.append((name, obj, color))

    steel = (0.25, 0.34, 0.39, 1.0)
    rail = (0.63, 0.71, 0.74, 1.0)
    accent = (0.03, 0.64, 0.73, 1.0)
    orange = (0.93, 0.47, 0.12, 1.0)
    for x in (-4.15, 4.15):
        for y in (-2.4, 2.4):
            add(f"Pedestal {x},{y}", (0.4, 0.44, 0.24), (x, y, 0.12), steel)
            add(f"Pillar {x},{y}", (0.23, 0.23, 3.15), (x, y, 1.75), steel)
    for y in (-2.4, 2.4):
        add(f"X girder {y}", (8.65, 0.3, 0.42), (0, y, 3.38), steel)
        add(f"X rail {y}", (8.35, 0.07, 0.09), (0, y, 3.62), rail)
        add(f"Rack drive {y}", (8.30, 0.08, 0.05), (0, y, 3.51), accent)
    for x in (-3.7, 0.0, 3.7):
        add(f"Cross brace {x}", (0.09, 4.80, 0.12), (x, 0, 3.15), steel)
    add("Y bridge", (0.34, 5.0, 0.35), (1.15, 0, 3.73), rail)
    add("Y upper rail", (0.12, 4.75, 0.09), (1.15, 0, 3.96), accent)
    add("X drive carriage", (0.8, 0.9, 0.24), (1.15, -2.33, 3.85), orange)
    add("Y carriage", (0.80, 0.8, 0.20), (1.15, 0.64, 3.91), orange)
    add("Z slide column", (0.20, 0.22, 1.68), (1.15, 0.64, 2.95), rail)
    add("End-effector carriage", (0.45, 0.43, 0.28), (1.15, 0.64, 2.13), steel)
    add("Tool mounting plate", (0.38, 0.38, 0.08), (1.15, 0.64, 1.95), accent)
    add("Cable chain spine", (0.13, 3.4, 0.12), (1.40, 0, 4.01), steel)
    for x in (-3.6, 3.6):
        for y in (-2.4, 2.4):
            add(f"Safety limit block {x},{y}", (0.14, 0.15, 0.12), (x, y, 3.73), orange)

    ass = cq.Assembly(name="ForgeTwin_Overhead_XYZ_Gantry_Reference")
    scene = trimesh.Scene()
    for idx, (name, shape, color) in enumerate(parts):
        ass.add(shape, name=f"part_{idx:02d}", color=cq.Color(*color))
        vertices, faces = shape.tessellate(0.035)
        p = np.asarray([[v.x, v.y, v.z] for v in vertices], dtype=float)
        p = np.column_stack((p[:, 0], p[:, 2], -p[:, 1]))
        mesh = trimesh.Trimesh(vertices=p, faces=np.asarray(faces, dtype=int), process=False)
        mesh.visual.vertex_colors = np.array([int(min(1, max(0, c)) * 255) for c in color]) * np.ones((len(p), 1), dtype=np.uint8)
        scene.add_geometry(mesh, geom_name=f"p{idx:03d}", node_name=name)

    if export_step:
        ass.save(str(ASSETS_STEP / "overhead_xyz_gantry_reference.step"))
    _, stats = _publish_glb("overhead_xyz_gantry_reference.glb", scene.export(file_type="glb"), max_faces=max_faces)
    return {"overhead_xyz_gantry_reference": stats}


def check_layout_collisions(profile: dict) -> list[dict]:
    """Validate exported Godot station poses against non-overlapping XY footprints."""
    from industrial_twin.fries_factory import STAGES

    size_map = {sid: (3.2, 2.4) for sid, *_ in STAGES}
    stages = profile.get("stages", [])
    overlaps = []
    for i in range(len(stages)):
        a = stages[i]
        wa, da = size_map.get(a["id"], (2.5, 2.5))
        ax, az = a["position_m"]
        for j in range(i + 1, len(stages)):
            b = stages[j]
            wb, db = size_map.get(b["id"], (2.5, 2.5))
            bx, bz = b["position_m"]
            dx = abs(ax - bx) - (wa + wb) * 0.5
            dz = abs(az - bz) - (da + db) * 0.5
            if dx < -0.15 and dz < -0.15:
                overlaps.append({"a": a["id"], "b": b["id"], "penetration_x_m": round(-dx, 3), "penetration_z_m": round(-dz, 3)})
    return overlaps


def sync_godot_profile(*, validate_collisions: bool = True) -> dict:
    """Sync live Foodworks configuration + manifest contracts to Godot data directory."""
    from tools.export_to_godot import DEFAULT_DB, DEFAULT_DEST, export

    profile = export(DEFAULT_DB, DEFAULT_DEST)
    overlaps = check_layout_collisions(profile)
    if validate_collisions and overlaps:
        raise RuntimeError(f"Godot station layout collisions detected: {overlaps}")
    return {"profile_stages": len(profile.get("stages", [])), "overlaps": overlaps}


def generate_unified_manifests(*, validate_collisions: bool = True, max_faces: int = 25000) -> dict:
    """Audit all canonical GLB assets, enforce face limits & grounding, and emit unified manifests."""
    ASSETS_GLB.mkdir(parents=True, exist_ok=True)
    GODOT_MODELS.mkdir(parents=True, exist_ok=True)

    asset_entries = {}
    collision_failures = []
    for gp in sorted(GODOT_MODELS.glob("*.glb")):
        raw = gp.read_bytes()
        if max_faces > 0:
            scene = trimesh.load(trimesh.util.wrap_as_stream(raw), file_type="glb", force="scene")
            if _scene_face_count(scene) > max_faces:
                dec, changed = decimate_scene(scene, max_faces)
                if changed:
                    raw = dec.export(file_type="glb")
                    gp.write_bytes(raw)
        canon_gp = ASSETS_GLB / gp.name
        if not canon_gp.exists() or canon_gp.read_bytes() != raw:
            canon_gp.write_bytes(raw)

        stats = inspect_glb_geometry(gp)
        if validate_collisions and not stats["grounded_y"]:
            collision_failures.append({"asset": gp.name, "bounds_min_y": stats["bounds_min_m"][1]})
        asset_entries[gp.stem] = {
            "path": f"assets/models/{gp.name}",
            "canonical_glb": f"assets/cad/glb/{gp.name}",
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "nodes": stats["parts"],
            "vertices": stats["vertices"],
            "faces": stats["faces"],
            "bounds_min_m": stats["bounds_min_m"],
            "bounds_max_m": stats["bounds_max_m"],
            "extents_m": stats["extents_m"],
            "mount_type": stats["mount_type"],
            "grounded_y": stats["grounded_y"],
            "coordinate": "Y-up, metres",
            "license": "MIT-original",
        }

    if collision_failures:
        raise RuntimeError(f"GLB grounding validation failed: {collision_failures}")

    manifest_doc = {
        "schema_version": "forgetwin-visual-geometry-v3",
        "version": "3.0.0",
        "coordinate": "Y-up, metres",
        "max_faces_budget": max_faces,
        "count": len(asset_entries),
        "assets": asset_entries,
    }
    text = json.dumps(manifest_doc, indent=2)
    (GODOT_MODELS.parent / "asset_manifest.json").write_text(text, encoding="utf-8")
    (ROOT / "assets" / "asset_manifest.json").write_text(text, encoding="utf-8")
    return manifest_doc


def run_pipeline(targets: list[str], *, max_faces: int = 25000, validate_collisions: bool = True, skip_step: bool = False) -> dict:
    run_all = "all" in targets
    summary = {"targets": targets, "max_faces": max_faces, "validate_collisions": validate_collisions}
    if run_all or "fenced-robot" in targets:
        summary["fenced_robot"] = list(build_fenced_heavy_robot(max_faces=max_faces).keys())
    if run_all or "heavy-robots" in targets:
        summary["heavy_robots"] = list(build_heavy_robot_catalog(max_faces=max_faces, export_step=not skip_step).keys())
    if run_all or "gantry" in targets:
        summary["gantry"] = list(build_overhead_gantry(max_faces=max_faces, export_step=not skip_step).keys())
    if run_all or "godot-sync" in targets or "manifests" in targets:
        summary["godot_sync"] = sync_godot_profile(validate_collisions=validate_collisions)
    manifest = generate_unified_manifests(validate_collisions=validate_collisions, max_faces=max_faces)
    summary["manifest_count"] = manifest["count"]
    return summary


def main():
    parser = argparse.ArgumentParser(description="ForgeTwin 3.0.0 unified CAD-to-Godot build & validation CLI")
    parser.add_argument("--targets", nargs="+", default=["godot-sync", "manifests"],
                        choices=["all", "heavy-robots", "fenced-robot", "gantry", "godot-sync", "manifests"])
    parser.add_argument("--max-faces", type=int, default=25000, help="Maximum triangle budget per GLB before automatic decimation")
    parser.add_argument("--validate-collisions", action="store_true", default=True)
    parser.add_argument("--no-step", action="store_true", help="Skip slow CadQuery STEP export when rebuilding GLBs")
    args = parser.parse_args()
    res = run_pipeline(args.targets, max_faces=args.max_faces, validate_collisions=args.validate_collisions, skip_step=args.no_step)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
