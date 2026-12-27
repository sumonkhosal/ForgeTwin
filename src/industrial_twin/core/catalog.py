"""Generic, author-created demo asset library. Units: meters, radians, Z-up."""
from __future__ import annotations

SCHEMA_VERSION = "idt.v1"

ASSETS = [
    {"asset_id": "hall1/conveyor/infeed", "type": "CONVEYOR", "name": "Infeed Conveyor", "vendor": "GENERIC", "position": [2.3, 3.0, 0], "size": [3.1, 1.1, 0.7], "capabilities": ["start", "stop", "transport"], "color": "#4289d7"},
    {"asset_id": "hall1/buffer/input", "type": "BUFFER", "name": "Input Buffer", "vendor": "GENERIC", "position": [5.0, 3.0, 0], "size": [1.4, 1.4, 0.75], "capabilities": ["hold_parts"], "color": "#d6a34f"},
    {"asset_id": "hall1/robot/arm01", "type": "ROBOT", "name": "Robot Arm", "vendor": "GENERIC", "position": [7.25, 3.4, 0], "size": [1.1, 1.1, 2.1], "capabilities": ["pick", "place"], "color": "#00ae9c"},
    {"asset_id": "hall1/cnc/cnc01", "type": "CNC", "name": "CNC Cell", "vendor": "GENERIC", "position": [9.9, 3.4, 0], "size": [2.3, 2.1, 2.2], "capabilities": ["process"], "color": "#9370db"},
    {"asset_id": "hall1/conveyor/outfeed", "type": "CONVEYOR", "name": "Outfeed Conveyor", "vendor": "GENERIC", "position": [9.5, 7.3, 0], "size": [3.1, 1.1, 0.7], "capabilities": ["start", "stop", "transport"], "color": "#4289d7"},
    {"asset_id": "hall1/buffer/output", "type": "BUFFER", "name": "Output Buffer", "vendor": "GENERIC", "position": [6.5, 7.3, 0], "size": [1.4, 1.4, 0.75], "capabilities": ["hold_parts"], "color": "#d6a34f"},
    {"asset_id": "hall1/agv/agv01", "type": "AGV", "name": "Transport AGV", "vendor": "GENERIC", "position": [3.2, 7.3, 0], "size": [1.4, 0.95, 0.85], "capabilities": ["transport", "dispatch"], "color": "#e38c51"},
]
SENSORS = [
    {"asset_id": "hall1/sensor/pe01", "name": "Infeed Photocell", "parent": "hall1/conveyor/infeed", "type": "PHOTOELECTRIC"},
    {"asset_id": "hall1/sensor/pe02", "name": "Buffer Photocell", "parent": "hall1/buffer/input", "type": "PHOTOELECTRIC"},
    {"asset_id": "hall1/sensor/pe03", "name": "CNC Presence Sensor", "parent": "hall1/cnc/cnc01", "type": "PHOTOELECTRIC"},
    {"asset_id": "hall1/sensor/pe04", "name": "Outfeed Photocell", "parent": "hall1/conveyor/outfeed", "type": "PHOTOELECTRIC"},
]

KNOWN_FAULTS = {
    "outfeed_jam": "Outfeed conveyor is mechanically blocked",
    "cnc_failure": "CNC cannot process parts",
    "robot_failure": "Robot cannot transfer parts",
    "agv_failure": "AGV cannot collect output",
    "sensor_stuck_on": "Input buffer sensor remains ON",
    "telemetry_disconnect": "Infeed observations are stale/disconnected",
}

# Waypoint route graph for a small, deterministic transport-planning demonstrator.
ROUTE_GRAPH = {
    "dock": {"agv_station": 2.0, "aisle_a": 3.0},
    "agv_station": {"dock": 2.0, "output_buffer": 3.0},
    "output_buffer": {"agv_station": 3.0, "aisle_b": 2.0},
    "aisle_a": {"dock": 3.0, "aisle_b": 4.0},
    "aisle_b": {"aisle_a": 4.0, "output_buffer": 2.0},
}


def assets_payload() -> dict:
    return {"schema_version": SCHEMA_VERSION, "units": {"length": "m", "time": "s", "angles": "rad"},
            "coordinate_frame": "right_handed_z_up", "hall": {"width": 14, "depth": 11},
            "assets": ASSETS, "sensors": SENSORS}
