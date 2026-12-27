# Changelog

## Current Release

- Reorganized backend modules into eight domain subpackages (`core/`, `api/`, `universal/`, `robotics/`, `cam/`, `factory3d/`, `enterprise/`, `analytics/`) with a `_compat.py` import alias resolver and a modular HTTP `RouteRegistry` (`src/industrial_twin/api/`).
- Consolidated CAD models, examples, tools, and docs into `assets/` (Git LFS), `examples/`, `tools/`, and `docs/`.
- Replaced static fixture payloads with deterministic live kinematics/RRT, 2.5D CAM, A* AGV routing, and DES capacity bottleneck solvers (`src/industrial_twin/core/live_solvers.py`).
- Added `tools/cad_godot_pipeline.py` for procedural GLB generation, mesh decimation, AABB collision checks, and SHA-256 `asset_manifest.json` verification.
- Added programmatic HTTP `422` export interlocks (`src/industrial_twin/core/safety_interlocks.py`) gating CNC G-code and robot controller output.
- Added domain car/UAV/beverage meshes, parallel conveyor manifolds, multi-slot workcells, animated corridor workers, Auto-Plan layout, and what-if capacity comparisons.

## Earlier Milestones

Consolidated from earlier prototypes covering Foodworks DES, Godot 4 factory visualization, STEP B-Rep verification, Robot Studio kinematics and RRT planning, Enterprise MRP/genealogy, and Industrial Builder workcells.
