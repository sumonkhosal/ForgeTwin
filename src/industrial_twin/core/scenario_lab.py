"""Versioned synthetic scenario presets and deterministic what-if studies.

No physical data, controls, or claims of calibrated engineering prediction.
"""
from __future__ import annotations
from dataclasses import asdict
from .simulation import Plant, Scenario

PRESETS = {
    "balanced": {"name": "Balanced baseline", "description": "Reference one-part assembly cell", "overrides": {}},
    "high_demand": {"name": "High demand", "description": "Faster infeed saturates processing and buffers", "overrides": {"arrival_every_s": 5}},
    "slow_cnc": {"name": "Processing bottleneck", "description": "Longer CNC cycle creates a sustained queue", "overrides": {"cnc_process_s": 15}},
    "fast_cell": {"name": "Capacity expansion", "description": "Shorter machine cycle and faster transport", "overrides": {"cnc_process_s": 4, "agv_trip_s": 4, "arrival_every_s": 7}},
    "limited_buffers": {"name": "Constrained buffers", "description": "Both buffers have capacity one", "overrides": {"input_capacity": 1, "output_capacity": 1}},
}
FIELD_SPECS = {
    "arrival_every_s": (1, 120),
    "infeed_travel_s": (1, 120),
    "load_s": (1, 120),
    "cnc_process_s": (1, 120),
    "unload_s": (1, 120),
    "outfeed_travel_s": (1, 120),
    "agv_trip_s": (1, 120),
    "input_capacity": (1, 20),
    "output_capacity": (1, 20),
}

def make_scenario(preset="balanced", overrides=None) -> Scenario:
    if preset not in PRESETS:
        raise ValueError("Unknown scenario preset")
    values = {**asdict(Scenario()), **PRESETS[preset]["overrides"]}
    if overrides is not None:
        if not isinstance(overrides, dict) or set(overrides) - set(FIELD_SPECS):
            raise ValueError("Unknown scenario parameter")
        values.update(overrides)
    for key, value in values.items():
        lo, hi = FIELD_SPECS[key]
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"{key} must be an integer in {lo}..{hi}")
    return Scenario(**values)


def catalog():
    return {"presets": [{"id": key, **value, "configuration": asdict(make_scenario(key))}
                        for key, value in PRESETS.items()], "parameters":
            {key: {"min": lo, "max": hi, "unit": "virtual seconds" if key.endswith("_s") else "parts"}
             for key, (lo, hi) in FIELD_SPECS.items()}}


def run_study(horizon_s: int = 360, scenario_overrides=None, *, presets=None):
    if type(horizon_s) is not int or not 30 <= horizon_s <= 3600:
        raise ValueError("Study horizon must be an integer in 30..3600")
    names = list(PRESETS) if presets is None else presets
    if not isinstance(names, list) or not 1 <= len(names) <= 5 or any(n not in PRESETS for n in names):
        raise ValueError("Study needs 1..5 known presets")
    results = []
    for name in names:
        config = make_scenario(name, scenario_overrides if name == "balanced" else None)
        plant = Plant("study-" + name, config)
        plant.take_events()
        plant.step(horizon_s)
        snap = plant.snapshot()
        m = snap["metrics"]
        results.append({"id": "current_config" if name == "balanced" and scenario_overrides is not None else name,
                        "name": "Current configuration" if name == "balanced" and scenario_overrides is not None else PRESETS[name]["name"],
                        "configuration": asdict(config),
                        "delivered": m["delivered"], "created": m["created"],
                        "wip": m["work_in_progress"], "throughput_per_hour": m["throughput_per_hour"],
                        "mean_cycle_time_s": m["mean_cycle_time_s"],
                        "cnc_utilization_pct": round(m["cnc_busy_s"] / horizon_s * 100, 1),
                        "inventory_conserved": plant.check_inventory_invariant()})
    baseline = results[0]
    for row in results:
        row["delta_delivered_vs_first"] = row["delivered"] - baseline["delivered"]
    return {"horizon_s": horizon_s, "origin": "SIMULATED", "calibrated": False,
            "description": "Deterministic, uncalibrated parameter sweep. Not real-factory performance.",
            "results": results}
