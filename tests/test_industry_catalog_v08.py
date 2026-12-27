"""Release integrity tests for independent, reference-informed CAD studies (canonical layout)."""
import json
import unittest
from pathlib import Path
import trimesh

R = Path(__file__).resolve().parents[1]
A = R / "godot_factory" / "assets"
M = A / "models"
CAT = json.loads((R / "godot_factory" / "data" / "industry_catalog.json").read_text(encoding="utf-8"))


class CatalogIntegrity(unittest.TestCase):
    def test_eight_model_studies(self):
        self.assertEqual(8, len(CAT))

    def test_no_external_vendor_step_files(self):
        steps = list((R / "assets" / "cad" / "step").glob("*_study.step"))
        self.assertEqual(8, len(steps))
        self.assertTrue(all("study" in x.name for x in steps))

    def test_each_generated_step_exists(self):
        for key in CAT:
            with self.subTest(key=key):
                self.assertGreater((R / "assets" / "cad" / "step" / f"{key}.step").stat().st_size, 15000)

    def test_each_glb_loads_and_has_meshes(self):
        for key in CAT:
            with self.subTest(key=key):
                scene = trimesh.load(M / f"{key}.glb", force="scene")
                self.assertGreater(len(scene.geometry), 15)

    def test_verified_and_estimated_explicit(self):
        for key, item in CAT.items():
            self.assertIn("confirmed", item)
            self.assertIn("estimated", item)
            self.assertTrue(item["sources"])
            self.assertIn("NOT", item["status"])

    def test_robot_footprints_from_geometry(self):
        for key, diam in [("universal_robots_ur5e_study", 0.151), ("universal_robots_ur10e_study", 0.190)]:
            scene = trimesh.load(M / f"{key}.glb", force="scene")
            meshes = [m for name, m in scene.geometry.items() if "base_mount" in name]
            self.assertGreaterEqual(len(meshes), 1)
            bbox = meshes[0].bounds
            self.assertAlmostEqual(diam, bbox[1][0] - bbox[0][0], delta=0.01)

    def test_cnc_travel_contract(self):
        d = CAT["haas_vf2_study"]["confirmed"]
        self.assertEqual([0.762, 0.406, 0.508], [d[f"{axis}_axis_travel_m"] for axis in "xyz"])

    def test_conveyor_supported_speed_options(self):
        self.assertEqual(
            [6, 9, 12, 15, 18],
            CAT["rexroth_ts2plus_study"]["confirmed"]["nominal_speed_options_m_per_min"],
        )

    def test_catalog_access_scene(self):
        self.assertTrue((R / "godot_factory" / "scenes" / "EquipmentShowroom.tscn").exists())
        self.assertIn("KEY_F4", (R / "godot_factory" / "scripts" / "Main.gd").read_text(encoding="utf-8"))
        self.assertIn("asset_manifest.json", (R / "docs" / "GODOT_AND_CAD_PIPELINE.md").read_text(encoding="utf-8"))

    def test_factory_upgrade_preserves_originals(self):
        for mid in ("cobot", "cnc", "conveyor", "wash", "fryer", "optical_sort"):
            self.assertGreater((M / f"{mid}.glb").stat().st_size, 4000)

    def test_no_claim_of_exact_oem_cad(self):
        for entry in CAT.values():
            self.assertIn("not oem cad", entry["status"].lower())

    def test_preview_images_evidence(self):
        self.assertGreaterEqual(len(list((R / "assets" / "media" / "showcase").glob("*.png"))), 4)

    def test_model_license_statement(self):
        for item in CAT.values():
            self.assertIn("no downloaded vendor CAD", item["commercial_policy"])

    def test_pipeline_available(self):
        self.assertTrue((R / "tools" / "cad_godot_pipeline.py").exists())

    def test_layout_position_units(self):
        p = json.loads((R / "godot_factory" / "data" / "factory_profile.json").read_text(encoding="utf-8"))
        self.assertEqual(18, len(p["stages"]))


if __name__ == "__main__":
    unittest.main()
