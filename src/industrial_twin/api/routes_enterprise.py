"""Enterprise PLM/archive, Classic multi-plant, and Survey UAV network HTTP routes."""
from __future__ import annotations

from industrial_twin.enterprise import (
    archive as enterprise_archive,
    capacity,
    lifecycle,
    multiplant_network,
    readiness,
    uav_network,
)

from .router import RouteRegistry, with_network_lock


def register(reg: RouteRegistry) -> None:
    # --- Enterprise archive, PLM revisions, changes, investment & uncertainty ---
    @reg.get("/api/v1/enterprise/archive")
    def _archive_get(h, q):
        h._json(h.server.enterprise_archive.load(q.get("network", [""])[0], q.get("archive_id", [None])[0]))

    @reg.get("/api/v1/enterprise/archive-history")
    def _archive_history(h, q):
        h._json(h.server.enterprise_archive.history(q.get("network", [""])[0]))

    @reg.get("/api/v1/enterprise/engineering-config")
    def _eng_config_get(h, q):
        h._json(h.server.engineering_configs.history(q.get("network", [""])[0]))

    @reg.get("/api/v1/enterprise/product-definition")
    def _prod_def_get(h, q):
        h._json(h.server.product_revisions.history(q.get("network", [""])[0]))

    @reg.post("/api/v1/enterprise/archive")
    def _archive_post(h, d):
        h._json(h.server.enterprise_archive.save(d.get("network"), d.get("fingerprint"), d.get("product_binding")))

    @reg.post("/api/v1/enterprise/engineering-config")
    def _eng_config_post(h, d):
        h._json(
            h.server.engineering_configs.release(
                d.get("network"), d.get("expected_revision"), d.get("product_sha256"), d.get("config"), d.get("note")
            )
        )

    @reg.post("/api/v1/enterprise/product-definition")
    def _prod_def_post(h, d):
        h._json(
            h.server.product_revisions.release(
                d.get("network"), d.get("expected_revision"), d.get("part"), d.get("description"), d.get("note")
            )
        )

    @reg.post("/api/v1/enterprise/investment")
    def _investment(h, d):
        key = h.server.enterprise_archive.key(d.get("network"))
        arch = h.server.enterprise_archive
        with arch.lock:
            run = arch.latest.get(key)
            if (
                not run
                or run["fingerprint"] != d.get("fingerprint")
                or run["enterprise"]["plm"]["run_binding"] != d.get("product_binding")
            ):
                raise ValueError("Run no longer current; regenerate before evaluating assumptions")
            h._json(readiness.investment(run, d.get("assumptions")))

    @reg.post("/api/v1/enterprise/uncertainty")
    def _uncertainty(h, d):
        key = h.server.enterprise_archive.key(d.get("network"))
        network = h.server.product_revisions.network(key)
        with_network_lock(h, lambda: readiness.uncertainty(d.get("config"), network, d.get("seeds")))

    @reg.post("/api/v1/enterprise/optimization")
    def _optimization(h, d):
        key = h.server.enterprise_archive.key(d.get("network"))
        network = multiplant_network if key == "classic" else uav_network
        with_network_lock(h, lambda: lifecycle.optimize(d.get("config"), network))

    # --- Classic multi-plant network ---
    @reg.get("/api/v1/multiplant/model")
    def _mp_model(h, _q):
        h._json({
            **multiplant_network.model(),
            "bom": multiplant_network.nominal_bom(),
            "project": h.server.multiplant.get(),
        })

    @reg.get("/api/v1/multiplant/project")
    def _mp_project(h, _q):
        h._json(h.server.multiplant.get())

    @reg.post("/api/v1/multiplant/capacity-trial")
    def _mp_capacity(h, d):
        with_network_lock(h, lambda: capacity.automotive_trial(d.get("config"), d.get("stage"), d.get("factor")))

    @reg.post("/api/v1/multiplant/reference-evidence")
    def _mp_ref_evidence(h, d):
        h._json(capacity.automotive_reference(d.get("stage")))

    @reg.post("/api/v1/multiplant/run")
    def _mp_run(h, d):
        def _exec():
            revision = h.server.product_revisions.current("classic")
            report = multiplant_network.simulate(d.get("config"))
            report["enterprise"] = enterprise_archive.build(report, multiplant_network, revision)
            h.server.enterprise_archive.remember("classic", report)
            return report

        with_network_lock(h, _exec)

    @reg.post("/api/v1/multiplant/compare")
    def _mp_compare(h, d):
        with_network_lock(h, lambda: multiplant_network.compare(d.get("config")))

    @reg.post("/api/v1/multiplant/validate-config")
    def _mp_validate(h, d):
        h._json(multiplant_network.validate(d.get("config")))

    @reg.post("/api/v1/multiplant/save")
    def _mp_save(h, d):
        h._json(h.server.multiplant.save(d.get("config"), d.get("expected_revision"), d.get("name")))

    @reg.post("/api/v1/multiplant/study")
    def _mp_study(h, d):
        h._json(multiplant_network.engineering_study(d.get("kind")))

    # --- Survey UAV network ---
    @reg.get("/api/v1/uav-network/model")
    def _uav_model(h, _q):
        h._json({
            **uav_network.model(),
            "bom": uav_network.nominal_bom(),
            "project": h.server.uav_network.get(),
        })

    @reg.get("/api/v1/uav-network/project")
    def _uav_project(h, _q):
        h._json(h.server.uav_network.get())

    @reg.post("/api/v1/uav-network/run")
    def _uav_run(h, d):
        def _exec():
            revision = h.server.product_revisions.current("survey")
            report = uav_network.simulate(d.get("config"))
            report["enterprise"] = enterprise_archive.build(report, uav_network, revision)
            h.server.enterprise_archive.remember("survey", report)
            return report

        with_network_lock(h, _exec)

    @reg.post("/api/v1/uav-network/compare")
    def _uav_compare(h, d):
        with_network_lock(h, lambda: uav_network.compare(d.get("config")))

    @reg.post("/api/v1/uav-network/validate-config")
    def _uav_validate(h, d):
        h._json(uav_network.validate(d.get("config")))

    @reg.post("/api/v1/uav-network/save")
    def _uav_save(h, d):
        h._json(h.server.uav_network.save(d.get("config"), d.get("expected_revision"), d.get("name")))
