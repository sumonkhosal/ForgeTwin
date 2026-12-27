"""Programmatic shop-floor safety interlocks & HTTP 422 post-processor gate tests."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from industrial_twin.cam_v013 import SAMPLE_CAM
from industrial_twin.runtime import Runtime
from industrial_twin.safety_interlocks import (
    SafetyInterlockError,
    export_gated_gcode,
    export_robot_controller_program,
)
from industrial_twin.server import TwinHTTPServer
from industrial_twin.unified_station_v044 import default_station


def _unlocked_cam_flags() -> dict:
    return {
        "post_processor_locked": False,
        "collision_checked": True,
        "feed_speed_checked": True,
    }


def _unlocked_robot_flags() -> dict:
    return {
        "post_processor_locked": False,
        "collision_checked": True,
        "joint_limits_checked": True,
        "feed_speed_checked": True,
    }


class SafetyInterlockUnitTests(unittest.TestCase):
    def test_cam_export_fails_closed_when_locked(self):
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_gated_gcode(copy.deepcopy(SAMPLE_CAM))
        self.assertEqual(ctx.exception.code, "POST_PROCESSOR_LOCKED")
        self.assertTrue(ctx.exception.to_dict()["export_blocked"])

    def test_cam_export_blocks_keepout_collision_even_with_flags_true(self):
        job = copy.deepcopy(SAMPLE_CAM)
        # Keepout directly covers drill point [25, 22] at Z=0..15mm
        job["fixture_keepouts"] = [{"rect_mm": [20, 18, 12, 12], "top_z_mm": 15.0}]
        job["safety_interlock"] = _unlocked_cam_flags()
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_gated_gcode(job)
        self.assertEqual(ctx.exception.code, "FIXTURE_COLLISION")

    def test_cam_export_blocks_excessive_drill_feed(self):
        job = copy.deepcopy(SAMPLE_CAM)
        job["operations"][0]["feed_mm_min"] = 750.0  # T4 ceiling is 420 mm/min
        job["safety_interlock"] = _unlocked_cam_flags()
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_gated_gcode(job)
        self.assertIn(ctx.exception.code, ("FEED_RATE_OUT_OF_ENVELOPE", "OPERATION_FEED_OUT_OF_ENVELOPE"))

    def test_cam_export_blocks_unsafe_rapid_z(self):
        job = copy.deepcopy(SAMPLE_CAM)
        job["gcode_override"] = "G21 G90 G17\nG0 Z2\nG0 X50 Y50\nM30\n"
        job["safety_interlock"] = _unlocked_cam_flags()
        with self.assertRaises(SafetyInterlockError):
            export_gated_gcode(job)

    def test_cam_export_succeeds_when_all_gates_pass(self):
        job = copy.deepcopy(SAMPLE_CAM)
        job["safety_interlock"] = _unlocked_cam_flags()
        res = export_gated_gcode(job)
        self.assertTrue(res["exported"])
        self.assertEqual(res["format"], "RS274_NGC_INTERLOCK_VERIFIED")
        self.assertEqual(len(res["interlock"]["gate_digest"]), 64)
        self.assertIn("M30", res["gcode"])

    def test_robot_export_blocks_unclamped_excessive_speed(self):
        st = default_station()
        st["programs"][0]["steps"].insert(0, {"type": "SetSpeed", "name": "Unsafe 190%", "percent": 190})
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_robot_controller_program({"station": st, "safety_interlock": _unlocked_robot_flags()})
        self.assertIn(ctx.exception.code, ("SPEED_OVERRIDE_OUT_OF_RANGE", "JOINT_SPEED_EXCEEDED"))

    def test_robot_export_blocks_joint_limit_violation(self):
        st = default_station()
        st["programs"][0]["steps"].append({
            "type": "MoveJ",
            "name": "Over-limit J1",
            "target_joints_rad": [6.5, -1.3, 1.4, -0.4, 1.4, 0.2],
            "speed_rad_s": 0.6,
        })
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_robot_controller_program({"station": st, "safety_interlock": _unlocked_robot_flags()})
        self.assertEqual(ctx.exception.code, "JOINT_LIMIT_EXCEEDED")

    def test_robot_export_blocks_fixture_collision(self):
        st = default_station()
        # Enlarge fixture so robot links/TCP intersect it
        st["nodes"][2]["pose"]["translation_m"] = [0.0, 0.0, 0.35]
        st["nodes"][2]["size_m"] = [1.4, 1.4, 1.2]
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_robot_controller_program({"station": st, "safety_interlock": _unlocked_robot_flags()})
        self.assertEqual(ctx.exception.code, "ROBOT_COLLISION_DETECTED")

    def test_robot_export_blocks_unsupported_movec(self):
        st = default_station()
        st["programs"][0]["steps"].append({
            "type": "MoveC",
            "name": "Arc",
            "target_pose": {"translation_m": [-0.4, -0.5, 0.5], "rpy_deg": [180, 0, 0]},
        })
        with self.assertRaises(SafetyInterlockError) as ctx:
            export_robot_controller_program({"station": st, "safety_interlock": _unlocked_robot_flags()})
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_INSTRUCTIONS")

    def test_robot_export_unlocks_when_all_checks_pass(self):
        res = export_robot_controller_program({
            "station": default_station(),
            "controller_dialect": "UR_SCRIPT_STUDY",
            "safety_interlock": _unlocked_robot_flags(),
        })
        self.assertTrue(res["exported"])
        self.assertTrue(res["machine_executable"])
        self.assertEqual(res["format"], "UR_SCRIPT_STUDY")
        self.assertEqual(len(res["interlock"]["gate_digest"]), 64)


class SafetyInterlockHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.rt = Runtime(str(Path(cls.tmp.name) / "interlock.sqlite3"), auto_start=False)
        cls.server = TwinHTTPServer(("127.0.0.1", 0), cls.rt, None)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=4)
        cls.rt.close()
        cls.tmp.cleanup()

    def _post(self, path: str, body: dict):
        req = Request(
            self.base + path,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_http_422_on_locked_cam_export_then_200_unlocked(self):
        with self.assertRaises(HTTPError) as exc:
            self._post("/api/v1/cam/export-gcode", copy.deepcopy(SAMPLE_CAM))
        self.assertEqual(exc.exception.code, 422)
        payload = json.loads(exc.exception.read().decode("utf-8"))
        self.assertTrue(payload["export_blocked"])

        job = copy.deepcopy(SAMPLE_CAM)
        job["safety_interlock"] = _unlocked_cam_flags()
        status, res = self._post("/api/v1/cam/export-gcode", job)
        self.assertEqual(status, 200)
        self.assertTrue(res["exported"])

    def test_http_422_on_locked_robot_export_and_gated_draft(self):
        with self.assertRaises(HTTPError) as exc:
            self._post("/api/v1/unified-station/export-controller", {"station": default_station()})
        self.assertEqual(exc.exception.code, 422)

        with self.assertRaises(HTTPError) as exc2:
            self._post("/api/v1/unified-station/draft", {"station": default_station(), "machine_executable": True})
        self.assertEqual(exc2.exception.code, 422)

        status, res = self._post("/api/v1/unified-station/export-controller", {
            "station": default_station(),
            "safety_interlock": _unlocked_robot_flags(),
        })
        self.assertEqual(status, 200)
        self.assertTrue(res["exported"])
        self.assertTrue(res["machine_executable"])


if __name__ == "__main__":
    unittest.main()
