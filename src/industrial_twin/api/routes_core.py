"""Core runtime, simulation, replay, 3D hall, factory motion, and unified station HTTP routes."""
from __future__ import annotations

import csv
from importlib import resources
import io
import json

from industrial_twin.core.safety_interlocks import export_robot_controller_program
from industrial_twin.enterprise import automotive_factory, fries_factory
from industrial_twin.factory3d import (
    engineering,
    factory_motion,
    fleet,
    godot_export,
    interference,
    performance,
    unified_station,
    world,
)

from .router import RouteRegistry


def register(reg: RouteRegistry) -> None:
    reg.set_prefix_limit("/api/v1/unified-station/", 500_000)

    # --- Runtime, telemetry, replay, scenarios, layout & notes ---
    @reg.get("/api/v1/health")
    def _health(h, _q):
        h._json({"healthy": True, "run_id": h.server.runtime.state()["run_id"], "pilot_only": True})

    @reg.get("/api/v1/metadata")
    def _metadata(h, _q):
        h._json(h.server.runtime.metadata())

    @reg.get("/api/v1/state")
    def _state(h, _q):
        h._json(h.server.runtime.state())

    @reg.get("/api/v1/events")
    def _events(h, q):
        h._json(
            h.server.runtime.events(
                limit=h._num(q, "limit", 80, 1000),
                after_seq=h._num(q, "after_seq", 0),
            )
        )

    @reg.get("/api/v1/events.csv")
    def _events_csv(h, _q):
        events = h.server.runtime.events(1000)["events"]
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["event_id", "run_id", "seq", "virtual_time_s", "event_type", "asset_id", "origin", "payload_json"])
        for e in events:
            writer.writerow(
                [e[k] for k in ("event_id", "run_id", "seq", "virtual_time_s", "event_type", "asset_id", "origin")]
                + [json.dumps(e["payload"], sort_keys=True)]
            )
        body = stream.getvalue().encode("utf-8")
        h._headers(
            "text/csv; charset=utf-8",
            len(body),
            extra={"Content-Disposition": "attachment; filename=pilot_events.csv"},
        )
        h.wfile.write(body)

    @reg.get("/api/v1/report/run")
    def _report_run(h, q):
        h._json(h.server.runtime.run_report(q.get("run_id", [None])[0]))

    @reg.get("/api/v1/runs")
    def _runs(h, _q):
        h._json(h.server.runtime.runs())

    @reg.get("/api/v1/runs/compare")
    def _runs_compare(h, q):
        h._json(h.server.runtime.compare_runs(q.get("ids", [""])[0].split(",")))

    @reg.get("/api/v1/evidence.zip")
    def _evidence_zip(h, q):
        payload = h.server.runtime.export_evidence(q.get("run_id", [None])[0])
        h._headers(
            "application/zip",
            len(payload),
            extra={"Content-Disposition": "attachment; filename=forgetwin-evidence.zip"},
        )
        h.wfile.write(payload)

    @reg.get("/api/v1/replay/bounds")
    def _replay_bounds(h, q):
        h._json(h.server.runtime.replay_bounds(q.get("run_id", [None])[0]))

    @reg.get("/api/v1/replay")
    def _replay(h, q):
        result = h.server.runtime.replay(h._num(q, "at_s", 0), q.get("run_id", [None])[0])
        h._json(result if result is not None else {"error": "No snapshot"}, 200 if result is not None else 404)

    @reg.get("/api/v1/trace/part")
    def _trace_part(h, q):
        h._json(h.server.runtime.trace(q.get("part_id", [""])[0], q.get("run_id", [None])[0]))

    @reg.get("/api/v1/hybrid/compare")
    def _hybrid_compare(h, q):
        h._json(h.server.runtime.compare(h._num(q, "steps", 180, 1200)))

    @reg.get("/api/v1/commissioning/tests")
    def _commissioning(h, _q):
        h._json(h.server.runtime.commissioning())

    @reg.get("/api/v1/planner/route")
    def _planner_route(h, q):
        h._json(h.server.runtime.route(q.get("start", ["dock"])[0], q.get("end", ["output_buffer"])[0]))

    @reg.get("/api/v1/scenarios")
    def _scenarios(h, _q):
        h._json(h.server.runtime.scenario_catalog())

    @reg.get("/api/v1/scenarios/library")
    def _scenarios_lib(h, _q):
        h._json(h.server.runtime.templates())

    @reg.get("/api/v1/scenarios/study")
    def _scenarios_study_get(h, q):
        h._json(h.server.runtime.study(h._num(q, "horizon_s", 360, 3600)))

    @reg.get("/api/v1/layout")
    def _layout(h, _q):
        h._json(h.server.runtime.layout())

    @reg.get("/api/v1/notes")
    def _notes(h, q):
        h._json(h.server.runtime.notes(q.get("run_id", [None])[0]))

    @reg.post("/api/v1/simulation/action")
    def _sim_action(h, d):
        h._json(h.server.runtime.action(d.get("action"), d.get("steps", 1)))

    @reg.post("/api/v1/simulation/speed")
    def _sim_speed(h, d):
        h._json(h.server.runtime.set_interval(d.get("interval_s")))

    @reg.post("/api/v1/simulation/fault")
    def _sim_fault(h, d):
        h._json(h.server.runtime.fault(d.get("fault"), d.get("enabled")))

    @reg.post("/api/v1/scenarios/apply")
    def _scenarios_apply(h, d):
        h._json(h.server.runtime.apply_scenario(d.get("preset", "balanced"), d.get("overrides")))

    @reg.post("/api/v1/scenarios/study")
    def _scenarios_study_post(h, d):
        h._json(h.server.runtime.study(d.get("horizon_s", 600), d.get("overrides")))

    @reg.post("/api/v1/scenarios/library/save")
    def _scenarios_save(h, d):
        h._json(h.server.runtime.save_template(d.get("name"), d.get("description", ""), d.get("configuration")))

    @reg.post("/api/v1/scenarios/library/delete")
    def _scenarios_delete(h, d):
        h._json(h.server.runtime.delete_template(d.get("template_id")))

    @reg.post("/api/v1/layout/save")
    def _layout_save(h, d):
        h._json(h.server.runtime.save_layout(d.get("positions"), d.get("expected_revision")))

    @reg.post("/api/v1/layout/reset")
    def _layout_reset(h, d):
        h._json(h.server.runtime.reset_layout(d.get("expected_revision")))

    @reg.post("/api/v1/notes/add")
    def _notes_add(h, d):
        h._json(h.server.runtime.add_note(d.get("note"), d.get("severity", "info"), d.get("run_id"), d.get("at_s")))

    @reg.post("/api/v1/notes/delete")
    def _notes_delete(h, d):
        h._json(h.server.runtime.delete_note(d.get("run_id"), d.get("note_id")))

    # --- 3D hall world ---
    @reg.get("/api/v1/world3d")
    def _world3d(h, _q):
        h._json(h.server.runtime.world3d.scene())

    @reg.get("/api/v1/world3d/route")
    def _world3d_route_get(h, q):
        h._json(
            world.astar_route(
                h.server.runtime.world3d.scene()["assets"],
                q.get("from", ["dock"])[0],
                q.get("to", ["packout"])[0],
            )
        )

    @reg.post("/api/v1/world3d/save")
    def _world3d_save(h, d):
        h._json(h.server.runtime.world3d.save(d.get("assets"), d.get("expected_revision")))

    @reg.post("/api/v1/world3d/route")
    def _world3d_route_post(h, d):
        assets = d.get("assets", h.server.runtime.world3d.scene()["assets"])
        world.WorldWorkspace._validated_assets(assets)
        h._json(world.astar_route(assets, d.get("from"), d.get("to")))

    @reg.post("/api/v1/world3d/reset")
    def _world3d_reset(h, d):
        h._json(h.server.runtime.world3d.reset(d.get("expected_revision")))

    @reg.post("/api/v1/world3d/robot/solve")
    def _world3d_robot_solve(h, d):
        h._json(world.solve_arm(d.get("target"), d.get("current")))

    # --- Engineering studies & Foodworks (fries) ---
    @reg.get("/api/v1/fries")
    def _fries(h, q):
        h._json(h.server.runtime.fries.scene(h._num(q, "time_s", 3600, 86400)))

    @reg.get("/api/v1/fries/compare")
    def _fries_compare_get(h, _q):
        h._json(fries_factory.compare_scenarios(h.server.runtime.fries.scene()["config"]))

    @reg.post("/api/v1/fries/evaluate")
    def _fries_eval(h, d):
        h._json(fries_factory.analyze(d.get("config"), d.get("time_s", 3600)))

    @reg.post("/api/v1/fries/compare")
    def _fries_compare_post(h, d):
        h._json(fries_factory.compare_scenarios(d.get("config")))

    @reg.post("/api/v1/fries/staffing")
    def _fries_staffing(h, d):
        h._json(fries_factory.staffing_study(d.get("config"), d.get("budget", 5)))

    @reg.post("/api/v1/fries/save")
    def _fries_save(h, d):
        h._json(h.server.runtime.fries.save(d.get("config"), d.get("expected_revision")))

    @reg.post("/api/v1/fries/reset")
    def _fries_reset(h, d):
        h._json(h.server.runtime.fries.reset(d.get("expected_revision")))

    @reg.get("/api/v1/engineering/catalog")
    def _eng_catalog(h, _q):
        h._json(engineering.equipment_catalog())

    @reg.get("/api/v1/engineering/staffing")
    def _eng_staffing(h, q):
        cfg = h.server.runtime.fries.scene()["config"]
        h._json(
            engineering.staffing_model(
                cfg,
                float(q.get("demand", ["1"])[0]),
                float(q.get("hours", ["8"])[0]),
                h._num(q, "break_min", 45, 120),
            )
        )

    @reg.get("/api/v1/engineering/discrete")
    def _eng_discrete(h, q):
        cfg = h.server.runtime.fries.scene()["config"]
        h._json(
            engineering.discrete_shift(
                cfg,
                float(q.get("hours", ["1"])[0]),
                float(q.get("batch_kg", ["100"])[0]),
            )
        )

    @reg.get("/api/v1/engineering/thermal")
    def _eng_thermal(h, q):
        sid = q.get("stage", ["fryer"])[0]
        if sid not in fries_factory.THERMAL:
            raise ValueError("Unrecognized thermal stage")
        target = h.server.runtime.fries.scene()["config"]["targets_c"][sid]
        h._json(
            engineering.thermal_pid_demo(
                target,
                35.0 if target > 20 else 0.0,
                h._num(q, "seconds", 360, 7200),
                cooling=target < 20,
            )
        )

    @reg.get("/api/v1/engineering/summary")
    def _eng_summary(h, _q):
        scene = h.server.runtime.fries.scene()
        h._json({
            "origin": "SIMULATED",
            "process": scene["summary"],
            "staffing": engineering.staffing_model(scene["config"]),
            "schema_version": "forgetwin-engineering-v2",
        })

    @reg.get("/api/v1/engineering/fleet")
    def _eng_fleet(h, _q):
        h._json(fleet.virtual_factory_route())

    # --- Automotive showcase ---
    @reg.get("/api/v1/automotive")
    def _automotive(h, q):
        h._json(h.server.runtime.automotive.scene(float(q.get("time_s", ["360"])[0])))

    @reg.get("/api/v1/automotive/default")
    def _automotive_default(h, _q):
        h._json(automotive_factory.analyze())

    @reg.post("/api/v1/automotive/evaluate")
    def _automotive_eval(h, d):
        h._json(automotive_factory.analyze(d.get("config"), time_s=d.get("time_s", 360)))

    @reg.post("/api/v1/automotive/save")
    def _automotive_save(h, d):
        h._json(h.server.runtime.automotive.save(d.get("config"), d.get("expected_revision")))

    @reg.post("/api/v1/automotive/reset")
    def _automotive_reset(h, d):
        h._json(h.server.runtime.automotive.reset(d.get("expected_revision")))

    # --- Factory motion & Godot export ---
    @reg.get("/api/v1/factory-motion/demo")
    def _factory_motion_demo(h, _q):
        h._json(factory_motion.demo_with_axis())

    @reg.post("/api/v1/factory-motion/compile", max_bytes=700_000)
    def _factory_motion_compile(h, d):
        h._json(factory_motion.compile_factory_motion(d))

    @reg.post("/api/v1/factory-motion/interference", max_bytes=3_500_000)
    def _factory_motion_interference(h, d):
        h._json(interference.verify_factory_motion(d))

    @reg.post("/api/v1/factory-motion/godot-export", max_bytes=3_500_000)
    def _factory_motion_godot(h, d):
        h._json(godot_export.export_godot_motion(d))

    @reg.post("/api/v1/factory-motion/performance", max_bytes=3_500_000)
    def _factory_motion_perf(h, d):
        h._json(performance.analyse_factory(d))

    # --- Unified workcell station & safety-gated controller export ---
    @reg.get("/api/v1/unified-station/model-demo")
    def _unified_model_demo(h, _q):
        sample = resources.files("industrial_twin").joinpath("static", "synthetic_model_manifest_v044.json").read_text(
            encoding="utf-8"
        )
        h._json(json.loads(sample))

    @reg.get("/api/v1/unified-station/demo")
    def _unified_demo(h, _q):
        h._json(unified_station.default_station())

    @reg.get("/api/v1/unified-station/capabilities")
    def _unified_caps(h, _q):
        h._json({
            "milestones": unified_station.CAPABILITIES,
            "processes": unified_station.process_catalog(),
            "hardware_output": False,
        })

    @reg.post("/api/v1/unified-station/evaluate")
    def _unified_eval(h, d):
        h._json(unified_station.evaluate(d.get("station"), include_trajectory=bool(d.get("include_trajectory", True))))

    @reg.post("/api/v1/unified-station/schedule")
    def _unified_schedule(h, d):
        h._json(unified_station.schedule_tasks(d.get("station")))

    @reg.post("/api/v1/unified-station/calibrate")
    def _unified_calibrate(h, d):
        h._json(unified_station.calibrate_translation(d))

    @reg.post("/api/v1/unified-station/draft")
    def _unified_draft(h, d):
        if d.get("machine_executable") or d.get("export_mode") == "controller" or d.get("safety_interlock") is not None:
            h._json(export_robot_controller_program(d))
            return
        out = unified_station.draft_export(d.get("station"))
        out["post_processor_locked"] = True
        h._json(out)

    @reg.post("/api/v1/unified-station/export-controller")
    def _unified_export_ctrl(h, d):
        h._json(export_robot_controller_program(d))

    @reg.post("/api/v1/unified-station/check")
    def _unified_check(h, d):
        station = unified_station.validate_station(d.get("station"))
        h._json({"station": station, "world_poses": unified_station.world_poses(station), "hardware_output": False})
