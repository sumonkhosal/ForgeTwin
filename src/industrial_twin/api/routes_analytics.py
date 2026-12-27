"""Analytics workflows, node-graph studio, dataset profiling, and runtime trend routes."""
from __future__ import annotations

from industrial_twin.analytics import profiler, studio, workflows

from .router import RouteRegistry


def register(reg: RouteRegistry) -> None:
    @reg.get("/api/v1/analytics/trends")
    def _trends(h, q):
        h._json(
            h.server.runtime.trends(
                q.get("run_id", [None])[0],
                h._num(q, "max_points", 160, 500),
            )
        )

    @reg.get("/api/v1/analytics/events")
    def _event_summary(h, q):
        h._json(h.server.runtime.event_summary(q.get("run_id", [None])[0]))

    @reg.get("/api/v1/analytics/source/run")
    def _source_run(h, _q):
        src = h.server.runtime.trends(max_points=400)
        rows = [
            {
                "timestamp_s": pt["t"],
                "cycle_time_s": pt["cycle_time"],
                "cnc_utilization_pct": pt["cnc_utilization_pct"],
                "wip": pt["wip"],
                "throughput_parts_h": pt["throughput"],
                "active_faults": pt["active_faults"],
            }
            for pt in src["points"]
            if pt.get("cycle_time") is not None
        ]
        h._json({
            "origin": "SIMULATED_RUN",
            "run_id": src["run_id"],
            "rows": rows,
            "available_for_ml": len(rows) >= 40,
            "note": "Recorded synthetic checkpoints; not live industrial data",
        })

    @reg.get("/api/v1/analytics/benchmarks")
    def _benchmarks(h, _q):
        h._json({"definitions": workflows.BENCHMARK_DEFINITIONS, "live_external_benchmarks": False})

    @reg.get("/api/v1/analytics/studio/types")
    def _studio_types(h, _q):
        h._json({"node_types": studio.NODE_TYPES, "example": studio.example_graph(), "simulation_only": True})

    @reg.get("/api/v1/analytics/studio/library")
    def _studio_lib(h, _q):
        h._json(studio.WorkflowLibrary(h.server.runtime.store.path).list())

    @reg.get("/api/v1/analytics/studio/library/get")
    def _studio_lib_get(h, q):
        h._json(studio.WorkflowLibrary(h.server.runtime.store.path).get(q.get("id", [""])[0]))

    @reg.post("/api/v1/analytics/studio/profile", max_bytes=330_000)
    def _studio_profile(h, d):
        rows = d.get("rows")
        if d.get("csv_text") is not None:
            if rows is not None:
                raise ValueError("Choose one data source")
            rows = workflows.parse_csv_text(d["csv_text"])
        if rows is None:
            rows = workflows.sample_telemetry(240)
        if not 1 <= len(rows) <= 4000:
            raise ValueError("Expected 1..4000 rows")
        h._json(profiler.dataset_profile(rows))

    @reg.post("/api/v1/analytics/studio/execute", max_bytes=330_000)
    def _studio_execute(h, d):
        h._json(studio.run_graph(d.get("graph"), rows=d.get("rows"), csv_text=d.get("csv_text")))

    @reg.post("/api/v1/analytics/studio/validate")
    def _studio_validate(h, d):
        nodes, _inputs, order = studio.validate_graph(d.get("graph"))
        h._json({
            "valid": True,
            "execution_order": order,
            "node_count": len(nodes),
            "edge_count": len(d["graph"]["edges"]),
            "warnings": ["Graph type/order checks only. Execution may fail for data-specific reasons."],
        })

    @reg.post("/api/v1/analytics/studio/library/save", max_bytes=120_000)
    def _studio_save(h, d):
        h._json(
            studio.WorkflowLibrary(h.server.runtime.store.path).save(
                d.get("graph"), d.get("id"), d.get("expected_revision")
            )
        )

    @reg.post("/api/v1/analytics/studio/library/delete")
    def _studio_delete(h, d):
        h._json(
            studio.WorkflowLibrary(h.server.runtime.store.path).delete(d.get("id"), d.get("expected_revision"))
        )

    @reg.post("/api/v1/analytics/workflow", max_bytes=330_000)
    def _workflow(h, d):
        csvdata = d.get("csv_text")
        rows = workflows.parse_csv_text(csvdata) if csvdata is not None else d.get("rows")
        if csvdata is not None and d.get("rows") is not None:
            raise ValueError("Choose only one data source")
        h._json(
            workflows.workflow(
                rows,
                target=d.get("target", "cycle_time_s"),
                features=d.get("features"),
                targets=d.get("targets"),
            )
        )
