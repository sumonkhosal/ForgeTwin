"""CAM, CNC B-Rep STEP inspection, strategy/process labs, FreeCAD bridge, and Production Studio routes."""
from __future__ import annotations

import base64

from industrial_twin.cam import (
    cad_analyzer,
    cad_assist,
    clearance,
    freecad_bridge,
    freecad_handoff,
    nc_preflight,
    process,
    smart_planner,
    solid_verify,
    stock_sim,
    strategy,
    surface_study,
    toolpath,
    verify3d,
)
from industrial_twin.core.asset_paths import read_step_bytes
from industrial_twin.core.live_solvers import solve_cam_toolpath
from industrial_twin.core.safety_interlocks import export_gated_gcode
from industrial_twin.robotics import easy_planner

from .router import RouteRegistry

_CAD_UPLOAD_LIMIT = 3_800_000


def register(reg: RouteRegistry) -> None:
    # --- Synthetic demo STEP files & catalogs ---
    @reg.get("/api/v1/cam/demo-step")
    def _cam_demo_step(h, _q):
        raw = read_step_bytes("demonstration_pocket_plate_v022.step")
        h._json({
            "format": "step",
            "filename": "demonstration_pocket_plate_v022.step",
            "content_b64": base64.b64encode(raw).decode("ascii"),
            "origin": "FORGETWIN_SYNTHETIC_POCKET_AND_HOLE_EXAMPLE",
            "validated_for_machine": False,
        })

    @reg.get("/api/v1/cam/surface-demo")
    def _cam_surface_demo(h, _q):
        raw = read_step_bytes("demo_shallow_slope_v023.step")
        h._json({
            "format": "step",
            "filename": "demo_shallow_slope_v023.step",
            "content_b64": base64.b64encode(raw).decode("ascii"),
            "origin": "FORGETWIN_SYNTHETIC_GENTLE_SLOPE",
            "machine_ready": False,
        })

    @reg.get("/api/v1/cam/tools")
    def _cam_tools(h, _q):
        live_cam = solve_cam_toolpath()
        h._json({
            "machine": toolpath.MACHINE,
            "tools": toolpath.TOOLS,
            "sample_job": live_cam["suggested_job"],
            "origin": "LIVE_SOLVER",
            "validated_for_real_machine": False,
        })

    @reg.get("/api/v1/production-studio/example-plate")
    def _prod_example_plate(h, _q):
        raw = read_step_bytes("sample_plate_two_holes.step")
        h._json({
            "format": "step",
            "filename": "sample_plate_two_holes.step",
            "content_b64": base64.b64encode(raw).decode("ascii"),
            "origin": "ORIGINAL_SYNTHETIC_DEMO_PART",
            "machine_ready": False,
        })

    @reg.get("/api/v1/production-studio/catalog")
    def _prod_catalog(h, _q):
        h._json({
            "robots": easy_planner.CATALOG,
            "cam_formats": ["STEP", "STL"],
            "automatic_feature_support": "Restricted axis-aligned through-Z holes; operator approval required",
            "outputs_to_hardware": False,
        })

    # --- Production Studio endpoints ---
    @reg.post("/api/v1/production-studio/robot-plan")
    def _prod_robot_plan(h, d):
        h._json(easy_planner.plan_easy(d))

    @reg.post("/api/v1/production-studio/cad-inspect", max_bytes=_CAD_UPLOAD_LIMIT)
    def _prod_cad_inspect(h, d):
        h._json(cad_assist.inspect(d))

    @reg.post("/api/v1/production-studio/cam-preview")
    def _prod_cam_preview(h, d):
        h._json(cad_assist.preview_suggestion(d))

    # --- CAM toolpath, B-Rep analysis, verification, FreeCAD & gated G-code export ---
    @reg.post("/api/v1/cam/cad-analyze", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_cad_analyze(h, d):
        h._json(cad_analyzer.analyze(d))

    @reg.post("/api/v1/cam/verify-3d", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_verify_3d(h, d):
        h._json(verify3d.verify(d))

    @reg.post("/api/v1/cam/surface-study", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_surface_study(h, d):
        h._json(surface_study.surface_preview(d))

    @reg.post("/api/v1/cam/freecad-handoff", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_freecad_handoff(h, d):
        h._json(freecad_handoff.export_handoff(d))

    @reg.post("/api/v1/cam/verify-solid", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_verify_solid(h, d):
        h._json(solid_verify.compare(d))

    @reg.post("/api/v1/cam/check-clearance", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_clearance(h, d):
        h._json(clearance.screen(d))

    @reg.post("/api/v1/cam/freecad-job-draft", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_freecad_draft(h, d):
        h._json(freecad_bridge.export_bridge(d))

    @reg.post("/api/v1/cam/freecad-receipt-check", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_freecad_receipt(h, d):
        h._json(freecad_bridge.validate_receipt(d))

    @reg.post("/api/v1/cam/stock-preview")
    def _cam_stock(h, d):
        h._json(stock_sim.simulate(d))

    @reg.post("/api/v1/cam/generate")
    def _cam_generate(h, d):
        out = toolpath.run_cam(d)
        out["export_gate"] = {"post_processor_locked": True, "export_endpoint": "/api/v1/cam/export-gcode"}
        h._json(out)

    @reg.post("/api/v1/cam/export-gcode", max_bytes=_CAD_UPLOAD_LIMIT)
    def _cam_export_gcode(h, d):
        h._json(export_gated_gcode(d))

    @reg.post("/api/v1/cam/live-solve")
    def _cam_live_solve(h, d):
        h._json(
            solve_cam_toolpath(
                stock_mm=d.get("stock_mm"),
                dimensions_mm=d.get("dimensions_mm"),
                features=d.get("features"),
                safe_z_mm=float(d.get("safe_z_mm", 12.0)),
                rapid_mm_min=float(d.get("rapid_mm_min", 5000.0)),
                feed_mm_min=d.get("feed_mm_min"),
                rpm=d.get("rpm"),
                fixture_keepouts=d.get("fixture_keepouts"),
                smart_order=bool(d.get("smart_order", True)),
            )
        )

    @reg.post("/api/v1/cam/compare-strategies")
    def _cam_compare_strategies(h, d):
        h._json(strategy.compare_strategies(d))

    @reg.post("/api/v1/cam/strategy-preview")
    def _cam_strategy_preview(h, d):
        h._json(strategy.preview_variant(d))

    @reg.post("/api/v1/cam/compare-processes")
    def _cam_compare_processes(h, d):
        h._json(process.compare_processes(d))

    @reg.post("/api/v1/cam/process-preview")
    def _cam_process_preview(h, d):
        h._json(process.preview_process(d))

    @reg.post("/api/v1/cam/smart-plan")
    def _cam_smart_plan(h, d):
        h._json(smart_planner.plan_and_preview(d))

    @reg.post("/api/v1/cam/preflight")
    def _cam_preflight(h, d):
        h._json(nc_preflight.preflight(d.get("gcode"), d.get("safe_z_mm", 8)))
