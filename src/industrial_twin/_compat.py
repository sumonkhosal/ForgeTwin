"""Backward-compatibility module alias resolver for legacy flat imports.

Keeps ``industrial_twin.<legacy_module>`` imports resolving to the exact canonical
domain module object without cluttering the package root with shim files.
"""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import sys
from types import ModuleType

LEGACY_MODULE_ALIASES: dict[str, str] = {
    "analytics_advanced_v016": "industrial_twin.analytics.profiler",
    "analytics_studio_v014": "industrial_twin.analytics.studio",
    "analytics_v013": "industrial_twin.analytics.workflows",
    "asset_paths": "industrial_twin.core.asset_paths",
    "automotive_factory_v049": "industrial_twin.enterprise.automotive_factory",
    "cad_assist_v015": "industrial_twin.cam.cad_assist",
    "cam_cad_v022": "industrial_twin.cam.cad_analyzer",
    "cam_clearance_v024": "industrial_twin.cam.clearance",
    "cam_freecad_bridge_v024": "industrial_twin.cam.freecad_bridge",
    "cam_freecad_v023": "industrial_twin.cam.freecad_handoff",
    "cam_process_v026": "industrial_twin.cam.process",
    "cam_rest_v027": "industrial_twin.cam.rest_machining",
    "cam_solid_v024": "industrial_twin.cam.solid_verify",
    "cam_stock_v022": "industrial_twin.cam.stock_sim",
    "cam_strategy_v025": "industrial_twin.cam.strategy",
    "cam_surface_v023": "industrial_twin.cam.surface_study",
    "cam_v013": "industrial_twin.cam.toolpath",
    "cam_verify3d_v023": "industrial_twin.cam.verify3d",
    "catalog": "industrial_twin.core.catalog",
    "cobot_paths": "industrial_twin.robotics.cobot_paths",
    "easy_robot_v015": "industrial_twin.robotics.easy_planner",
    "engineering_v06": "industrial_twin.factory3d.engineering",
    "enterprise_acceptance": "industrial_twin.enterprise.acceptance",
    "enterprise_capacity": "industrial_twin.enterprise.capacity",
    "enterprise_changes": "industrial_twin.enterprise.changes",
    "enterprise_engineering_v110": "industrial_twin.enterprise.engineering_overlay",
    "enterprise_lifecycle": "industrial_twin.enterprise.lifecycle",
    "enterprise_mrp": "industrial_twin.enterprise.mrp",
    "enterprise_operations": "industrial_twin.enterprise.operations",
    "enterprise_plm": "industrial_twin.enterprise.plm",
    "enterprise_readiness": "industrial_twin.enterprise.readiness",
    "enterprise_release": "industrial_twin.enterprise.release",
    "enterprise_v100": "industrial_twin.enterprise.archive",
    "ergonomics_v09": "industrial_twin.factory3d.ergonomics",
    "factory_godot_v047": "industrial_twin.factory3d.godot_export",
    "factory_interference_v046": "industrial_twin.factory3d.interference",
    "factory_motion_v045": "industrial_twin.factory3d.factory_motion",
    "factory_performance_v048": "industrial_twin.factory3d.performance",
    "fleet_v06": "industrial_twin.factory3d.fleet",
    "fries_factory": "industrial_twin.enterprise.fries_factory",
    "gantry_v013": "industrial_twin.robotics.gantry",
    "heavy_robots_v017": "industrial_twin.robotics.heavy_catalog",
    "industry_v120": "industrial_twin.enterprise.industry_catalog",
    "live_solvers": "industrial_twin.core.live_solvers",
    "motion_v016": "industrial_twin.factory3d.motion_profile",
    "multiplant_v065": "industrial_twin.enterprise.multiplant_network",
    "nc_preflight_v013": "industrial_twin.cam.nc_preflight",
    "oem_cobots_v019": "industrial_twin.robotics.oem_models",
    "planner": "industrial_twin.core.planner",
    "robot_accuracy_v018": "industrial_twin.robotics.accuracy",
    "robot_external_axis_v031": "industrial_twin.robotics.external_axis",
    "robot_gantry_optimizer_v033": "industrial_twin.robotics.gantry_optimizer",
    "robot_integration": "industrial_twin.robotics.bridge",
    "robot_link_geometry_v034": "industrial_twin.robotics.link_geometry",
    "robot_manufacturing_v032": "industrial_twin.robotics.manufacturing",
    "robot_planning_v030": "industrial_twin.robotics.planning",
    "robot_safety_v029": "industrial_twin.robotics.safety",
    "robot_studio_v028": "industrial_twin.robotics.studio",
    "robot_validation_v035": "industrial_twin.robotics.validation",
    "runtime": "industrial_twin.core.runtime",
    "safety_interlocks": "industrial_twin.core.safety_interlocks",
    "scenario_lab": "industrial_twin.core.scenario_lab",
    "server": "industrial_twin.api.server",
    "simulation": "industrial_twin.core.simulation",
    "smart_cam_v020": "industrial_twin.cam.smart_planner",
    "storage": "industrial_twin.core.storage",
    "uav_network_v068": "industrial_twin.enterprise.uav_network",
    "unified_station_v044": "industrial_twin.factory3d.unified_station",
    "universal_assembly": "industrial_twin.universal.assembly",
    "universal_assets": "industrial_twin.universal.assets",
    "universal_autolayout": "industrial_twin.universal.autolayout",
    "universal_construction": "industrial_twin.universal.construction",
    "universal_conveyors_v300": "industrial_twin.universal.conveyors",
    "universal_coordination_v216": "industrial_twin.universal.coordination",
    "universal_cost_basis": "industrial_twin.universal.cost_basis",
    "universal_detail": "industrial_twin.universal.detail",
    "universal_enterprise": "industrial_twin.universal.enterprise",
    "universal_factory_planner": "industrial_twin.universal.factory_planner",
    "universal_flow_layout": "industrial_twin.universal.flow_layout",
    "universal_geometry": "industrial_twin.universal.geometry",
    "universal_handoffs_v214": "industrial_twin.universal.handoffs",
    "universal_kinematics": "industrial_twin.universal.kinematics",
    "universal_lab_evidence_v209": "industrial_twin.universal.lab_evidence",
    "universal_layout_v210": "industrial_twin.universal.layout_audit",
    "universal_library": "industrial_twin.universal.library",
    "universal_material_visuals": "industrial_twin.universal.material_visuals",
    "universal_motion": "industrial_twin.universal.motion",
    "universal_ports_v215": "industrial_twin.universal.ports",
    "universal_project": "industrial_twin.universal.project",
    "universal_qualification": "industrial_twin.universal.qualification",
    "universal_release": "industrial_twin.universal.release",
    "universal_requirements": "industrial_twin.universal.requirements",
    "universal_resources": "industrial_twin.universal.resources",
    "universal_sequence_v217": "industrial_twin.universal.sequence",
    "universal_spatial": "industrial_twin.universal.spatial",
    "universal_trace": "industrial_twin.universal.trace",
    "universal_traffic_v211": "industrial_twin.universal.traffic",
    "universal_workcell_motion_v213": "industrial_twin.universal.workcell_motion",
    "universal_workcells": "industrial_twin.universal.workcells",
    "upstream_supply": "industrial_twin.enterprise.upstream_supply",
    "upstream_transport": "industrial_twin.enterprise.upstream_transport",
    "workspace": "industrial_twin.core.workspace",
    "world3d": "industrial_twin.factory3d.world",
}


