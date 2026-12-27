"""Static web studio route allowlist and canonical GLB CAD asset serving."""
from __future__ import annotations

from importlib import resources
from typing import Any

from industrial_twin.core.asset_paths import read_glb_bytes
from industrial_twin.robotics.heavy_catalog import catalog as heavy_robot_catalog

# Grouped explicitly by workspace so route ownership is transparent and auditable.
STATIC_ROUTES: dict[str, str] = {
    # Unified Studio shell & home hub
    "/app": "suite.html",
    "/studio": "suite.html",
    "/suite.html": "suite.html",
    "/suite.css": "suite.css",
    "/suite.js": "suite.js",
    "/home": "home_v050.html",
    "/home.html": "home_v050.html",
    "/home_v050.html": "home_v050.html",
    "/home_v050.css": "home_v050.css",
    "/home_v050.js": "home_v050.js",
    "/home_automotive.png": "home_automotive.png",
    "/navigation_v050.css": "navigation_v050.css",
    "/navigation_v050.js": "navigation_v050.js",
    "/industrial-shell.css": "industrial-shell.css",
    "/industrial-shell.js": "industrial-shell.js",
    "/industrial_theme_v066.css": "industrial_theme_v066.css",
    "/industrial_interaction_v066.js": "industrial_interaction_v066.js",
    "/graphics_health_v110.js": "graphics_health_v110.js",
    # Classic pilot dashboard & 3D hall
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/app.css": "app.css",
    "/studio.js": "studio.js",
    "/pro.js": "pro.js",
    "/world3d": "world3d.html",
    "/world3d.html": "world3d.html",
    "/world3d.js": "world3d.js",
    "/world3d.css": "world3d.css",
    # Universal Project Builder & living factory overlays
    "/project-builder": "universal_builder.html",
    "/universal_builder.js": "universal_builder.js",
    "/universal_builder.css": "universal_builder.css",
    "/connected_renderer_v201.js": "connected_renderer_v201.js",
    "/unified_visual_standard_v206.js": "unified_visual_standard_v206.js",
    "/product_visuals_v303.js": "product_visuals_v303.js",
    "/living_factory_v207.js": "living_factory_v207.js",
    "/recorded_handling_v208.js": "recorded_handling_v208.js",
    "/lab_evidence_v209.js": "lab_evidence_v209.js",
    "/layout_review_v210.js": "layout_review_v210.js",
    "/worker_motion_v210.js": "worker_motion_v210.js",
    "/operational_motion_v211.js": "operational_motion_v211.js",
    "/mixed_crossings_v212.js": "mixed_crossings_v212.js",
    "/workcell_motion_v213.js": "workcell_motion_v213.js",
    "/handoffs_v214.js": "handoffs_v214.js",
    "/spatial_handoffs_v215.js": "spatial_handoffs_v215.js",
    "/workcell_coordination_v216.js": "workcell_coordination_v216.js",
    "/workcell_sequence_v217.js": "workcell_sequence_v217.js",
    "/conveyors_v300.js": "conveyors_v300.js",
    "/factory_showcase_v302.js": "factory_showcase_v302.js",
    "/v301_demo_classic.json": "v301_demo_classic.json",
    "/v301_demo_survey.json": "v301_demo_survey.json",
    "/v301_demo_pulseforge.json": "v301_demo_pulseforge.json",
    "/v301_demo_pulseforge_handling.json": "v301_demo_pulseforge_handling.json",
    # Multi-plant, UAV, automotive & foodworks showcases
    "/multiplant": "multiplant_v065.html",
    "/multiplant_v065.html": "multiplant_v065.html",
    "/multiplant_v065.js": "multiplant_v065.js",
    "/multiplant_v065.css": "multiplant_v065.css",
    "/multiplant_renderer.js": "multiplant_renderer.js",
    "/classic_assets.json": "classic_assets.json",
    "/uav-network": "uav_network_v068.html",
    "/uav_network_v068.html": "uav_network_v068.html",
    "/uav_network_v068.js": "uav_network_v068.js",
    "/uav_assets.json": "uav_assets.json",
    "/enterprise_v100.js": "enterprise_v100.js",
    "/enterprise_v100.css": "enterprise_v100.css",
    "/automotive": "automotive.html",
    "/bmw-factory": "automotive.html",
    "/automotive.html": "automotive.html",
    "/automotive.js": "automotive.js",
    "/automotive.css": "automotive.css",
    "/fries": "fries.html",
    "/fries.html": "fries.html",
    "/fries.js": "fries.js",
    "/fries.css": "fries.css",
    "/engineering": "engineering.html",
    "/engineering.html": "engineering.html",
    "/engineering.css": "engineering.css",
    "/engineering.js": "engineering.js",
    # Robotics, workcell, gantry & external-axis studios
    "/robotpaths": "robotpaths.html",
    "/robotpaths.html": "robotpaths.html",
    "/robotpaths.css": "robotpaths.css",
    "/robotpaths.js": "robotpaths.js",
    "/robot-studio": "robot_studio_v030.html",
    "/robot-studio-v028": "robot_studio_v028.html",
    "/robot_studio_v028.css": "robot_studio_v028.css",
    "/robot_studio_v028.js": "robot_studio_v028.js",
    "/robot-studio-v029": "robot_studio_v029.html",
    "/robot_studio_v029.html": "robot_studio_v029.html",
    "/robot_studio_v029.css": "robot_studio_v029.css",
    "/robot_studio_v029.js": "robot_studio_v029.js",
    "/robot_studio_v030.html": "robot_studio_v030.html",
    "/robot_studio_v030.css": "robot_studio_v030.css",
    "/robot_studio_v030.js": "robot_studio_v030.js",
    "/external-axis-studio": "external_axis_v031.html",
    "/external_axis_v031.html": "external_axis_v031.html",
    "/external_axis_v031.css": "external_axis_v031.css",
    "/external_axis_v031.js": "external_axis_v031.js",
    "/robot-manufacturing": "robot_manufacturing_v032.html",
    "/robot_manufacturing_v032.html": "robot_manufacturing_v032.html",
    "/robot_manufacturing_v032.css": "robot_manufacturing_v032.css",
    "/robot_manufacturing_v032.js": "robot_manufacturing_v032.js",
    "/gantry-optimizer": "gantry_optimizer_v033.html",
    "/gantry_optimizer_v033.html": "gantry_optimizer_v033.html",
    "/gantry_optimizer_v033.js": "gantry_optimizer_v033.js",
    "/gantry_optimizer_v033.css": "gantry_optimizer_v033.css",
    "/robot-validation": "robot_validation_v035.html",
    "/robot-studio-v035": "robot_validation_v035.html",
    "/robot_validation_v035.html": "robot_validation_v035.html",
    "/robot_validation_v035.css": "robot_validation_v035.css",
    "/robot_validation_v035.js": "robot_validation_v035.js",
    "/robot-workcell": "robot_workcell_v044.html",
    "/robot-workcell-v044": "robot_workcell_v044.html",
    "/robot_workcell_v044.html": "robot_workcell_v044.html",
    "/robot_workcell_v044.css": "robot_workcell_v044.css",
    "/robot_workcell_v044.js": "robot_workcell_v044.js",
    "/robot-accuracy": "robot_accuracy.html",
    "/robot_accuracy.css": "robot_accuracy.css",
    "/robot_accuracy.js": "robot_accuracy.js",
    "/heavy-robots": "heavy_robots.html",
    "/heavy_robots.js": "heavy_robots.js",
    "/heavy_robots.css": "heavy_robots.css",
    "/oem-cobots": "oem_cobots.html",
    "/oem_cobots.css": "oem_cobots.css",
    "/oem_cobots.js": "oem_cobots.js",
    # CAM, production, analytics & motion studios
    "/manufacturing": "manufacturing.html",
    "/manufacturing.html": "manufacturing.html",
    "/manufacturing.css": "manufacturing.css",
    "/manufacturing.js": "manufacturing.js",
    "/workbench": "workbench.html",
    "/workbench.html": "workbench.html",
    "/workbench.css": "workbench.css",
    "/workbench.js": "workbench.js",
    "/production-studio": "production_studio.html",
    "/production_studio.html": "production_studio.html",
    "/production_studio.css": "production_studio.css",
    "/production_studio.js": "production_studio.js",
    "/analytics-studio": "analytics_studio.html",
    "/analytics_studio.html": "analytics_studio.html",
    "/analytics_studio.js": "analytics_studio.js",
    "/analytics_studio.css": "analytics_studio.css",
    "/motion-studio": "motion_studio.html",
    "/motion_studio.html": "motion_studio.html",
    "/motion_studio.css": "motion_studio.css",
    "/motion_studio.js": "motion_studio.js",
}

