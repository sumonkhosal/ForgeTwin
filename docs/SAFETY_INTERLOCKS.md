# Programmatic Safety & Shop-Floor Export Interlocks

## Policy

ForgeTwin **never** unlocks G-code (`.ngc`) or robot-controller program export via warning-only filenames (`_NOT_EXECUTABLE.txt`, `_unverified.ngc`) alone. Both Python APIs and HTTP export handlers enforce [`core/safety_interlocks.py`](../src/industrial_twin/core/safety_interlocks.py) (`SafetyInterlockError` -> **HTTP 422**).

## 1. CAM / CNC Export Gate (`validate_cam_export_gate` / `export_gated_gcode`)

Blocks `POST /api/v1/cam/export-gcode` unless **every** check passes:
1. **Schema Interlock**: Explicit `safety_interlock` object requiring `post_processor_locked == False`, `collision_checked == True`, and `feed_speed_checked == True`.
2. **Collision & Rapid Clearance Screening**: Rejects any segment intersecting declared `fixture_keepouts`, moves outside `MACHINE` axis travel bounds (`x_travel_mm`, `y_travel_mm`, `z_travel_mm`), or horizontal `G0` rapids dipping below `safe_z_mm`.
3. **Feed, Spindle RPM & NC Preflight**: Enforces bounded positive cutting feeds per tool envelope (`<= min(900, 3 * example_feed)` for drills, `<= min(2200, 3 * example_feed)` for mills), spindle RPM in `[100, min(tool.max_rpm, MACHINE.spindle_max_rpm)]`, and `nc_preflight_v013.preflight()` passing without errors, issuing a SHA-256 `gate_digest` on unlock.

## 2. Robot Controller Export Gate (`validate_robot_export_gate` / `export_robot_controller_program`)

Blocks `POST /api/v1/unified-station/export-controller` (and gated `POST /api/v1/unified-station/draft` requests when hardware/controller flags are supplied) unless **every** check passes:
1. **Schema Interlock**: Explicit `safety_interlock` object requiring `post_processor_locked == False`, `collision_checked == True`, `joint_limits_checked == True`, and `feed_speed_checked == True`.
2. **Joint Limit Checks**: Verifies all raw `MoveJ` targets and every sampled trajectory configuration remain strictly inside the 6-axis `LIMITS`.
3. **Collision & Floor Screening**: Runs `unified_station_v044.evaluate()` over every interpolated frame — rejects unsupported instructions (`MoveC`, `Call`, etc.), obstacle/self-collision contacts (`contact_samples > 0`), and link positions penetrating below `-0.05 m`.
4. **Joint & TCP Speed Limits**: Inspects unclamped raw program steps before compilation — rejects `SetSpeed` outside `[5%, 150%]`, effective `MoveJ` joint speed outside `(0, 2.0] rad/s`, and effective `MoveL` TCP speed outside `(0, 0.5] m/s`, issuing a deterministic SHA-256 `gate_digest` on unlock.
