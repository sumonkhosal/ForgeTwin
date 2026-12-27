"""Universal Project Builder, Auto-Plan, DES, workcell & release HTTP routes."""
from __future__ import annotations

from importlib import resources
import json

from industrial_twin.core.live_solvers import solve_capacity_bottlenecks
from industrial_twin.universal import (
    assembly,
    assets as universal_assets,
    autolayout,
    coordination,
    detail,
    enterprise as universal_enterprise,
    factory_planner,
    flow_layout,
    geometry,
    handoffs,
    kinematics,
    lab_evidence,
    layout_audit,
    ports,
    project as universal_project,
    qualification,
    release as universal_release,
    requirements,
    sequence,
    spatial,
    workcell_motion,
    workcells,
)

from .router import RouteRegistry, with_network_lock

_REFERENCE_PROJECTS = frozenset({
    "classic",
    "survey",
    "pulseforge",
    "pulseforge_handling",
    "classic_layout",
    "survey_layout",
})


def _unpack_and_respond(h, raw_data, fn, *, pack_project: bool = False) -> None:
    data = universal_assets.unpack(raw_data)
    result = fn(data)
    if result is None:
        return
    if pack_project and h.headers.get("X-ForgeTwin-Asset-Package") == "1":
        h._json(universal_assets.pack(result))
    else:
        h._json(result)


