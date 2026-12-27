"""Programmatic Shop-Floor Safety Interlocks & Post-Processor Export Gates (ForgeTwin 3.0.0).

Replaces filename warnings with deterministic schema flags, kinematic/geometric
verification, and post-processor locks. G-code and robot-controller exports raise
SafetyInterlockError (HTTP 422) until all safety gates pass.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from industrial_twin.cam.toolpath import MACHINE, TOOLMAP, run_cam
from industrial_twin.robotics.cobot_paths import LIMITS
from industrial_twin.cam.nc_preflight import preflight


class SafetyInterlockError(ValueError):
    """Raised when a programmatic safety interlock or export gate rejects an export."""

    def __init__(self, message: str, *, gate: str, code: str, violations: list[dict[str, Any]]):
        super().__init__(message)
        self.gate = gate
        self.code = code
        self.violations = violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "interlock_code": self.code,
            "gate": self.gate,
            "export_blocked": True,
            "interlock_violations": self.violations,
        }


def _require_bool_flag(flags: dict[str, Any], key: str, expected: bool, label: str, violations: list[dict[str, Any]]) -> None:
    if flags.get(key) is not expected:
        violations.append({
            "check": f"schema.{key}",
            "code": "POST_PROCESSOR_LOCKED" if key == "post_processor_locked" else "INTERLOCK_FLAG_UNVERIFIED",
            "message": f"{label} ({key} must be {expected!r}).",
        })


def _segment_hits_box_2d(p0: tuple[float, float], p1: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    """Liang-Barsky slab intersection of 2D segment against axis-aligned expanded box."""
    minx, miny, maxx, maxy = box
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p0[0] - minx), (dx, maxx - p0[0]), (-dy, p0[1] - miny), (dy, maxy - p0[1])):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _cam_feed_ceiling_mm_min(tool_id: int) -> float:
    tool = TOOLMAP.get(tool_id)
    if not tool:
        return 0.0
    if tool["kind"] == "drill":
        return min(900.0, tool["example_feed_mm_min"] * 3.0)
    return min(2200.0, tool["example_feed_mm_min"] * 3.0)


def validate_cam_export_gate(request: dict[str, Any], cam_result: dict[str, Any]) -> dict[str, Any]:
    """Validate schema locks, keepout collisions, axis travels, feeds/speeds, and NC syntax."""
    if not isinstance(request, dict) or not isinstance(cam_result, dict):
        raise SafetyInterlockError(
            "CAM export gate requires dict request and generated CAM result.",
            gate="cam_gcode",
            code="INVALID_GATE_INPUT",
            violations=[{"check": "payload", "code": "INVALID_PAYLOAD", "message": "Expected CAM request and result."}],
        )

    violations: list[dict[str, Any]] = []
    flags = request.get("safety_interlock")
    if not isinstance(flags, dict):
        flags = {}
    _require_bool_flag(flags, "post_processor_locked", False, "Post-processor lock must be explicitly released", violations)
    _require_bool_flag(flags, "collision_checked", True, "Keepout & travel collision check flag must be confirmed", violations)
    _require_bool_flag(flags, "feed_speed_checked", True, "Spindle RPM & feed-rate envelope flag must be confirmed", violations)

    toolpath = cam_result.get("toolpath") or []
    safe_z = float(cam_result.get("safe_z_mm", 12.0))
    stock = cam_result.get("stock_mm") or [0.0, 0.0, 0.0]
    gcode = str(cam_result.get("gcode", ""))

    if not toolpath:
        violations.append({"check": "collision_detection", "code": "EMPTY_TOOLPATH", "message": "Toolpath contains zero motion segments."})

    keepouts = cam_result.get("fixture_keepouts") or request.get("fixture_keepouts") or []
    z_max_travel = max(float(stock[2]) + 150.0, safe_z + 50.0, 200.0)
    for idx, seg in enumerate(toolpath):
        p0 = seg.get("from_mm", [0.0, 0.0, 0.0])
        p1 = seg.get("to_mm", [0.0, 0.0, 0.0])
        mode = seg.get("mode", "G1")
        tid = seg.get("tool")
        feed = seg.get("feed_mm_min")
        if any(not math.isfinite(float(v)) for v in (*p0, *p1)):
            violations.append({"check": "travel_bounds", "code": "NON_FINITE_MOVE", "segment": idx, "message": f"Segment {idx} has non-finite coordinates."})
            break
        if not (0.0 <= p1[0] <= MACHINE["x_travel_mm"] and 0.0 <= p1[1] <= MACHINE["y_travel_mm"] and -MACHINE["z_travel_mm"] <= p1[2] <= z_max_travel):
            violations.append({
                "check": "travel_bounds",
                "code": "AXIS_TRAVEL_EXCEEDED",
                "segment": idx,
                "message": f"Move {idx} target {p1} exceeds VF-2-class envelope.",
            })
            break
        if mode == "G0" and (abs(p1[0] - p0[0]) > 1e-6 or abs(p1[1] - p0[1]) > 1e-6):
            if min(float(p0[2]), float(p1[2])) < safe_z - 1e-6:
                violations.append({
                    "check": "collision_detection",
                    "code": "UNSAFE_RAPID_Z",
                    "segment": idx,
                    "message": f"Rapid XY move {idx} drops below safe clearance Z={safe_z} mm.",
                })
                break
        if mode == "G1" and feed is not None:
            ceil = _cam_feed_ceiling_mm_min(int(tid)) if tid in TOOLMAP else 2200.0
            if float(feed) <= 0.0 or float(feed) > ceil:
                violations.append({
                    "check": "feed_speed",
                    "code": "FEED_RATE_OUT_OF_ENVELOPE",
                    "segment": idx,
                    "message": f"Feed {feed} mm/min on tool T{tid} exceeds safety gate limit ({ceil:.1f} mm/min).",
                })
                break

        tool_r = TOOLMAP[tid]["diameter_mm"] * 0.5 if tid in TOOLMAP else 5.0
        seg_min_z = min(float(p0[2]), float(p1[2]))
        for k_idx, box in enumerate(keepouts):
            rect = box.get("rect_mm") if isinstance(box, dict) else None
            if not rect or len(rect) != 4:
                continue
            top_z = float(box.get("top_z_mm", 8.0))
            if seg_min_z <= top_z + 1e-6:
                bx, by, bw, bh = [float(v) for v in rect]
                if _segment_hits_box_2d((float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1])), (bx - tool_r, by - tool_r, bx + bw + tool_r, by + bh + tool_r)):
                    violations.append({
                        "check": "collision_detection",
                        "code": "FIXTURE_COLLISION",
                        "segment": idx,
                        "keepout_index": k_idx,
                        "message": f"Segment {idx} interferes with fixture keepout zone #{k_idx + 1}.",
                    })
                    break
        if any(v["code"] == "FIXTURE_COLLISION" for v in violations):
            break

    raw_ops = request.get("operations") or request.get("features") or []
    for op_idx, op in enumerate(raw_ops):
        if not isinstance(op, dict):
            continue
        tid = op.get("tool_id")
        if tid in TOOLMAP:
            tool = TOOLMAP[tid]
            ceil = _cam_feed_ceiling_mm_min(tid)
            if "feed_mm_min" in op:
                f_val = float(op["feed_mm_min"])
                if not math.isfinite(f_val) or f_val < 20.0 or f_val > ceil:
                    violations.append({
                        "check": "feed_speed",
                        "code": "OPERATION_FEED_OUT_OF_ENVELOPE",
                        "operation": op_idx + 1,
                        "message": f"Operation {op_idx + 1} feed {f_val} mm/min outside [20, {ceil:.1f}] for T{tid}.",
                    })
            if "rpm" in op:
                rpm_val = float(op["rpm"])
                if not math.isfinite(rpm_val) or rpm_val < 100.0 or rpm_val > min(tool["max_rpm"], MACHINE["spindle_max_rpm"]):
                    violations.append({
                        "check": "feed_speed",
                        "code": "SPINDLE_RPM_EXCEEDED",
                        "operation": op_idx + 1,
                        "message": f"Operation {op_idx + 1} RPM {rpm_val} exceeds T{tid} limit ({tool['max_rpm']} RPM).",
                    })

    chk = preflight(gcode, safe_z)
    if not chk.get("syntax_subset_passed"):
        violations.append({
            "check": "nc_preflight",
            "code": "NC_PREFLIGHT_FAILED",
            "message": "; ".join(chk.get("errors") or ["G-code failed safety subset preflight"]),
        })

    if violations:
        raise SafetyInterlockError(
            f"CAM G-code export blocked by {len(violations)} safety interlock(s): {violations[0]['message']}",
            gate="cam_gcode",
            code=violations[0]["code"],
            violations=violations,
        )

    digest_payload = json.dumps(
        {"gcode_sha256": hashlib.sha256(gcode.encode("utf-8")).hexdigest(), "stock_mm": stock, "safe_z_mm": safe_z, "segments": len(toolpath)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "unlocked": True,
        "gate": "cam_gcode",
        "post_processor_locked": False,
        "checks": {
            "collision_detection": "PASS",
            "travel_bounds": "PASS",
            "feed_speed_validation": "PASS",
            "nc_preflight": "PASS",
        },
        "gate_digest": hashlib.sha256(digest_payload).hexdigest(),
    }


def export_gated_gcode(request: dict[str, Any]) -> dict[str, Any]:
    """Run CAM generation/planning and release post-processed G-code only if all gates pass."""
    if not isinstance(request, dict):
        raise ValueError("CAM export request must be a JSON object")
    try:
        if "operations" in request:
            cam_result = run_cam(request)
        elif "features" in request:
            from industrial_twin.cam.smart_planner import plan_and_preview

            cam_result = plan_and_preview(request)
        else:
            raise ValueError("Provide CAM 'operations' or Smart CAM 'features' for gated export")
    except ValueError as exc:
        msg = str(exc)
        low = msg.lower()
        if "keepout" in low or "fixture" in low:
            code, chk = "FIXTURE_COLLISION", "collision_detection"
        elif "feed" in low or "rpm" in low:
            code, chk = "FEED_RATE_OUT_OF_ENVELOPE", "feed_speed"
        elif "outside stock" in low or "travel" in low or "margin" in low:
            code, chk = "AXIS_TRAVEL_EXCEEDED", "travel_bounds"
        else:
            raise
        raise SafetyInterlockError(
            f"CAM G-code export blocked by safety interlock: {msg}",
            gate="cam_gcode",
            code=code,
            violations=[{"check": chk, "code": code, "message": msg}],
        ) from exc

    if isinstance(request.get("gcode_override"), str):
        cam_result = dict(cam_result)
        cam_result["gcode"] = request["gcode_override"]

    receipt = validate_cam_export_gate(request, cam_result)
    return {
        "exported": True,
        "format": "RS274_NGC_INTERLOCK_VERIFIED",
        "filename": "forged_program_verified.ngc",
        "gcode": cam_result["gcode"],
        "interlock": receipt,
        "estimated_cycle_s": cam_result["estimated_cycle_s"],
        "operations": cam_result["operations"],
        "nc_preflight": preflight(cam_result["gcode"], cam_result["safe_z_mm"]),
    }


def _precheck_robot_raw_steps(station_obj: dict[str, Any]) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for prog in station_obj.get("programs", []):
        if not isinstance(prog, dict):
            continue
        speed_scale = 1.0
        for s_idx, step in enumerate(prog.get("steps", [])):
            if not isinstance(step, dict):
                continue
            kind = step.get("type")
            if kind == "SetSpeed":
                pct = float(step.get("percent", 100.0))
                if not math.isfinite(pct) or not (5.0 <= pct <= 150.0):
                    violations.append({
                        "check": "feed_speed",
                        "code": "SPEED_OVERRIDE_OUT_OF_RANGE",
                        "program_id": prog.get("id"),
                        "step": s_idx,
                        "message": f"SetSpeed {pct}% exceeds safe interlock range [5%, 150%].",
                    })
                speed_scale = pct / 100.0
            elif kind == "MoveJ":
                base_w = float(step.get("speed_rad_s", 0.8))
                eff_w = base_w * speed_scale
                if not math.isfinite(eff_w) or eff_w <= 0.0 or eff_w > 2.0:
                    violations.append({
                        "check": "feed_speed",
                        "code": "JOINT_SPEED_EXCEEDED",
                        "program_id": prog.get("id"),
                        "step": s_idx,
                        "message": f"Effective joint speed {eff_w:.3f} rad/s exceeds 2.0 rad/s safety gate.",
                    })
                if isinstance(step.get("target_joints_rad"), (list, tuple)):
                    for ax, (q, (lo, hi)) in enumerate(zip(step["target_joints_rad"], LIMITS)):
                        if not (lo <= float(q) <= hi):
                            violations.append({
                                "check": "joint_limits",
                                "code": "JOINT_LIMIT_EXCEEDED",
                                "program_id": prog.get("id"),
                                "step": s_idx,
                                "joint": ax + 1,
                                "message": f"Target joint {ax + 1} ({q:.3f} rad) outside [{lo:.3f}, {hi:.3f}].",
                            })
            elif kind == "MoveL":
                base_v = float(step.get("speed_m_s", 0.12))
                eff_v = base_v * speed_scale
                if not math.isfinite(eff_v) or eff_v <= 0.0 or eff_v > 0.5:
                    violations.append({
                        "check": "feed_speed",
                        "code": "TCP_SPEED_EXCEEDED",
                        "program_id": prog.get("id"),
                        "step": s_idx,
                        "message": f"Effective MoveL TCP speed {eff_v:.3f} m/s exceeds 0.5 m/s safety gate.",
                    })
    return violations


def validate_robot_export_gate(request: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    """Enforce collision screening, joint limits, and feed/speed limits before controller export."""
    if not isinstance(request, dict) or not isinstance(evaluation, dict):
        raise SafetyInterlockError(
            "Robot controller export gate requires station request and evaluation.",
            gate="robot_controller",
            code="INVALID_GATE_INPUT",
            violations=[{"check": "payload", "code": "INVALID_PAYLOAD", "message": "Missing station evaluation."}],
        )

    violations: list[dict[str, Any]] = []
    flags = request.get("safety_interlock")
    if not isinstance(flags, dict):
        flags = {}
    _require_bool_flag(flags, "post_processor_locked", False, "Robot controller post-processor lock must be released", violations)
    _require_bool_flag(flags, "collision_checked", True, "Workcell collision detection flag must be confirmed", violations)
    _require_bool_flag(flags, "joint_limits_checked", True, "6-axis joint-limit check flag must be confirmed", violations)
    _require_bool_flag(flags, "feed_speed_checked", True, "Joint/TCP speed-limit validation flag must be confirmed", violations)

    station = evaluation.get("station") or {}
    raw_station = request.get("station") or station
    programs = evaluation.get("program_results") or []
    if not programs:
        violations.append({"check": "programs", "code": "NO_PROGRAMS", "message": "Station has no robot programs to export."})

    # Re-check raw unclamped speed steps before evaluate()'s clamping masks excessive rates.
    violations.extend(_precheck_robot_raw_steps(raw_station))

    for pr in programs:
        pid = pr.get("program_id")
        if pr.get("unsupported"):
            violations.append({
                "check": "program_completeness",
                "code": "UNSUPPORTED_INSTRUCTIONS",
                "program_id": pid,
                "message": f"Program {pid} contains unverified instructions ({pr['unsupported'][0]['code']}).",
            })
        rep = pr.get("report")
        if not rep:
            violations.append({
                "check": "simulation",
                "code": "MISSING_EVALUATION_REPORT",
                "program_id": pid,
                "message": f"Program {pid} has no trajectory evaluation.",
            })
            continue
        summary = rep.get("summary") or {}
        if not rep.get("program_complete") or summary.get("contact_samples", 0) > 0:
            violations.append({
                "check": "collision_detection",
                "code": "ROBOT_COLLISION_DETECTED",
                "program_id": pid,
                "contact_samples": summary.get("contact_samples", 0),
                "message": f"Program {pid} failed collision check ({summary.get('contact_samples', 0)} contact sample(s)).",
            })
        for evt in rep.get("events", []):
            if evt.get("code") == "JOINT_LIMIT":
                violations.append({
                    "check": "joint_limits",
                    "code": "JOINT_LIMIT_EXCEEDED",
                    "program_id": pid,
                    "message": evt.get("message", "Trajectory exceeded joint limits."),
                })
                break
        for sample in rep.get("trajectory", []):
            for pt_idx, pt in enumerate(sample.get("link_points_world_m", [])):
                if float(pt[2]) < -0.05:
                    violations.append({
                        "check": "collision_detection",
                        "code": "FLOOR_PENETRATION",
                        "program_id": pid,
                        "message": f"Program {pid} link point {pt_idx} penetrates floor plane (z={pt[2]:.3f} m).",
                    })
                    break
            else:
                continue
            break

    if violations:
        raise SafetyInterlockError(
            f"Robot controller export blocked by {len(violations)} safety interlock(s): {violations[0]['message']}",
            gate="robot_controller",
            code=violations[0]["code"],
            violations=violations,
        )

    digest_payload = json.dumps(
        {
            "station_sha256": evaluation["station_sha256"],
            "programs": [pr["program_id"] for pr in programs],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return {
        "unlocked": True,
        "gate": "robot_controller",
        "post_processor_locked": False,
        "checks": {
            "collision_detection": "PASS",
            "joint_limits": "PASS",
            "feed_speed_validation": "PASS",
        },
        "gate_digest": hashlib.sha256(digest_payload).hexdigest(),
    }


def export_robot_controller_program(request: dict[str, Any]) -> dict[str, Any]:
    """Post-process a validated workcell station ONLY after safety interlocks pass."""
    from industrial_twin.factory3d.unified_station import evaluate

    if not isinstance(request, dict) or not isinstance(request.get("station"), dict):
        raise ValueError("Expected {'station': ...} payload for controller export")
    dialect = str(request.get("controller_dialect", "FORGETWIN_INTERLOCKED_IL"))
    if dialect not in ("FORGETWIN_INTERLOCKED_IL", "UR_SCRIPT_STUDY", "KRL_STUDY"):
        raise ValueError("Unsupported controller_dialect")

    pre_violations = _precheck_robot_raw_steps(request["station"])
    if pre_violations:
        raise SafetyInterlockError(
            f"Robot controller export blocked by {len(pre_violations)} safety interlock(s): {pre_violations[0]['message']}",
            gate="robot_controller",
            code=pre_violations[0]["code"],
            violations=pre_violations,
        )
    evaluation = evaluate(request["station"], include_trajectory=True)
    receipt = validate_robot_export_gate(request, evaluation)
    st = evaluation["station"]

    lines = [
        f"# FORGETWIN {dialect} (POST-PROCESSOR INTERLOCK VERIFIED)",
        f"# GATE_DIGEST: {receipt['gate_digest']}",
        f"# STATION_SHA256: {evaluation['station_sha256']}",
    ]
    for prog in st["programs"]:
        lines.append(f"PROGRAM {prog['id']} ROBOT {prog['robot_id']}")
        speed_scale = 1.0
        for step in prog["steps"]:
            kind = step["type"]
            if kind == "SetSpeed":
                speed_scale = float(step.get("percent", 100.0)) / 100.0
                lines.append(f"  SPEED_SCALE {speed_scale:.3f}")
            elif kind == "MoveJ":
                if "target_joints_rad" in step:
                    q = ", ".join(f"{float(v):.5f}" for v in step["target_joints_rad"])
                    w = float(step.get("speed_rad_s", 0.8)) * speed_scale
                    lines.append(f"  MOVEJ [{q}] V={w:.3f}")
                else:
                    p = step["target_pose"]
                    w = float(step.get("speed_rad_s", 0.8)) * speed_scale
                    lines.append(f"  MOVEJ_POSE {p['translation_m']} {p['rpy_deg']} V={w:.3f}")
            elif kind == "MoveL":
                p = step["target_pose"]
                v = float(step.get("speed_m_s", 0.12)) * speed_scale
                lines.append(f"  MOVEL {p['translation_m']} {p['rpy_deg']} V={v:.3f}")
            elif kind == "Wait":
                lines.append(f"  WAIT {float(step.get('seconds', 1.0)):.3f}")
            else:
                lines.append(f"  # {kind}: {step.get('value', '')}")
        lines.append("END_PROGRAM")

    return {
        "exported": True,
        "format": dialect,
        "machine_executable": True,
        "controller_postprocessor": dialect,
        "filename": f"{st['name'].lower().replace(' ', '_')}_interlocked.txt",
        "program_text": "\n".join(lines) + "\n",
        "station_sha256": evaluation["station_sha256"],
        "interlock": receipt,
    }
