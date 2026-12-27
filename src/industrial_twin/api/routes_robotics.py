"""Robotics studio, kinematics, RRT planning, gantry, accuracy, and cobot HTTP routes."""
from __future__ import annotations

from industrial_twin.core.live_solvers import solve_robot_kinematics
from industrial_twin.factory3d import motion_profile
from industrial_twin.robotics import (
    accuracy,
    cobot_paths,
    external_axis,
    gantry,
    gantry_optimizer,
    heavy_catalog,
    link_geometry,
    manufacturing,
    planning,
    safety,
    studio,
    validation,
)

from .router import RouteRegistry


def register(reg: RouteRegistry) -> None:
    # --- Robot Studio, IK, live kinematics & collision ---
    @reg.get("/api/v1/robot-studio/demo")
    def _studio_demo(h, q):
        h._json({"station": studio.demo(q.get("model", ["ur10e"])[0]), "simulated": True})

    @reg.get("/api/v1/robot-studio/library")
    def _studio_lib(h, _q):
        h._json(studio.StationLibrary(h.server.runtime.store.path).list())

    @reg.get("/api/v1/robot-studio/library/get")
    def _studio_lib_get(h, q):
        h._json(studio.StationLibrary(h.server.runtime.store.path).get(q.get("id", [""])[0]))

    @reg.post("/api/v1/robot-studio/validate", max_bytes=200_000)
    def _studio_validate(h, d):
        h._json(validation.validate_program(d))

    @reg.post("/api/v1/robot-studio/diagnostics")
    def _studio_diag(h, d):
        h._json(planning.analyse_diagnostics(d))

    @reg.post("/api/v1/robot-studio/plan-movej")
    def _studio_plan_movej(h, d):
        h._json(planning.plan_movej(d))

    @reg.post("/api/v1/robot-studio/commit-movej")
    def _studio_commit_movej(h, d):
        h._json(planning.commit_movej(d))

    @reg.post("/api/v1/robot-studio/collision")
    def _studio_collision(h, d):
        h._json(safety.analyse_program(d))

    @reg.post("/api/v1/robot-studio/target-clearance")
    def _studio_clearance(h, d):
        h._json(safety.target_clearance(d))

    @reg.post("/api/v1/robot-studio/reach-cloud")
    def _studio_reach(h, d):
        h._json(safety.reach_cloud(d))

    @reg.post("/api/v1/robot-studio/preview")
    def _studio_preview(h, d):
        h._json(studio.preview(d))

    @reg.post("/api/v1/robot-studio/live-solve")
    def _studio_live_solve(h, d):
        h._json(
            solve_robot_kinematics(
                model=d.get("model", "ur10e"),
                tag=d.get("tag", "LIVE"),
                base_frame=d.get("base_frame"),
                work_frame=d.get("work_frame"),
                tool_frame=d.get("tool_frame"),
                start_joints_rad=d.get("start_joints_rad"),
                waypoint_joints=d.get("waypoint_joints"),
                target_poses=d.get("target_poses"),
                collision_scene=d.get("collision_scene"),
                speed_rad_s=float(d.get("speed_rad_s", 0.85)),
                linear_speed_m_s=float(d.get("linear_speed_m_s", 0.10)),
                dwell_s=float(d.get("dwell_s", 0.40)),
            )
        )

    @reg.post("/api/v1/robot-studio/ik")
    def _studio_ik(h, d):
        h._json(studio.solve_target(d))

    @reg.post("/api/v1/robot-studio/library/save")
    def _studio_lib_save(h, d):
        h._json(studio.StationLibrary(h.server.runtime.store.path).save(d))

    @reg.post("/api/v1/robot-studio/library/delete")
    def _studio_lib_delete(h, d):
        h._json(studio.StationLibrary(h.server.runtime.store.path).delete(d))

    # --- Link geometry, external axis, manufacturing & gantry ---
    @reg.get("/api/v1/robot-geometry/metadata")
    def _geom_meta(h, _q):
        h._json({
            "schema": link_geometry.SCHEMA,
            "model_support": ["ur5e", "ur10e", "ur16e"],
            "collision_modes": ["UNIFORM_CAPSULES", "PER_LINK_CAPSULES", "MESH_BOUNDED_SPHERES"],
            "manufacturer_meshes_included": False,
            "safety_certified": False,
        })

    @reg.post("/api/v1/robot-geometry/pose")
    def _geom_pose(h, d):
        h._json(link_geometry.compare_pose(d))

    @reg.get("/api/v1/gantry-optimizer/relocation-demo")
    def _gantry_reloc_demo(h, _q):
        h._json(gantry_optimizer.relocation_demo())

    @reg.get("/api/v1/gantry-optimizer/demo")
    def _gantry_opt_demo(h, _q):
        h._json(gantry_optimizer.demo())

    @reg.post("/api/v1/gantry-optimizer/study")
    def _gantry_opt_study(h, d):
        h._json(gantry_optimizer.study(d))

    @reg.get("/api/v1/gantry/config")
    def _gantry_config(h, _q):
        h._json({"config": gantry.CONFIG, "sample": gantry.SAMPLE, "hardware_connected": False})

    @reg.post("/api/v1/gantry/plan")
    def _gantry_plan(h, d):
        h._json(gantry.calculate_gantry(d))

    @reg.get("/api/v1/robot-manufacturing/demo")
    def _robot_mfg_demo(h, _q):
        h._json(manufacturing.demo())

    @reg.post("/api/v1/robot-manufacturing/study")
    def _robot_mfg_study(h, d):
        h._json(manufacturing.study(d))

    @reg.get("/api/v1/robot-external-axis/demo")
    def _ext_axis_demo(h, q):
        h._json(external_axis.demo_study(q.get("kind", ["rail_x"])[0]))

    @reg.post("/api/v1/robot-external-axis/study")
    def _ext_axis_study(h, d):
        h._json(external_axis.study(d))

    @reg.post("/api/v1/robot-external-axis/placements")
    def _ext_axis_placements(h, d):
        h._json(external_axis.placement_sweep(d))

    # --- Cobots, heavy catalog, accuracy, bridge cells & motion profile ---
    @reg.get("/api/v1/cobots/catalog")
    def _cobots_catalog(h, _q):
        h._json(h.server.cobot_models.catalog())

    @reg.get("/api/v1/cobots/model")
    def _cobots_model(h, q):
        raw = h.server.cobot_models.model_bytes(q.get("id", [""])[0])
        if raw is None:
            h._error("No original CAD imported for this model", 404)
            return
        h._headers("model/gltf-binary", len(raw))
        h.wfile.write(raw)

    @reg.post("/api/v1/cobots/import", max_bytes=26_000_000)
    def _cobots_import(h, d):
        h._json(h.server.cobot_models.import_b64(d))

    @reg.get("/api/v1/heavy-robots")
    def _heavy_robots(h, _q):
        h._json(heavy_catalog.catalog())

    @reg.get("/api/v1/robot-accuracy/sources")
    def _acc_sources(h, _q):
        h._json(accuracy.sources())

    @reg.get("/api/v1/robot-accuracy/profile")
    def _acc_profile(h, q):
        h._json(accuracy.profile_data(q.get("model_id", [""])[0]))

    @reg.post("/api/v1/robot-accuracy/pose")
    def _acc_pose(h, d):
        h._json(accuracy.compute(d))

    @reg.post("/api/v1/robot-accuracy/urdf-inspect", max_bytes=280_000)
    def _acc_urdf(h, d):
        h._json(accuracy.inspect_urdf(d.get("urdf_text")))

    @reg.get("/api/v1/robotcells")
    def _robotcells(h, _q):
        h._json(h.server.runtime.robot_bridge.cells(h.server.runtime.world3d.scene()["assets"]))

    @reg.get("/api/v1/robotcells/latest")
    def _robotcells_latest(h, q):
        res = h.server.runtime.robot_bridge.get(
            workspace=q.get("workspace", [None])[0],
            asset_id=q.get("asset_id", [None])[0],
        )
        h._json(res or {"error": "No saved trajectory"})

    @reg.get("/api/v1/robotcells/export")
    def _robotcells_export(h, q):
        h._json(h.server.runtime.robot_bridge.document(q.get("workspace", ["godot"])[0]))

    @reg.post("/api/v1/robotcells/select")
    def _robotcells_select(h, d):
        h._json(h.server.runtime.robot_bridge.choose(d.get("plan_id"), d.get("strategy")))

    @reg.get("/api/v1/robotpaths/sample")
    def _robotpaths_sample(h, q):
        model = q.get("model", ["ur10e"])[0]
        if model not in cobot_paths.ROBOT_MODELS:
            raise ValueError("Unsupported cobot model")
        h._json({
            "start_joints_rad": list(cobot_paths.DEFAULT_START),
            "start_tcp_m": cobot_paths.frames(cobot_paths.DEFAULT_START, model)["tcp_m"],
            "default_target_m": cobot_paths.frames(cobot_paths.DEFAULT_FINISH, model)["tcp_m"],
            "origin": "SYNTHETIC",
            "robot": model.upper() + " DH; demo limits",
            "model": model,
            "models": list(cobot_paths.ROBOT_MODELS),
        })

    @reg.post("/api/v1/robotpaths/plan")
    def _robotpaths_plan(h, d):
        h._json(h.server.runtime.robot_bridge.calculate(d, h.server.runtime.world3d.scene()["assets"]))

    @reg.get("/api/v1/motion/reference")
    def _motion_ref(h, _q):
        h._json({
            "schema_version": motion_profile.SCHEMA,
            "points_m": motion_profile.DEFAULT_WAYPOINTS,
            "origin": "SIMULATED_ONLY",
        })

    @reg.post("/api/v1/motion/profile")
    def _motion_profile(h, d):
        h._json(motion_profile.profile(d))
