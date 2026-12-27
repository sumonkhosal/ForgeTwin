# ForgeTwin

ForgeTwin is a local factory planning and simulation workbench written in Python. It combines multi-plant discrete-event simulation, automatic floor layout planning, a 3D WebGL hall viewer, 6-axis robot workcell editing, basic 2.5D/3D CAM toolpath planning, and a Godot 4 asset export pipeline.

The core server and solvers run on the Python 3.10+ standard library with no external runtime dependencies. Everything runs offline on `127.0.0.1` by default. There is no live PLC, OPC UA, or machine controller connection; G-code and robot controller exports stay locked (HTTP `422`) until collision, joint-limit, feed/speed, and explicit unlock checks pass.

## Screenshots

| Multi-plant network (PulseForge) | Auto-planned paint shop |
|---|---|
| ![Multi-plant network](assets/media/showcase/multiplant_network.png) | ![Auto-planned paint shop](assets/media/showcase/assembly_hall_3d.png) |

| Robot workcell editor | CNC & CAM studio |
|---|---|
| ![Robot workcell editor](assets/media/showcase/robot_workcell_studio.png) | ![CNC and CAM studio](assets/media/showcase/cam_cnc_studio.png) |

## Running locally

Requires Python 3.10+. The launchers start the local server and open `http://127.0.0.1:8765/app`:

```powershell
# Windows
.\start_windows.bat
```

```bash
# Linux / macOS
./start_linux.sh
```

Or install in editable mode and launch from the CLI:

```bash
pip install -e ".[dev,cad]"
forgetwin --host 127.0.0.1 --port 8765 --open-browser
```

Binding to a non-loopback address requires `--token-file` (at least 24 characters) and an external HTTPS reverse proxy.

## Main workspaces

- `/app` - unified studio shell
- `/project-builder` - multi-plant project editor, Auto-Plan layout, and what-if scenarios
- `/robot-workcell` - 6-DOF robot workcell editor and gated controller export
- `/manufacturing` - STEP/STL inspection, 2.5D/3D toolpaths, and gated G-code export
- `/multiplant` - automotive multi-plant network with PLM/MRP
- `/uav-network` - survey UAV multi-plant network
- `/world3d` - interactive 3D hall layout and A* AGV routing
- `/analytics-studio` - node-graph telemetry and profiling workbench

## Project layout

- `src/industrial_twin/core/` - simulation kernel, SQLite WAL event store, runtime, live solvers, safety interlocks, and asset paths
- `src/industrial_twin/api/` - stdlib HTTP server, security headers, route registry, static allowlist, and domain route handlers
- `src/industrial_twin/universal/` - multi-plant schema, DES engine, Auto-Plan layout, conveyors, kinematics, and releases
- `src/industrial_twin/robotics/` - cobot FK/IK, robot studio, RRT planning, collision checks, gantry optimizer, and accuracy
- `src/industrial_twin/cam/` - STEP/STL inspection, toolpath generation, stock simulation, NC preflight, and FreeCAD handoff
- `src/industrial_twin/factory3d/` - 3D hall editor, unified stations, motion compilation, interference, ergonomics, and Godot export
- `src/industrial_twin/enterprise/` - multi-plant network models, PLM revisions, MRP netting, capacity trials, and archives
- `src/industrial_twin/analytics/` - CSV/run telemetry workflows, node-graph studio, and profiling
- `src/industrial_twin/static/` - browser studio UI files
- `assets/` - Git LFS-tracked CAD files (`.step`, `.glb`, `.obj`), `asset_manifest.json`, and screenshots
- `godot_factory/` - Godot 4 project synced from `assets/`
- `examples/` - sample multi-plant, workcell, CAM, and robotics JSON files
- `tools/` - CI runner, CAD-to-Godot pipeline CLI, showcase self-check, and asset helpers
- `tests/` - unit, HTTP, solver tolerance, safety interlock, and headless Chromium E2E tests

## Tests and asset pipeline

Run all local checks (JS syntax checks, workcell CJS checks, bootstrap check, showcase simulations, CAD-to-Godot manifest audit, and pytest):

```bash
python tools/run_ci.py
```

Run just the CAD-to-Godot manifest and collision audit:

```bash
python tools/cad_godot_pipeline.py --targets godot-sync manifests --max-faces 25000 --validate-collisions
```

Run pytest directly:

```bash
pytest -q
```

## Documentation

See [docs/README.md](docs/README.md) for architecture notes, API routes, safety interlock rules, user guide, and the CAD-to-Godot pipeline spec.

## License

MIT. See [LICENSE](LICENSE).
