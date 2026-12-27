# ForgeTwin Architecture

## Overview

ForgeTwin splits its backend into eight subpackages under `src/industrial_twin/`, served by a stdlib HTTP server (`industrial_twin.api`) and backed by SQLite WAL persistence and Git LFS CAD assets.

Core design choices:

- **No external runtime dependencies.** The web server, discrete-event simulators, 6-DOF kinematics, CAM planning, SQLite storage, and export interlocks all run on the Python 3.10+ standard library. Optional packages (`numpy`, `trimesh`, `shapely`, `cadquery`, `pytest`, `pillow`) are only needed for CAD mesh processing and tests.
- **Domain subpackages.** Backend code is grouped by functional area (`core`, `api`, `universal`, `robotics`, `cam`, `factory3d`, `enterprise`, `analytics`) with clean module names.
- **Centralized HTTP routing.** `industrial_twin.api` registers every endpoint in a single `RouteRegistry` that handles per-endpoint body size caps, loopback Host/Origin checks, CSP headers, Bearer token auth, and exception mapping (`SafetyInterlockError` -> HTTP `422`, input errors -> HTTP `400`).
- **Fail-closed export gates.** G-code and robot controller export endpoints reject requests by default until collision, joint-limit, feed/speed, and explicit unlock checks pass and produce a SHA-256 gate digest.
- **Backward-compatible imports.** `src/industrial_twin/_compat.py` installs a small `MetaPathFinder` so legacy top-level imports like `industrial_twin.cam_v013` or `industrial_twin.server` resolve directly to the canonical module object without cluttering the package root with shim files.

## Subpackages

| Subpackage | Main Modules | Responsibility |
|---|---|---|
| `core/` | `runtime`, `simulation`, `storage`, `catalog`, `planner`, `workspace`, `scenario_lab`, `asset_paths`, `live_solvers`, `safety_interlocks` | Discrete-time pilot loop, SQLite WAL event store, live solvers (FK/IK/RRT, CAM, A* AGV, bottleneck study), HTTP `422` safety gates, and repo/asset path resolution. |
| `api/` | `server`, `router`, `static_routes`, `routes_core`, `routes_universal`, `routes_robotics`, `routes_cam`, `routes_enterprise`, `routes_analytics` | `ThreadingHTTPServer`, security headers, loopback Host/Origin checks, Bearer auth, `RouteRegistry` (81 `GET` and 155 `POST` routes), and 143 allowlisted static/CAD routes. |
| `universal/` | `project`, `factory_planner`, `assets`, `autolayout`, `flow_layout`, `geometry`, `spatial`, `kinematics`, `conveyors`, `handoffs`, `ports`, `coordination`, `sequence`, `workcell_motion`, `lab_evidence`, `layout_audit`, `qualification`, `release`, `requirements`, `trace`, `traffic` | Multi-plant project schema, DES engine with FIFO genealogy and conveyors, Auto-Plan layout generator, portable asset packing (`X-ForgeTwin-Asset-Package`), URDF kinematics, and release checks. |
| `robotics/` | `cobot_paths`, `studio`, `safety`, `planning`, `external_axis`, `manufacturing`, `gantry`, `gantry_optimizer`, `link_geometry`, `validation`, `accuracy`, `bridge`, `easy_planner`, `heavy_catalog`, `oem_models` | 6-DOF DH kinematics, RRT collision detours, link capsule envelopes, rail/gantry optimization, URDF inspection, SQLite station library, and Godot trajectory sync. |
| `cam/` | `toolpath`, `smart_planner`, `cad_analyzer`, `cad_assist`, `stock_sim`, `surface_study`, `verify3d`, `solid_verify`, `clearance`, `strategy`, `process`, `rest_machining`, `nc_preflight`, `freecad_handoff`, `freecad_bridge` | STEP/STL inspection, 2.5D/3D milling and drilling toolpaths, stock verification, strategy/process comparisons, NC preflight, and FreeCAD macro export. |
| `factory3d/` | `world`, `unified_station`, `factory_motion`, `interference`, `performance`, `godot_export`, `engineering`, `fleet`, `ergonomics`, `motion_profile` | 3D hall editor, A* aisle routing, multi-robot motion compilation, interference checks, ergonomics screening, and Godot 4 export. |
| `enterprise/` | `multiplant_network`, `uav_network`, `automotive_factory`, `fries_factory`, `upstream_supply`, `upstream_transport`, `plm`, `mrp`, `changes`, `capacity`, `lifecycle`, `operations`, `readiness`, `release`, `acceptance`, `archive`, `engineering_overlay`, `industry_catalog` | Classic Automotive, Survey UAV, and Foodworks multi-plant showcases, PLM revisions, MRP netting, capacity counterfactuals, Monte Carlo uncertainty, and run archives. |
| `analytics/` | `workflows`, `studio`, `profiler` | Telemetry CSV/run ingestion, node-graph workflow execution with SQLite storage, and dataset profiling. |

