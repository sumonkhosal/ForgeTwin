# Robotics & Unified Workcells

## Kinematics, Collision Screening & Live Solvers

- **`cobot_paths.py` & `robot_studio_v028.py`**: Educational DH forward/inverse kinematics (`UR5e`, `UR10e`, `UR16e`), MoveJ joint interpolation, and Cartesian/quaternion MoveL interpolation.
- **`robot_safety_v029.py` & `robot_link_geometry_v034.py`**: Exact piecewise-quadratic segment-to-AABB (`segment_aabb_distance`) and capsule segment-to-segment (`segment_segment_distance`) clearance checks against fixtures, floor, and self-collision.
- **`robot_planning_v030.py`**: Singularity Jacobian diagnostic + seeded bidirectional 6D joint-space RRT-Connect collision detour solver.
- **`unified_station_v044.py`, `robot_validation_v035.py`, `robot_external_axis_v031.py`, `robot_gantry_optimizer_v033.py`**: Full workcell staging, rail/gantry axis coordination, placement sweeps, and controller export interlocks.
- **`heavy_robots_v017.py`**: High-payload reference arms (`KUKA`, `ABB`, `FANUC`, `Yaskawa`, `Kawasaki`) built via `tools/cad_godot_pipeline.py`.

Controller program export enforces **`safety_interlocks.validate_robot_export_gate()`**: joint-angle limits, velocity/acceleration bounds, floor/fixture/self-collision clearances, and schema gate signatures must pass before export is unlocked.