class _LegacyAliasLoader(importlib.abc.Loader):
    def __init__(self, target_name: str) -> None:
        self._target_name = target_name

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType | None:
        return None

    def exec_module(self, module: ModuleType) -> None:
        target = importlib.import_module(self._target_name)
        sys.modules[module.__name__] = target


class _LegacyAliasFinder(importlib.abc.MetaPathFinder):
    _PREFIX = "industrial_twin."

    def find_spec(self, fullname: str, path=None, target=None):
        if not fullname.startswith(self._PREFIX):
            return None
        leaf = fullname[len(self._PREFIX) :]
        if "." in leaf:
            return None
        target_name = LEGACY_MODULE_ALIASES.get(leaf)
        if not target_name:
            return None
        return importlib.machinery.ModuleSpec(fullname, _LegacyAliasLoader(target_name))


_FINDER = _LegacyAliasFinder()


def install() -> None:
    """Register the legacy module alias finder once on sys.meta_path."""
    if _FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _FINDER)


def resolve_attr(name: str) -> ModuleType:
    """Resolve ``from industrial_twin import <legacy_module>`` lazily."""
    target_name = LEGACY_MODULE_ALIASES.get(name)
    if not target_name:
        raise AttributeError(f"module 'industrial_twin' has no attribute {name!r}")
    target = importlib.import_module(target_name)
    sys.modules[f"industrial_twin.{name}"] = target
    return target
