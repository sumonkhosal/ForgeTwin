# CAM & CNC Engineering

## Modules & Live Solvers

- **`cam_cad_v022.py` & `cam_verify3d_v023.py`**: OpenCascade (OCP) B-Rep STEP topology recognition (through/blind pockets, holes, stock bounds) and sampled 3D target stock verification.
- **`smart_cam_v020.py` & `cam_v013.py`**: Deterministic 2.5D drilling, pocketing, facing, and profiling planner with nearest-neighbor + 2-opt rapid minimization and virtual fixture keepout checks.
- **`cam_surface_v023.py`**: 3-axis ball-nose heightfield ray-intersection finishing planner on continuous gentle slopes.
- **`cam_strategy_v025.py` / `cam_process_v026.py` / `cam_solid_v024.py` / `cam_clearance_v024.py`**: Strategy cycle comparisons, holder clearance screening, and volumetric solid verification.
- **`live_solvers.py`**: Dynamically computes CNC station toolpaths from input stock and feature envelopes rather than relying on static `SAMPLE` files.

## Export Locks

All G-code generation/download paths enforce **`safety_interlocks.validate_cam_export_gate()`**: rapid clearance above `safe_z_mm`, spindle RPM within cutter/spindle limits, feed & plunge bounds within safe envelopes, zero keepout/holder collisions, and syntactic `nc_preflight_v013` verification must pass before unlocking G-code export. See [SAFETY_INTERLOCKS.md](SAFETY_INTERLOCKS.md).