## HTTP routing and security (`industrial_twin.api`)

- `TwinHTTPServer` wires `ROUTES = build_registry()`. `GET` requests check `ROUTES.get_routes` first and fall through to `serve_static` for allowlisted UI assets and `/cad_models/*.glb`. `POST` requests require `Content-Type: application/json`, enforce `ROUTES.max_body_bytes(path)` (default `16 KiB`, up to `26 MiB` for OEM CAD imports and `REQUEST_LIMIT` for portable Universal projects), and dispatch through `ROUTES.post_routes`.
- Heavy multi-plant simulations share `with_network_lock(handler, fn)` backed by a bounded semaphore (`1`), returning HTTP `409` if another network simulation is already running.
- The server binds to `127.0.0.1` by default, checks `Host` and `Origin` headers, sets a strict `Content-Security-Policy`, and refuses non-loopback binds unless `--token-file` (minimum 24 chars) is provided.

## Persistence and core invariants

### Event store (`core/storage.py`)
- SQLite WAL mode with primary key `event_id` and uniqueness constraint `(run_id, seq)`.
- Idempotent inserts (`INSERT OR IGNORE`); each virtual tick writes an immutable `SNAPSHOT` event so `replay(at_s)` can inspect past state without mutating the live plant.
- Resets and restarts create a new `run_id`; older runs stay replayable and can be exported as SHA-256-indexed evidence ZIPs (`/api/v1/evidence.zip`).

### Provenance separation
- **Workspace** (`monitor`, `simulation`, `hybrid`, `commissioning`) is kept separate from **Origin** (`SIMULATED`, `LIVE_SOLVER`, `EMULATED`, `IMPORTED`, `PHYSICAL`).
- Commissioning fixtures and hybrid comparisons run on isolated `Plant` instances and never touch the active runtime.

### Part conservation (`core/simulation.py`)
At every 1-second virtual tick:

`parts_created = parts_delivered + infeed + input_buffer + robot + cnc + outfeed + output_buffer + agv`

Each part token exists in exactly one location; any mismatch pauses the loop and raises immediately.

## CAD and Godot pipeline

- Heavy binary CAD files (`.step`, `.glb`, `.obj`) live under `assets/cad/` and are tracked in Git LFS via `.gitattributes`.
- `core/asset_paths.py` locates STEP and GLB files from the repo root or installed package resources.
- `tools/cad_godot_pipeline.py` enforces triangle budgets (`--max-faces 25000`), Y-up floor grounding, AABB stage collision checks, and SHA-256 parity between `assets/asset_manifest.json` and `godot_factory/assets/asset_manifest.json`.

## Operational boundaries

| Boundary | Implemented | Policy |
|---|---|---|
| Browser UI -> Local Python API | Yes | Whitelisted virtual actions, strict CSP, Host/Origin checks |
| Python API -> SQLite WAL | Yes | Local event, layout, PLM, and library storage |
| Python API -> Post-processor export | Yes (gated) | Fails closed with HTTP `422` until interlock checks + unlock pass |
| Python API -> Live PLC / OPC UA / hardware | No | Not supported; no physical hardware or fieldbus drivers exist |
| Commissioning / replay -> Active runtime | Isolated | Fresh in-memory plants or read-only snapshot lookup |
