# Local JSON API v1

Default base URL: `http://127.0.0.1:8765`. The application is local-only by default. Remote binding requires a bearer token (`--token-file`, minimum 24 chars) and an independently configured secure reverse proxy. Endpoints are **not suitable for production OT networks**.

## Domain router surface (`src/industrial_twin/api/`)

All 81 `GET` and 155 `POST` endpoints are registered in `industrial_twin.api.server.ROUTES` (`RouteRegistry`) across six route modules:

| Router Module | Path Prefixes | Highlights |
|---|---|---|
| `api/routes_core.py` | `/api/v1/{health,metadata,state,events,runs,replay,scenarios,layout,notes,world3d,fries,engineering,automotive,factory-motion,unified-station}/*` | Core runtime, replay, evidence ZIPs, 3D hall A* routing, factory motion, and safety-gated robot controller export (`HTTP 422` when locked). |
| `api/routes_universal.py` | `/api/v1/universal/*` | Multi-plant schema, DES run, Auto-Plan layout, conveyors, handoffs, spatial ports, coordination, sequence, URDF/kinematics, bottleneck solver, and releases. |
| `api/routes_robotics.py` | `/api/v1/{robot-studio,robot-geometry,robot-manufacturing,robot-external-axis,robot-accuracy,robotcells,robotpaths,gantry,gantry-optimizer,cobots,heavy-robots,motion}/*` | 6-DOF kinematics, live RRT solver, link collision capsules, gantry optimizer, OEM cobot CAD import (`26 MiB` limit). |
| `api/routes_cam.py` | `/api/v1/{cam,production-studio}/*` | STEP/STL B-Rep inspection, 2.5D/3D toolpaths, stock sim, strategy/process labs, FreeCAD handoff, and safety-gated G-code export (`HTTP 422` when locked). |
| `api/routes_enterprise.py` | `/api/v1/{enterprise,multiplant,uav-network}/*` | Classic & Survey UAV multi-plant simulations, PLM revisions, engineering change releases, capacity counterfactuals, uncertainty, and run archives. |
| `api/routes_analytics.py` | `/api/v1/analytics/*` | Runtime trend downsampling, telemetry CSV workflows, visual DAG studio execution, and dataset profiling. |

Programmatic introspection: `python -c "from industrial_twin.api import ROUTES; print(ROUTES.describe())"`.

---

## Core Pilot Read Endpoints

| Method | Path | Behavior |
|---|---|---|
| GET | `/api/v1/health` | Local service health |
| GET | `/api/v1/metadata` | Mode/origin capability declaration and catalog |
| GET | `/api/v1/state` | Current synthetic plant state |
| GET | `/api/v1/events?after_seq=0&limit=100` | Ordered non-snapshot event page; max 1000 |
| GET | `/api/v1/events.csv` | Export at most 1000 non-snapshot events (currently earliest of current run) |
| GET | `/api/v1/runs` | Available recorded runs (up to 50) |
| GET | `/api/v1/replay/bounds?run_id=...` | Recorded run time bounds |
| GET | `/api/v1/replay?at_s=40&run_id=...` | Saved snapshot at requested virtual time |
| GET | `/api/v1/hybrid/compare?steps=180` | Two independent synthetic runs; 20–1200 steps |
| GET | `/api/v1/commissioning/tests` | Seven isolated virtual test fixtures |
| GET | `/api/v1/planner/route?start=dock&end=output_buffer` | Deterministic Dijkstra waypoint route |

## Mutating virtual-only endpoints

Request body must be a JSON object with `Content-Type: application/json`.

| Method | Path | Example body |
|---|---|---|
| POST | `/api/v1/simulation/action` | `{"action":"pause"}` |
| POST | `/api/v1/simulation/action` | `{"action":"start"}` |
| POST | `/api/v1/simulation/action` | `{"action":"step"}` |
| POST | `/api/v1/simulation/action` | `{"action":"advance","steps":60}` |
| POST | `/api/v1/simulation/action` | `{"action":"reset"}` |
| POST | `/api/v1/simulation/fault` | `{"fault":"cnc_failure","enabled":true}` |

Permitted fault IDs: `outfeed_jam`, `cnc_failure`, `robot_failure`, `agv_failure`, `sensor_stuck_on`, `telemetry_disconnect`.

### Example: pause the simulator

```bash
curl -X POST http://127.0.0.1:8765/api/v1/simulation/action \
  -H 'Content-Type: application/json' \
  -d '{"action":"pause"}'
```

The API intentionally has no actuator-setpoint endpoint, PLC register writer, control-topic bridge, safety override or generic command dispatch.

