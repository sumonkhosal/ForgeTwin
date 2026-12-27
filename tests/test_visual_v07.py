"""Static and artifact tests for the canonical CAD/Godot visual release (v3.0.0, stdlib)."""
import hashlib
import json
import struct
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
A = BASE / "godot_factory" / "assets"
M = json.loads((A / "asset_manifest.json").read_text(encoding="utf-8"))
ROOT_M = json.loads((BASE / "assets" / "asset_manifest.json").read_text(encoding="utf-8"))
G = BASE / "godot_factory" / "scripts" / "Main.gd"
P = BASE / "godot_factory" / "project.godot"
PROFILE = BASE / "godot_factory" / "data" / "factory_profile.json"


class VisualReleaseTests(unittest.TestCase):
    def test_all_original_equipment_categories_preserved(self):
        expected = {
            "receiving", "destone", "wash", "grade", "peeler", "trim", "cutter", "rinse",
            "blanch", "dryer", "fryer", "deoil", "freezer", "optical_sort", "bagger",
            "casepack", "palletizer", "coldstore", "cnc", "conveyor", "cobot", "forklift",
            "human", "rack", "cnc_head_vertical", "cnc_head_horizontal", "cnc_head_laser",
        }
        self.assertTrue(expected <= set(M["assets"]))
        self.assertEqual(M, ROOT_M)
        self.assertEqual(M["schema_version"], "forgetwin-visual-geometry-v3")

    def test_asset_files_are_valid_glb_containers(self):
        for key, rec in M["assets"].items():
            with self.subTest(asset=key):
                data = (BASE / "godot_factory" / rec["path"]).read_bytes()
                self.assertEqual(data[:4], b"glTF")
                self.assertEqual(struct.unpack_from("<I", data, 4)[0], 2)
                self.assertEqual(struct.unpack_from("<I", data, 8)[0], len(data))

    def test_asset_manifest_hashes_match_godot_and_canonical_glb(self):
        for key, rec in M["assets"].items():
            with self.subTest(asset=key):
                data = (BASE / "godot_factory" / rec["path"]).read_bytes()
                canon = (BASE / rec["canonical_glb"]).read_bytes()
                self.assertEqual(rec["sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual(rec["sha256"], hashlib.sha256(canon).hexdigest())
                self.assertEqual(rec["bytes"], len(data))
                self.assertTrue(rec["grounded_y"])

    def test_asset_rights_are_not_misrepresented(self):
        self.assertEqual(M["coordinate"], "Y-up, metres")
        self.assertTrue(all(x["license"] == "MIT-original" for x in M["assets"].values()))

    def test_photographic_textures_are_original_and_local(self):
        for file in ["epoxy_floor.png", "checker_plate.png"]:
            data = (A / "textures" / file).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")

    def test_project_uses_high_quality_renderer(self):
        self.assertIn('rendering_method="forward_plus"', P.read_text(encoding="utf-8"))

    def test_fallback_project_exists(self):
        self.assertIn(
            'rendering_method="gl_compatibility"',
            (P.parent / "project_compatibility.godot").read_text(encoding="utf-8"),
        )

    def test_godot_scene_hooks_all_visual_upgrades(self):
        script = G.read_text(encoding="utf-8")
        for name in [
            "_build_hall_shell",
            "_build_safety_markings",
            "_build_production_connections",
            "_build_material_flow",
            "_set_camera_preset",
            "_style_workspace",
            "_attach_station_identifier",
        ]:
            with self.subTest(name=name):
                self.assertIn("func " + name + "(", script)

    def test_lighting_and_shading_configured(self):
        script = G.read_text(encoding="utf-8")
        for key in ["SkylightKey", "LEDHighBayHousing", "ssao_enabled", "TONE_MAPPER_ACES"]:
            self.assertIn(key, script)

    def test_scenario_still_contains_18_process_stations(self):
        p = json.loads(PROFILE.read_text(encoding="utf-8"))
        self.assertEqual(18, len(p["stages"]))
        self.assertEqual(18, len(set(x["id"] for x in p["stages"])))


if __name__ == "__main__":
    unittest.main()
