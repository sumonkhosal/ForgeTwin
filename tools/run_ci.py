"""Unified CI verification runner for ForgeTwin 3.0.0."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run_step(label: str, cmd: list[str], *, env: dict[str, str] | None = None) -> None:
    print(f"\n=== [{label}] {' '.join(cmd)} ===", flush=True)
    res = subprocess.run(
        cmd,
        cwd=ROOT,
        env=env or os.environ.copy(),
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise SystemExit(f"CI step failed ({res.returncode}): {label}")


def _build_env() -> dict[str, str]:
    py_paths = [str(ROOT / "src"), str(ROOT)]
    existing_pp = os.environ.get("PYTHONPATH")
    if existing_pp:
        py_paths.append(existing_pp)
    no_proxy_entries = [x for x in os.environ.get("NO_PROXY", "").split(",") if x]
    for host in ("127.0.0.1", "localhost"):
        if host not in no_proxy_entries:
            no_proxy_entries.append(host)
    no_proxy = ",".join(no_proxy_entries)
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(py_paths),
        "PYTHONUTF8": "1",
        "NO_PROXY": no_proxy,
        "no_proxy": no_proxy,
    }


def main() -> int:
    env = _build_env()
    if shutil.which("node"):
        js_files = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "src" / "industrial_twin" / "static").glob("*.js"))
        for js in js_files:
            run_step(f"JS syntax {js}", ["node", "--check", js], env=env)
        for cjs in (
            "tools/test_workcell_motion_v213.cjs",
            "tools/test_handoffs_v214.cjs",
            "tools/test_spatial_v215.cjs",
            "tools/test_coordination_v216.cjs",
            "tools/test_sequence_v217.cjs",
        ):
            if (ROOT / cjs).exists():
                run_step(f"CJS check {cjs}", ["node", cjs], env=env)

    run_step("Bootstrap check", [sys.executable, "CHECK_FACTORY_BOOTSTRAP.py"], env=env)
    run_step("Showcase self-check", [sys.executable, "tools/self_check_v300.py"], env=env)
    run_step(
        "CAD-to-Godot pipeline collision & manifest audit",
        [sys.executable, "tools/cad_godot_pipeline.py", "--targets", "manifests", "--max-faces", "25000", "--validate-collisions"],
        env=env,
    )
    if importlib.util.find_spec("pytest") is not None:
        test_cmd = [sys.executable, "-m", "pytest", "-q", "tests"]
    else:
        test_cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
    run_step("Full test suite", test_cmd, env=env)
    print("\nALL CI CHECKS PASSED.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
