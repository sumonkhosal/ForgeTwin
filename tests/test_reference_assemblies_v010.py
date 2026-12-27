"""Reference assemblies quality gates (canonical assets/ layout)."""
from pathlib import Path
import json
import numpy as np
import pytest
import trimesh
from cadquery import importers

ROOT = Path(__file__).resolve().parents[1]
SLUGS = ["cnc_vertical_reference", "cobot_ur10e_reference", "conveyor_pallet_reference"]
COUNTS = {"cnc_vertical_reference": 160, "cobot_ur10e_reference": 115, "conveyor_pallet_reference": 130}


@pytest.mark.parametrize("slug", SLUGS)
def test_metadata_has_documentation_and_parts(slug):
    meta = json.loads((ROOT / "assets" / "meta" / f"{slug}.json").read_text(encoding="utf-8"))
    assert meta["parts"] >= COUNTS[slug]
    assert len(meta["components"]) == meta["parts"]
    assert meta["reference"]
    assert any(k in str(meta["accuracy"]) for k in ("approximation", "approximate", "illustrative"))
    assert len(set(p["name"] for p in meta["components"])) == len(meta["components"])


@pytest.mark.parametrize("slug", SLUGS)
def test_step_is_importable_multisolid(slug):
    shape = importers.importStep(str(ROOT / "assets" / "cad" / "step" / f"{slug}.step"))
    assert shape.solids().size() >= COUNTS[slug] - 4
    assert shape.faces().size() > 250
    assert shape.val().BoundingBox().zmax > 1000


@pytest.mark.parametrize("slug", SLUGS)
def test_glb_scene_is_rich_and_in_metres(slug):
    s = trimesh.load(ROOT / "assets" / "cad" / "glb" / f"{slug}.glb", force="scene")
    assert len(s.geometry) >= COUNTS[slug] - 2
    assert np.isfinite(s.bounds).all()
    assert 1 < s.bounds[1, 1] < 5
    assert s.is_empty is False


@pytest.mark.parametrize("slug", SLUGS)
def test_godot_glb_is_y_up_with_matching_canonical_asset(slug):
    s = trimesh.load(ROOT / "godot_factory" / "assets" / "models" / f"{slug}.glb", force="scene")
    t = trimesh.load(ROOT / "assets" / "cad" / "glb" / f"{slug}.glb", force="scene")
    assert len(s.geometry) == len(t.geometry)
    assert s.bounds[0][1] >= -0.01 and s.bounds[1][1] > 1
    assert np.allclose(s.extents, t.extents, atol=1e-5)


def test_robot_reference_dh_and_poses():
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "assembly_generator", ROOT / "tools" / "build_reference_assemblies.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    assert abs(mod.DH[1][0] + 612.7) < 1e-8
    assert abs(mod.DH[2][0] + 571.55) < 1e-8
    T = mod.fk([0] * 6)
    assert len(T) == 7
    assert np.linalg.det(T[-1][:3, :3]) == pytest.approx(1.0, abs=1e-8)
    assert np.isfinite(T[-1]).all()
    for pose in ("reaching", "folded"):
        assert (ROOT / "assets" / "cad" / "glb" / f"cobot_ur10e_pose_{pose}.glb").exists()


def test_cnc_documented_axes_not_mistaken_for_envelope():
    meta = json.loads((ROOT / "assets" / "meta" / "cnc_vertical_reference.json").read_text(encoding="utf-8"))
    assert meta["documented_parameters"] == {"x_travel_mm": 762, "y_travel_mm": 406, "z_travel_mm": 508}
    assert meta["accuracy"]["enclosure"] == "independent design approximation"


def test_conveyor_reference_nominal_limits():
    meta = json.loads((ROOT / "assets" / "meta" / "conveyor_pallet_reference.json").read_text(encoding="utf-8"))
    assert meta["documented_parameters"]["max_pallet_mass_kg"] == 240
    assert meta["modeled_parameters"]["selected_speed_m_min"] in meta["documented_parameters"]["nominal_speed_m_min"]


def test_scene_and_code_reference_new_viewer():
    gp = ROOT / "godot_factory"
    assert (gp / "scenes" / "ReferenceCell.tscn").exists()
    s = (gp / "scripts" / "ReferenceCell.gd").read_text(encoding="utf-8")
    assert "res://assets/models/" in s
    for slug in SLUGS:
        assert slug in s
    assert "KEY_F7" in (gp / "scripts" / "Main.gd").read_text(encoding="utf-8")


def test_no_unvalidated_oem_replicas_claimed():
    meta = (ROOT / "assets" / "meta" / "CATALOG.json").read_text(encoding="utf-8").lower()
    assert "not oem cad" in meta
    assert "not a validated collision" in meta


def test_preview_renders_are_nonblank():
    from PIL import Image

    showcase = sorted((ROOT / "assets" / "media" / "showcase").glob("*.png"))
    assert len(showcase) >= 4
    for img_path in showcase:
        im = Image.open(img_path).convert("RGB")
        assert im.size[0] >= 1200
        assert np.std(np.array(im)[::25, ::25]) > 12