## Contract limitations

- No pagination of snapshots; event list is page-limited, and CSV exports up to 1000 non-snapshot events in this version.
- No API keys by role, user accounts, RBAC or multi-tenant boundaries.
- The backend will not expose a listening private-server interface without a bearer token, but does not itself implement TLS.
- A current snapshot's `quality_qualified_oee` is deliberately `null` without validated production and quality data.
- No promised telemetry throughput, availability or industrial latency guarantees.

## ForgeTwin Studio v0.2 additional endpoints

All endpoints are localhost-only by default and respond with JSON except `/api/v1/events.csv`. If token authentication was configured, use `Authorization: Bearer <secret>`. Same-origin request checks apply.

| Method | URL | Function |
|---|---|---|
| GET | `/api/v1/scenarios` | Return five reference presets and parameter limits |
| POST | `/api/v1/scenarios/apply` | Start a paused run from a preset and optional integer overrides |
| POST | `/api/v1/simulation/speed` | Set virtual step duration in wall-clock seconds (0.05–5.0) |
| GET | `/api/v1/scenarios/study?horizon_s=600` | Independent deterministic parameter comparison; horizon 30–3600 seconds |
| GET | `/api/v1/analytics/trends?max_points=160` | Downsampled immutable virtual-time checkpoint analytics |
| GET | `/api/v1/analytics/events` | Count non-snapshot events by type |
| GET | `/api/v1/trace/part?part_id=W00001` | Retrieve source events for a simulated workpiece |
| GET | `/api/v1/report/run` | Produce a synthetic engineering-evidence JSON report |

Example request to create a separate, paused simulation:

```http
POST /api/v1/scenarios/apply
Content-Type: application/json

{"preset":"slow_cnc","overrides":{"cnc_process_s":18,"input_capacity":4}}
```

A rejected request returns HTTP 400 and does not reset the active run. Configuration fields must be integers within the documented schema. Physical command endpoints do **not** exist.

---

## ForgeTwin Studio 0.3 additions

The following endpoints use the same loopback-only / bearer-token security policy described in `docs/SECURITY.md`. All observations and engineering comparisons are **simulation-only**. Mutations require `Content-Type: application/json`; request size is capped at 16 KiB.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/v1/scenarios/library` | Enumerate saved user-defined configuration templates |
| POST | `/api/v1/scenarios/library/save` | Save `{name, description, configuration}`; no effect on active run |
| POST | `/api/v1/scenarios/library/delete` | Delete a saved template by `template_id` |
| POST | `/api/v1/scenarios/study` | Run independent 5-variant study with `{horizon_s, overrides}` (edited draft) |
| GET | `/api/v1/layout` | Retrieve seven-asset plan-view configuration and revision |
| POST | `/api/v1/layout/save` | Save `{positions, expected_revision}` with strict footprint validation |
| POST | `/api/v1/layout/reset` | Restore original drawing with `{expected_revision}`; creates a revision |
| GET | `/api/v1/notes?run_id=...` | Read timestamped notes for a recorded run |
| POST | `/api/v1/notes/add` | Add `{run_id, at_s?, severity, note}` to a recorded run |
| POST | `/api/v1/notes/delete` | Delete `{run_id, note_id}` |
| GET | `/api/v1/runs/compare?ids=ID1,ID2` | Compare 2–3 recorded simulation runs (UI currently selects 2) |
| GET | `/api/v1/evidence.zip?run_id=...` | Download bounded run evidence including hashes, event CSV and notes |

### Layout contract

`positions` maps exactly seven known equipment `asset_id` strings to `[x, y, z]` values, measured in metres. `z` is fixed. Equipment footprints must stay inside the 14 × 11 m nominal hall and may not overlap within the **0.1 m drawing-margin test**. `expected_revision` must match the current SQLite layout revision. This is not a formal collision/safety-clearance test. Logical process paths and simulation timing remain independent of layout drawing edits.

### Versioned evidence ZIP

Each archive contains `run_report.json`, `events.csv`, `notes.json`, `event_counts.json`, and `manifest.json`. The manifest provides SHA-256 digests and byte lengths for the other four files. These are integrity checks, **not** a digital signature or independent certification. The exporter rejects runs with more than 20,000 recorded events; the full event data is never silently truncated.

### Persistent template and note limits

Template names: 1–60 characters; descriptions: 0–240 characters; up to 100 saved templates. Notes: 1–400 characters, one of `info|warning|critical`, up to 500 notes per recorded run. The note timestamp must fall within the run's recorded virtual-time range. Deleted notes cannot be reconstructed from the active note table; this is not an append-only compliance audit.
