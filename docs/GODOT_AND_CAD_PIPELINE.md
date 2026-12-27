# Godot 4 & Unified CAD Asset Pipeline

## Heavy Asset Separation & Git LFS

Raw CAD source models (`assets/cad/step/*.step`), high-density `.obj` scans (`assets/cad/obj/fries_factory.obj`), generated `.glb` binaries (`assets/cad/glb/`), and media renders (`assets/media/`) are separated from Python source under `assets/` and configured via `.gitattributes` for Git LFS tracking.

Runtime resolution uses `src/industrial_twin/core/asset_paths.py` (also aliased at `industrial_twin.asset_paths`) rather than embedding binary copies across `src/`, `examples_v*`, and versioned asset directories.

## Unified Pipeline CLI (`tools/cad_godot_pipeline.py`)

Replaces legacy standalone scripts (`build_heavy_robot_v015.py`, `build_heavy_robots_v017.py`, `gantry_cad/build_gantry.py`, and manual export wrappers):

```bash
PYTHONPATH=src python tools/cad_godot_pipeline.py --targets all --max-faces 25000 --validate-collisions
```

### Pipeline Stages

1. **Procedural & CAD Build**: Synthesizes heavy 6-axis industrial arms (`heavy-robots`), overhead 3-axis XYZ gantry (`gantry`), fenced cell (`fenced-robot`), and Foodworks equipment (`godot-sync`).
2. **Automated Mesh Decimation**: Inspects triangle counts per `.glb` using `trimesh`; simplifies meshes exceeding `--max-faces` cleanly before publishing.
3. **AABB & Collision Screening**: Computes Y-up bounding boxes (`bounds_min_m`, `bounds_max_m`, `extents_m`), enforces floor contact (`bounds_min_m[1] >= -0.25 m` for floor equipment; `>= -1.5 m` for overhead `cnc_head_*` attachments), and checks inter-station footprint overlaps on `godot_factory/data/factory_profile.json`.
4. **Manifest Emission**: Writes deterministic SHA-256 checksums, bounds, and triangle counts to both `assets/asset_manifest.json` and `godot_factory/assets/asset_manifest.json`.