CAD_MODEL_ALLOWLIST: frozenset[str] = frozenset({
    "/cad_models/cnc_vertical_reference.glb",
    "/cad_models/conveyor_pallet_reference.glb",
    "/cad_models/cobot_ur10e_reference.glb",
    "/cad_models/overhead_xyz_gantry_reference.glb",
    "/cad_models/press_brake_reference.glb",
    "/cad_models/column_drill_reference.glb",
    "/cad_models/heavy_robot_fenced_reference.glb",
})

_MIME_TYPES: dict[str, str] = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".png": "image/png",
    ".json": "application/json",
}


def serve_static(handler: Any, path: str) -> None:
    """Serve an allowlisted static UI file or canonical GLB model."""
    if path.startswith("/cad_models/"):
        allowed = set(CAD_MODEL_ALLOWLIST)
        allowed.update("/cad_models/" + m["id"] + ".glb" for m in heavy_robot_catalog()["models"])
        if path in allowed:
            safe_name = path.rsplit("/", 1)[-1]
            try:
                data = read_glb_bytes(safe_name)
            except FileNotFoundError:
                handler._error("CAD model not found", 404)
                return
            handler._headers("model/gltf-binary", len(data))
            handler.wfile.write(data)
            return

    target = STATIC_ROUTES.get(path)
    if target is None:
        handler._error("Not found", 404)
        return

    data = resources.files("industrial_twin").joinpath("static", target).read_bytes()
    content_type = next(
        (val for ext, val in _MIME_TYPES.items() if target.endswith(ext)),
        "application/octet-stream",
    )
    if content_type.startswith("text/") or content_type == "application/json":
        content_type += "; charset=utf-8"
    handler._headers(content_type, len(data))
    handler.wfile.write(data)