def register(reg: RouteRegistry) -> None:
    reg.set_prefix_limit("/api/v1/universal/", universal_assets.REQUEST_LIMIT)

    def upost(path: str, *, pack_project: bool = False):
        def decorator(fn):
            @reg.post(path)
            def _wrapped(h, raw):
                _unpack_and_respond(h, raw, lambda d: fn(h, d), pack_project=pack_project)

            return fn

        return decorator

    # --- Schema, catalogs & references ---
    @reg.get("/api/v1/universal/schema")
    def _schema(h, _q):
        h._json(universal_project.schema())

    @reg.get("/api/v1/universal/equipment-library")
    def _equip_lib_get(h, q):
        key = q.get("id", [None])[0]
        lib = h.server.equipment_library
        h._json(lib.get(key) if key is not None else lib.list())

    @reg.get("/api/v1/universal/catalog")
    def _catalog(h, _q):
        h._json(geometry.catalog())

    @reg.get("/api/v1/universal/mesh-catalog")
    def _mesh_catalog(h, _q):
        root = resources.files("industrial_twin").joinpath("static")
        rows = json.loads(root.joinpath("universal_mesh_catalog_v142.json").read_text(encoding="utf8"))
        rows.update(json.loads(root.joinpath("universal_mesh_catalog_v150.json").read_text(encoding="utf8")))
        rows.update(json.loads(root.joinpath("universal_mesh_catalog_v197.json").read_text(encoding="utf8")))
        h._json(rows)

    @reg.get("/api/v1/universal/product-catalog")
    def _product_catalog(h, _q):
        text = resources.files("industrial_twin").joinpath("static", "universal_product_catalog_v180.json").read_text(
            encoding="utf8"
        )
        h._json(json.loads(text))

    @reg.get("/api/v1/universal/reference")
    def _reference(h, q):
        name = q.get("name", [""])[0]
        if name not in _REFERENCE_PROJECTS:
            raise ValueError("Unknown reference project")
        text = resources.files("industrial_twin").joinpath("static", f"universal_{name}.json").read_text(
            encoding="utf8"
        )
        h._json(json.loads(text))

    # --- Validate & simulate ---
    @upost("/api/v1/universal/validate")
    def _validate(_h, d):
        proj = d.get("project")
        spatial.resolve_spatial(proj, universal_project.validate(proj))
        return {"valid": True}

    @upost("/api/v1/universal/run")
    def _run(h, d):
        with_network_lock(h, lambda: universal_project.simulate(d.get("project")))
        return None

    # --- Handoffs, spatial ports, coordination, sequence, workcell motion & lab evidence ---
    @upost("/api/v1/universal/handoff-preview")
    def _handoff_preview(_h, d):
        return handoffs.preview(
            d.get("project"), d.get("station"), d.get("mode"),
            d.get("load_min"), d.get("unload_min"), d.get("assumption"),
        )

    @upost("/api/v1/universal/handoff-apply", pack_project=True)
    def _handoff_apply(_h, d):
        return handoffs.apply(d.get("project"), d.get("candidate"))

    @upost("/api/v1/universal/handoff-remove", pack_project=True)
    def _handoff_remove(_h, d):
        return handoffs.delete(d.get("project"), d.get("station"))

    @upost("/api/v1/universal/spatial-handoff-preview")
    def _spatial_handoff_preview(_h, d):
        return ports.preview(
            d.get("project"), d.get("station"),
            d.get("pickup_xy"), d.get("dropoff_xy"),
            d.get("shared_staging_id"), d.get("assumption"),
        )

    @upost("/api/v1/universal/spatial-handoff-apply", pack_project=True)
    def _spatial_handoff_apply(_h, d):
        return ports.apply(d.get("project"), d.get("candidate"))

    @upost("/api/v1/universal/spatial-handoff-remove", pack_project=True)
    def _spatial_handoff_remove(_h, d):
        return ports.delete(d.get("project"), d.get("station"))

    @upost("/api/v1/universal/coordination-preview")
    def _coord_preview(_h, d):
        return coordination.preview(d.get("project"), d.get("station"), d.get("assumption"))

    @upost("/api/v1/universal/coordination-apply", pack_project=True)
    def _coord_apply(_h, d):
        return coordination.apply(d.get("project"), d.get("candidate"))

    @upost("/api/v1/universal/coordination-remove", pack_project=True)
    def _coord_remove(_h, d):
        return coordination.delete(d.get("project"), d.get("station"))

    @upost("/api/v1/universal/sequence-preview")
    def _seq_preview(_h, d):
        return sequence.preview(
            d.get("project"), d.get("station"),
            d.get("fixture_confirm_min"), d.get("release_check_min"), d.get("assumption"),
        )

    @upost("/api/v1/universal/sequence-apply", pack_project=True)
    def _seq_apply(_h, d):
        return sequence.apply(d.get("project"), d.get("candidate"))

    @upost("/api/v1/universal/sequence-remove", pack_project=True)
    def _seq_remove(_h, d):
        return sequence.delete(d.get("project"), d.get("station"))

    @upost("/api/v1/universal/workcell-motion-preview")
    def _wm_preview(_h, d):
        return workcell_motion.preview(d.get("project"), d.get("station"), d.get("report"))

    @upost("/api/v1/universal/workcell-motion-apply", pack_project=True)
    def _wm_apply(_h, d):
        return workcell_motion.apply(d.get("project"), d.get("candidate"))

    @upost("/api/v1/universal/workcell-motion-remove", pack_project=True)
    def _wm_remove(_h, d):
        return workcell_motion.delete(d.get("project"), d.get("station"))

    @upost("/api/v1/universal/lab-preview")
    def _lab_preview(_h, d):
        return lab_evidence.prepare(
            d.get("project"), d.get("station"), d.get("slot"), d.get("filename"),
            d.get("report"), d.get("revision"),
            yaw_deg=d.get("yaw_deg", 0), base_height_m=d.get("base_height_m", 0),
            program_id=d.get("program_id"), machine_id=d.get("machine_id"), fixture_id=d.get("fixture_id"),
        )

    @upost("/api/v1/universal/lab-apply", pack_project=True)
    def _lab_apply(_h, d):
        return lab_evidence.apply(d.get("project"), d.get("candidate"), d.get("acknowledge_mismatch", False))

    @upost("/api/v1/universal/lab-remove", pack_project=True)
    def _lab_remove(_h, d):
        return lab_evidence.delete(d.get("project"), d.get("station"))

    # --- Equipment library, workcells & detail groups ---
    @upost("/api/v1/universal/equipment-library")
    def _equip_save(h, d):
        return h.server.equipment_library.save(d.get("asset"))

    @upost("/api/v1/universal/equipment-library/remove")
    def _equip_remove(h, d):
        return h.server.equipment_library.remove(d.get("id"))

    @upost("/api/v1/universal/workcell-capture", pack_project=True)
    def _wc_capture(_h, d):
        return workcells.capture(d.get("project"), d.get("plant"), d.get("ids"), d.get("anchor"), d.get("name"))

    @upost("/api/v1/universal/workcell-propose", pack_project=True)
    def _wc_propose(_h, d):
        return workcells.propose(
            d.get("project"), d.get("plant"), d.get("template"),
            d.get("x"), d.get("z"), d.get("yaw", 0), d.get("mappings"),
        )

    @upost("/api/v1/universal/detail-propose", pack_project=True)
    def _detail_propose(_h, d):
        return detail.proposal(d.get("project"), d.get("scene"))

    @upost("/api/v1/universal/detail-group-capture", pack_project=True)
    def _detail_capture(_h, d):
        return detail.capture_group(d.get("project"), d.get("plant"), d.get("station"), d.get("slot"))

    @upost("/api/v1/universal/detail-group-insert", pack_project=True)
    def _detail_insert(_h, d):
        return detail.insert_group(
            d.get("project"), d.get("template"), d.get("plant"),
            d.get("station"), d.get("slot"), d.get("x"), d.get("z"),
        )

    @upost("/api/v1/universal/detail-link", pack_project=True)
    def _detail_link(_h, d):
        return detail.link_groups(d.get("project"), d.get("plant"), d.get("unlink", False))

    @upost("/api/v1/universal/detail-move", pack_project=True)
    def _detail_move(_h, d):
        return detail.move_slot(d.get("project"), d.get("plant"), d.get("station"), d.get("slot"), d.get("x"), d.get("z"))

    # --- Requirements, Auto-Plan, layout, bottlenecks & readiness ---
    @upost("/api/v1/universal/compile-requirements", pack_project=True)
    def _compile_reqs(_h, d):
        return requirements.compile_requirements(d.get("sheets"), d.get("settings"), d.get("options"))

    @upost("/api/v1/universal/propose-layout", pack_project=True)
    def _propose_layout(_h, d):
        return autolayout.propose(
            d.get("project"), d.get("plant"), d.get("clearance", 0.75),
            d.get("mesh", True), d.get("buffers", False), d.get("motion", False),
        )

    @upost("/api/v1/universal/flow-layout", pack_project=True)
    def _flow_layout(_h, d):
        return flow_layout.propose_flow_layout(d.get("project"), d.get("gap", 3.0))

    @upost("/api/v1/universal/auto-plan", pack_project=True)
    def _auto_plan(_h, d):
        return factory_planner.plan_factory(
            d.get("project"),
            stage_gap=float(d.get("stage_gap", 7.8)),
            lane_gap_z=float(d.get("lane_gap_z", 5.8)),
            include_robots=bool(d.get("include_robots", True)),
            include_conveyors=bool(d.get("include_conveyors", True)),
            include_workers=bool(d.get("include_workers", True)),
            include_agv=bool(d.get("include_agv", False)),
        )

    @upost("/api/v1/universal/engineering-study")
    def _eng_study(_h, d):
        return factory_planner.engineering_study(
            d.get("project"),
            kind=d.get("kind", "robot"),
            station=d.get("station"),
            model=d.get("model", "ur10e"),
        )

    @upost("/api/v1/universal/bottlenecks")
    def _bottlenecks(_h, d):
        return solve_capacity_bottlenecks(d.get("project"))

    @upost("/api/v1/universal/readiness")
    def _readiness(_h, d):
        return qualification.readiness(d.get("project"))

    @upost("/api/v1/universal/layout-v210-audit")
    def _layout_audit(_h, d):
        return layout_audit.audit(d.get("project"), d.get("plant"), d.get("policy"))

    @upost("/api/v1/universal/layout-v210-route")
    def _layout_route(_h, d):
        return layout_audit.route_candidate(
            d.get("project"), d.get("plant"), d.get("kind"),
            d.get("start"), d.get("end"), d.get("width_m", 0.9), d.get("grid_m", 0.5),
        )

    @upost("/api/v1/universal/layout-report")
    def _layout_report(_h, d):
        universal_project.validate(d.get("project"))
        return geometry.layout_report(d["project"])

    @upost("/api/v1/universal/plan")
    def _plan(_h, d):
        return universal_enterprise.plan(d.get("project"))

    @upost("/api/v1/universal/compare")
    def _compare(h, d):
        with_network_lock(
            h,
            lambda: universal_enterprise.compare(
                d.get("project"), d.get("station"), d.get("positions"), d.get("seeds")
            ),
        )
        return None

    @upost("/api/v1/universal/spatial-routes")
    def _spatial_routes(_h, d):
        proj = d.get("project")
        return spatial.resolve_spatial(proj, universal_project.validate(proj))

    @upost("/api/v1/universal/native-route")
    def _native_route(_h, d):
        return geometry.native_route(
            d.get("project"), d.get("plant"), d.get("start"), d.get("end"),
            d.get("clearance", 0.5), d.get("grid", 0.5),
        )

    # --- Kinematics, URDF, releases & legacy geometry sync ---
    @upost("/api/v1/universal/import-urdf")
    def _import_urdf(_h, d):
        return kinematics.import_urdf(d.get("xml"), d.get("asset"), d.get("meshes"), d.get("z_up", True))

    @upost("/api/v1/universal/solve-waypoints")
    def _solve_waypoints(_h, d):
        return kinematics.solve_waypoints(
            d.get("project"), d.get("plant"), d.get("asset"),
            d.get("tip"), d.get("point"), d.get("targets"), d.get("tolerance", 0.005),
        )

    @upost("/api/v1/universal/interference")
    def _interference(_h, d):
        return kinematics.interference(d.get("project"), d.get("plant"), d.get("asset"), d.get("samples", 41))

    @upost("/api/v1/universal/import-joint-study")
    def _import_joint_study(_h, d):
        return assembly.import_joint_study(
            d.get("report"), d.get("filename"), d.get("placement"),
            d.get("joint"), d.get("sign", 1), d.get("offset", 0),
        )

    @upost("/api/v1/universal/import-timing")
    def _import_timing(_h, d):
        return universal_release.import_timing(d.get("report"), d.get("filename"), d.get("placement"))

    @upost("/api/v1/universal/engineering")
    def _engineering_report(_h, d):
        return universal_release.engineering_report(d.get("project"))

    @upost("/api/v1/universal/release", pack_project=True)
    def _release(_h, d):
        return universal_release.release(d.get("project"), d.get("revision"), d.get("note"))

    @upost("/api/v1/universal/verify-release", pack_project=True)
    def _verify_release(_h, d):
        return universal_release.verify_release(d.get("release"))

    @upost("/api/v1/universal/optimize")
    def _optimize(h, d):
        with_network_lock(
            h,
            lambda: universal_release.optimize(
                d.get("project"), d.get("station"), d.get("positions"),
                d.get("route"), d.get("fleets"), d.get("seeds"),
            ),
        )
        return None

    @upost("/api/v1/universal/capture-geometry", pack_project=True)
    def _capture_geometry(_h, d):
        return geometry.capture(d.get("project"), d.get("plant"), d.get("assets"), d.get("bindings"))

    @upost("/api/v1/universal/send-geometry")
    def _send_geometry(h, d):
        proj = d.get("project")
        geom = geometry.validate_geometry(proj)
        plant = d.get("plant")
        if plant not in geom:
            raise ValueError("No saved plant geometry")
        pl = next((x for x in proj["plants"] if x["id"] == plant), None)
        if pl is None:
            raise ValueError("Unknown plant in project")
        if (pl["width"], pl["depth"]) != (24, 16):
            raise ValueError("Shared legacy editor accepts only 24 × 16 m halls; edit larger halls directly in builder")
        if any(a["type"] in geometry.NATIVE for a in geom[plant]["assets"]):
            raise ValueError("Project-native equipment types are not supported by the shared legacy editor")
        return h.server.runtime.world3d.save(geom[plant]["assets"], d.get("expected_revision"))
