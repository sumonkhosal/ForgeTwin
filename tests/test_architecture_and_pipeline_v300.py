"""Architecture, unified CAD-to-Godot pipeline, docs, and live-solver tolerance tests (v3.0.0)."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from industrial_twin.cobot_paths import LIMITS, frames
from industrial_twin.live_solvers import (
    solve_agv_routing,
    solve_cam_toolpath,
    solve_capacity_bottlenecks,
    solve_robot_kinematics,
)
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer
from industrial_twin.universal_assets import unpack
from tools.cad_godot_pipeline import check_layout_collisions, decimate_scene, inspect_glb_geometry


class RepositoryArchitectureTests(unittest.TestCase):
    def test_single_semantic_version_and_lfs_config(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = "3.0.0"', pyproject)
        gitattr = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        for ext in ("*.step", "*.obj", "*.glb", "*.png", "*.mp4"):
            self.assertIn(f"{ext} filter=lfs", gitattr)
        self.assertTrue((ROOT / ".gitignore").exists())

    def test_no_legacy_version_sprawl_or_stub_txt_logs(self):
        bad_prefixes = ("examples_v", "previews", "verification_v")
        top_names = {p.name for p in ROOT.iterdir()}
        for name in top_names:
            self.assertFalse(name.startswith(bad_prefixes), f"Legacy directory still present: {name}")
        for forbidden in ("cad_source", "reference_cad", "gantry_cad", "build_heavy_robot_v015.py", "build_heavy_robots_v017.py"):
            self.assertNotIn(forbidden, top_names)
        self.assertEqual(list(ROOT.glob("*.txt")), [])
        self.assertEqual(list(ROOT.glob("ENTERPRISE_*")), [])
        godot_assets = ROOT / "godot_factory" / "assets"
        for legacy in ("baseline_v06", "baseline_v07", "reference_v010", "heavy_robots_v017", "industry_catalog", "modules"):
            self.assertFalse((godot_assets / legacy).exists(), f"Legacy Godot asset folder still present: {legacy}")

    def test_unified_documentation_tree(self):
        docs_dir = ROOT / "docs"
        for name in (
            "README.md",
            "USER_GUIDE.md",
            "CAM_AND_CNC.md",
            "ROBOTICS_AND_WORKCELLS.md",
            "ENTERPRISE_AND_SIMULATION.md",
            "GODOT_AND_CAD_PIPELINE.md",
            "SAFETY_INTERLOCKS.md",
            "CHANGELOG.md",
        ):
            p = docs_dir / name
            self.assertTrue(p.exists(), f"Missing unified doc: {name}")
            self.assertGreater(p.stat().st_size, 200)

    def test_domain_subpackages_and_compat_aliases(self):
        import industrial_twin
        from industrial_twin.api.server import ROUTES, TwinHTTPServer as ApiServer
        from industrial_twin.cam import toolpath as cam_toolpath
        from industrial_twin.robotics import studio as robot_studio

        self.assertEqual(industrial_twin.__version__, "3.0.0")
        pkg_root = ROOT / "src" / "industrial_twin"
        expected_domains = {"analytics", "api", "cam", "core", "enterprise", "factory3d", "robotics", "universal"}
        actual_dirs = {p.name for p in pkg_root.iterdir() if p.is_dir() and not p.name.startswith("_")}
        self.assertTrue(expected_domains.issubset(actual_dirs))
        root_py = {p.name for p in pkg_root.glob("*.py")}
        self.assertEqual(root_py, {"__init__.py", "__main__.py", "_compat.py"})

        # Legacy flat imports resolve to the exact canonical module object (identity, not copy)
        import industrial_twin.cam_v013 as legacy_cam
        import industrial_twin.robot_studio_v028 as legacy_studio
        import industrial_twin.server as legacy_server

        self.assertIs(legacy_cam, cam_toolpath)
        self.assertIs(legacy_studio, robot_studio)
        self.assertIs(legacy_server.TwinHTTPServer, ApiServer)

        # Declarative API route registry preserves full GET/POST surface
        desc = ROUTES.describe()
        self.assertEqual(len(desc["GET"]), 81)
        self.assertEqual(len(desc["POST"]), 155)


class CadToGodotPipelineTests(unittest.TestCase):
    def test_unified_manifest_hashes_and_face_budget(self):
        godot_manifest = json.loads((ROOT / "godot_factory" / "assets" / "asset_manifest.json").read_text(encoding="utf-8"))
        canon_manifest = json.loads((ROOT / "assets" / "asset_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(godot_manifest, canon_manifest)
        self.assertEqual(godot_manifest["version"], "3.0.0")
        self.assertGreaterEqual(godot_manifest["count"], 95)

        budget = godot_manifest["max_faces_budget"]
        for name, entry in godot_manifest["assets"].items():
            self.assertLessEqual(entry["faces"], budget, f"{name} exceeds polygon budget")
            self.assertTrue(entry["grounded_y"], f"{name} failed Y-up clearance")
            gp = ROOT / "godot_factory" / entry["path"]
            cp = ROOT / entry["canonical_glb"]
            self.assertTrue(gp.exists() and cp.exists())
            self.assertEqual(hashlib.sha256(gp.read_bytes()).hexdigest(), entry["sha256"])

    def test_automated_decimation_reduces_face_count(self):
        sphere = trimesh.creation.icosphere(subdivisions=4, radius=0.5)
        scene = trimesh.Scene({"sphere": sphere})
        orig_faces = len(sphere.faces)
        self.assertGreater(orig_faces, 1000)
        dec_scene, changed = decimate_scene(scene, max_faces=400)
        self.assertTrue(changed)
        dec_faces = sum(len(g.faces) for g in dec_scene.geometry.values())
        self.assertLessEqual(dec_faces, 450)
        self.assertGreaterEqual(dec_faces, 4)

    def test_layout_collision_checker_detects_overlap_and_clears_profile(self):
        profile = json.loads((ROOT / "godot_factory" / "data" / "factory_profile.json").read_text(encoding="utf-8"))
        self.assertEqual(check_layout_collisions(profile), [])
        bad_profile = {
            "stages": [
                {"id": "wash", "position_m": [0.0, 0.0]},
                {"id": "fryer", "position_m": [0.4, 0.2]},
            ]
        }
        overlaps = check_layout_collisions(bad_profile)
        self.assertEqual(len(overlaps), 1)
        self.assertEqual({overlaps[0]["a"], overlaps[0]["b"]}, {"wash", "fryer"})

    def test_heavy_robot_glb_grounding_tolerance(self):
        stats = inspect_glb_geometry(ROOT / "assets" / "cad" / "glb" / "heavy_robot_fenced_reference.glb")
        self.assertTrue(stats["grounded_y"])
        self.assertGreater(stats["extents_m"][1], 2.5)


class LiveSolverToleranceTests(unittest.TestCase):
    def test_robot_kinematics_fk_tolerance_and_rrt_detour(self):
        res_ur10 = solve_robot_kinematics(model="ur10e", tag="LIVE_T1")
        self.assertEqual(res_ur10["origin"], "LIVE_SOLVER")
        self.assertEqual(res_ur10["preview"]["status"], "PREVIEWED")
        for sample in res_ur10["preview"]["trajectory"]:
            q = sample["joints_rad"]
            for axis, (val, (lo, hi)) in enumerate(zip(q, LIMITS)):
                self.assertGreaterEqual(val, lo - 1e-6, f"Joint {axis+1} under limit")
                self.assertLessEqual(val, hi + 1e-6, f"Joint {axis+1} over limit")
            fk_tcp = frames(q, "ur10e")["tcp_m"]
            for c0, c1 in zip(fk_tcp, sample["tcp_world_m"]):
                self.assertAlmostEqual(c0, c1, delta=1e-4)

        res_ur5 = solve_robot_kinematics(model="ur5e", tag="LIVE_T2")
        self.assertNotEqual(res_ur10["preview"]["duration_s"], res_ur5["preview"]["duration_s"])

    def test_cam_toolpath_scales_dynamically_with_stock_dimensions(self):
        small = solve_cam_toolpath(stock_mm=[120, 80, 15])
        large = solve_cam_toolpath(stock_mm=[240, 160, 25])
        self.assertEqual(small["origin"], "LIVE_SOLVER")
        self.assertTrue(small["nc_preflight"]["syntax_subset_passed"])
        self.assertTrue(large["nc_preflight"]["syntax_subset_passed"])
        self.assertGreater(large["motion_distance_mm"], small["motion_distance_mm"])
        self.assertGreater(large["estimated_cycle_s"], small["estimated_cycle_s"])

    def test_agv_astar_routing_avoids_blocking_obstacle(self):
        plant = {"id": "p1", "width": 30.0, "depth": 20.0}
        obstacle = {
            "id": "press_1",
            "type": "press",
            "name": "Stamping Press",
            "x": 0.0,
            "z": 0.0,
            "yaw": 0.0,
            "params": {"width": 6.0, "depth": 6.0, "height": 3.0},
        }
        route = solve_agv_routing(plant, [obstacle], (-9.0, 0.0), (9.0, 0.0))
        self.assertTrue(route["grid_routed"])
        self.assertEqual(route["origin"], "LIVE_SOLVER")
        self.assertTrue(2 <= len(route["waypoints"]) <= 24)
        self.assertGreater(route["distance_m"], 18.0)  # longer than straight-line 18m due to detour
        for p0, p1 in zip(route["waypoints"], route["waypoints"][1:]):
            steps = max(4, int(math.ceil(math.hypot(p1[0] - p0[0], p1[1] - p0[1]) * 10)))
            for k in range(steps + 1):
                f = k / steps
                x = p0[0] + (p1[0] - p0[0]) * f
                z = p0[1] + (p1[1] - p0[1]) * f
                self.assertFalse(-3.0 < x < 3.0 and -3.0 < z < 3.0, f"AGV segment intersects press at ({x:.2f}, {z:.2f})")

    def test_capacity_bottleneck_live_counterfactual_and_http(self):
        raw = json.loads((ROOT / "src" / "industrial_twin" / "static" / "universal_pulseforge.json").read_text(encoding="utf-8"))
        proj = unpack(raw)
        study = solve_capacity_bottlenecks(proj)
        self.assertEqual(study["origin"], "LIVE_SOLVER")
        self.assertTrue(study["bottleneck_station"])
        self.assertGreaterEqual(len(study["ranked_stages"]), 1)

        with tempfile.TemporaryDirectory() as tmp:
            rt = Runtime(str(Path(tmp) / "live.sqlite3"), auto_start=False)
            srv = TwinHTTPServer(("127.0.0.1", 0), rt, None)
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            base = f"http://127.0.0.1:{srv.server_port}"
            try:
                with urlopen(base + "/cad_models/cnc_vertical_reference.glb", timeout=15) as r:
                    self.assertEqual(r.status, 200)
                    self.assertEqual(r.read(4), b"glTF")
                with urlopen(base + "/api/v1/cam/demo-step", timeout=15) as r:
                    self.assertTrue(json.load(r)["content_b64"])
                req = Request(
                    base + "/api/v1/universal/bottlenecks",
                    data=json.dumps({"project": proj}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req, timeout=20) as r:
                    res = json.load(r)
                    self.assertEqual(res["origin"], "LIVE_SOLVER")
                    self.assertEqual(res["bottleneck_station"], study["bottleneck_station"])
            finally:
                srv.shutdown()
                srv.server_close()
                th.join(timeout=4)
                rt.close()


if __name__ == "__main__":
    unittest.main()
