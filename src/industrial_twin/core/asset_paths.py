"""Canonical asset, CAD, media, and example path resolver for ForgeTwin 3.0.0.

Separates heavy CAD/media binary files from Python package source while keeping
lookup uniform across tests, local development, and installed wheel distributions.
"""
from __future__ import annotations

from importlib import resources
from pathlib import Path


def repo_root() -> Path:
    """Return repository root if present alongside src/, otherwise package parent."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists() or (
            (parent / "examples").exists() and (parent / "assets").exists()
        ):
            return parent
    return here.parents[3] if len(here.parents) > 3 else here.parent


def assets_dir() -> Path:
    return repo_root() / "assets"


def examples_dir() -> Path:
    return repo_root() / "examples"


def godot_assets_dir() -> Path:
    return repo_root() / "godot_factory" / "assets"


def resolve_step(filename: str) -> Path:
    """Locate a STEP file inside canonical assets/cad/step/ or static fallback."""
    root = repo_root()
    candidates = [
        root / "assets" / "cad" / "step" / filename,
        root / "assets" / "cad" / "step" / Path(filename).name,
        root / "src" / "industrial_twin" / "static" / Path(filename).name,
    ]
    for p in candidates:
        if p.exists():
            return p
    pkg_static = resources.files("industrial_twin").joinpath("static", Path(filename).name)
    if pkg_static.is_file():
        return Path(str(pkg_static))
    raise FileNotFoundError(f"STEP asset not found: {filename}")


def resolve_glb(filename: str) -> Path:
    """Locate a built GLB model inside canonical assets/cad/glb/ or Godot assets."""
    name = Path(filename).name
    root = repo_root()
    candidates = [
        root / "assets" / "cad" / "glb" / name,
        root / "assets" / "cad" / "glb" / "reference" / name,
        root / "assets" / "cad" / "glb" / "heavy_robots" / name,
        root / "assets" / "cad" / "glb" / "industry_catalog" / name,
        root / "assets" / "cad" / "glb" / "modules" / name,
        root / "godot_factory" / "assets" / "models" / name,
        root / "src" / "industrial_twin" / "static" / "cad_models" / name,
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(f"GLB asset not found: {filename}")


def read_step_bytes(filename: str) -> bytes:
    return resolve_step(filename).read_bytes()


def read_glb_bytes(filename: str) -> bytes:
    return resolve_glb(filename).read_bytes()
