"""Deterministic discrete-time factory reference simulator (not safety-rated)."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from typing import Any
import copy
from .catalog import KNOWN_FAULTS, SCHEMA_VERSION

VIRTUAL_EPOCH = datetime(2026, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Scenario:
    arrival_every_s: int = 10
    infeed_travel_s: int = 3
    load_s: int = 2
    cnc_process_s: int = 7
    unload_s: int = 2
    outfeed_travel_s: int = 3
    agv_trip_s: int = 6
    input_capacity: int = 3
    output_capacity: int = 3

    def __post_init__(self):
        if min(asdict(self).values()) < 1:
            raise ValueError("Scenario values must be positive")


class Plant:
    def __init__(self, run_id: str = "pilot", scenario: Scenario | None = None):
        self.run_id = run_id
        self.config = scenario or Scenario()
        self.tick = 0
        self.seq = 0
        self.pending: list[dict[str, Any]] = []
        self.faults = {key: False for key in KNOWN_FAULTS}
        self.infeed: dict | None = None
        self.input_buffer: list[dict] = []
        self.robot_stage = "idle"
        self.robot_remaining = 0
        self.robot_part: dict | None = None
        self.cnc_stage = "idle"
        self.cnc_remaining = 0
        self.cnc_part: dict | None = None
        self.outfeed: dict | None = None
        self.output_buffer: list[dict] = []
        self.agv_part: dict | None = None
        self.agv_remaining = 0
        self.created = 0
        self.completed = 0
        self.completed_cycles: list[int] = []
        self.cnc_busy_s = 0
        self.cnc_fault_s = 0
        self._emit("RUN_STARTED", "hall1", {"configuration": asdict(self.config)})
        self._snapshot_event()

    def _emit(self, event_type: str, asset_id: str, payload: dict):
        self.seq += 1
        self.pending.append({
            "schema_version": SCHEMA_VERSION, "event_id": f"{self.run_id}:{self.seq:08d}",
            "run_id": self.run_id, "sequence_number": self.seq,
            "origin": "SIMULATED", "asset_id": asset_id, "event_type": event_type,
            "virtual_time_s": self.tick,
            "observed_at": (VIRTUAL_EPOCH + timedelta(seconds=self.tick)).isoformat(),
            "quality": "GOOD", "payload": copy.deepcopy(payload),
        })

    def take_events(self) -> list[dict]:
        events = self.pending
        self.pending = []
        return events

    def set_fault(self, fault: str, enabled: bool):
        if fault not in KNOWN_FAULTS or not isinstance(enabled, bool):
            raise ValueError("Unknown fault or invalid enabled value")
        if self.faults[fault] == enabled:
            return
        self.faults[fault] = enabled
        self._emit("FAULT_CHANGED", "hall1", {"fault": fault, "enabled": enabled})
        self._snapshot_event()

    def _new_part(self) -> dict:
        self.created += 1
        part = {"id": f"W{self.created:05d}", "created_s": self.tick, "remaining": self.config.infeed_travel_s}
        self._emit("PART_CREATED", "hall1/conveyor/infeed", {"part_id": part["id"]})
        return part

    def step(self, steps: int = 1):
        if type(steps) is not int or not 1 <= steps <= 10000:
            raise ValueError("steps must be an integer between 1 and 10000")
        for _ in range(steps):
            self._tick_once()
        return self.snapshot()

    def _tick_once(self):
        self.tick += 1
        c = self.config
        if self.tick % c.arrival_every_s == 1 and self.infeed is None:
            self.infeed = self._new_part()

        if self.infeed is not None:
            if self.infeed["remaining"] > 0:
                self.infeed["remaining"] -= 1
            if self.infeed["remaining"] == 0 and len(self.input_buffer) < c.input_capacity:
                part = self.infeed
                self.infeed = None
                self.input_buffer.append(part)
                self._emit("PART_BUFFERED", "hall1/buffer/input", {"part_id": part["id"], "occupancy": len(self.input_buffer)})

        if self.robot_stage != "idle" and not self.faults["robot_failure"]:
            self.robot_remaining -= 1
            if self.robot_remaining <= 0:
                if self.robot_stage == "loading":
                    self.cnc_part = self.robot_part
                    self.robot_part = None
                    self.cnc_stage = "working"
                    self.cnc_remaining = c.cnc_process_s
                    self._emit("CNC_STARTED", "hall1/cnc/cnc01", {"part_id": self.cnc_part["id"]})
                elif self.robot_stage == "unloading":
                    self.outfeed = {**self.robot_part, "remaining": c.outfeed_travel_s}
                    self._emit("PART_OUTFEED", "hall1/conveyor/outfeed", {"part_id": self.robot_part["id"]})
                    self.robot_part = None
                self.robot_stage = "idle"
                self._emit("ROBOT_IDLE", "hall1/robot/arm01", {})

        if self.cnc_stage == "working":
            if self.faults["cnc_failure"]:
                self.cnc_fault_s += 1
            else:
                self.cnc_busy_s += 1
                self.cnc_remaining -= 1
                if self.cnc_remaining <= 0:
                    self.cnc_stage = "complete"
                    self._emit("CNC_COMPLETED", "hall1/cnc/cnc01", {"part_id": self.cnc_part["id"]})
        elif self.faults["cnc_failure"]:
            self.cnc_fault_s += 1

        if self.robot_stage == "idle" and not self.faults["robot_failure"]:
            if self.cnc_stage == "complete" and self.outfeed is None:
                self.robot_part = self.cnc_part
                self.cnc_part = None
                self.cnc_stage = "idle"
                self.robot_stage = "unloading"
                self.robot_remaining = c.unload_s
                self._emit("ROBOT_UNLOAD", "hall1/robot/arm01", {"part_id": self.robot_part["id"]})
            elif self.cnc_stage == "idle" and self.input_buffer and self.robot_part is None and not self.faults["cnc_failure"]:
                self.robot_part = self.input_buffer.pop(0)
                self.robot_stage = "loading"
                self.robot_remaining = c.load_s
                self._emit("ROBOT_LOAD", "hall1/robot/arm01", {"part_id": self.robot_part["id"]})

        if self.outfeed is not None and not self.faults["outfeed_jam"]:
            if self.outfeed["remaining"] > 0:
                self.outfeed["remaining"] -= 1
            if self.outfeed["remaining"] == 0 and len(self.output_buffer) < c.output_capacity:
                part = self.outfeed
                self.outfeed = None
                self.output_buffer.append(part)
                self._emit("PART_READY_FOR_DISPATCH", "hall1/buffer/output", {"part_id": part["id"]})

        if self.agv_part is not None and not self.faults["agv_failure"]:
            self.agv_remaining -= 1
            if self.agv_remaining <= 0:
                self.completed += 1
                cycle = self.tick - self.agv_part["created_s"]
                self.completed_cycles.append(cycle)
                self._emit("PART_DELIVERED", "hall1/agv/agv01", {"part_id": self.agv_part["id"], "cycle_time_s": cycle})
                self.agv_part = None

        if self.agv_part is None and self.output_buffer and not self.faults["agv_failure"]:
            self.agv_part = self.output_buffer.pop(0)
            self.agv_remaining = c.agv_trip_s
            self._emit("AGV_DISPATCH", "hall1/agv/agv01", {"part_id": self.agv_part["id"]})

        if self.faults["sensor_stuck_on"] and self.tick % 10 == 0:
            self._emit("SENSOR_STUCK_WARNING", "hall1/sensor/pe02", {"reading": True, "diagnostic": "SENSOR_STUCK_ON"})
        self._snapshot_event()

    def snapshot(self) -> dict:
        c = self.config
        asset_states = {
            "hall1/conveyor/infeed": "BLOCKED" if self.infeed is not None and self.infeed["remaining"] == 0 else ("RUNNING" if self.infeed else "IDLE"),
            "hall1/buffer/input": "FULL" if len(self.input_buffer) == c.input_capacity else ("OCCUPIED" if self.input_buffer else "EMPTY"),
            "hall1/robot/arm01": "FAULT" if self.faults["robot_failure"] else ("WORKING" if self.robot_stage != "idle" else "IDLE"),
            "hall1/cnc/cnc01": "FAULT" if self.faults["cnc_failure"] else ("PROCESSING" if self.cnc_stage == "working" else ("COMPLETE" if self.cnc_stage == "complete" else "IDLE")),
            "hall1/conveyor/outfeed": "BLOCKED" if self.faults["outfeed_jam"] or (self.outfeed is not None and self.outfeed["remaining"] == 0) else ("RUNNING" if self.outfeed else "IDLE"),
            "hall1/buffer/output": "FULL" if len(self.output_buffer) == c.output_capacity else ("OCCUPIED" if self.output_buffer else "EMPTY"),
            "hall1/agv/agv01": "FAULT" if self.faults["agv_failure"] else ("MOVING" if self.agv_part else "IDLE"),
        }
        metrics = {
            "created": self.created, "delivered": self.completed, "work_in_progress": self.created - self.completed,
            "input_buffer": len(self.input_buffer), "output_buffer": len(self.output_buffer),
            "input_capacity": c.input_capacity, "output_capacity": c.output_capacity,
            "throughput_per_hour": round(self.completed * 3600 / self.tick, 2) if self.tick else 0.0,
            "mean_cycle_time_s": round(sum(self.completed_cycles) / len(self.completed_cycles), 2) if self.completed_cycles else None,
            "cnc_busy_s": self.cnc_busy_s, "cnc_fault_s": self.cnc_fault_s,
            "quality_qualified_oee": None, "oee_reason": "No validated production schedule or quality measurements",
        }
        # Each generated part exists exactly once among the material-flow positions or was delivered.
        locations = {"infeed": [self.infeed["id"]] if self.infeed else [],
                     "buffer_input": [p["id"] for p in self.input_buffer],
                     "robot": [self.robot_part["id"]] if self.robot_part else [],
                     "cnc": [self.cnc_part["id"]] if self.cnc_part else [],
                     "outfeed": [self.outfeed["id"]] if self.outfeed else [],
                     "buffer_output": [p["id"] for p in self.output_buffer],
                     "agv": [self.agv_part["id"]] if self.agv_part else []}
        sensor_states = {
            "hall1/sensor/pe01": self.infeed is not None,
            "hall1/sensor/pe02": bool(self.input_buffer) or self.faults["sensor_stuck_on"],
            "hall1/sensor/pe03": self.cnc_part is not None,
            "hall1/sensor/pe04": self.outfeed is not None,
        }
        return {"schema_version": SCHEMA_VERSION, "run_id": self.run_id, "origin": "SIMULATED", "virtual_time_s": self.tick,
                "source_quality": "STALE" if self.faults["telemetry_disconnect"] else "GOOD",
                "asset_quality": {aid: ("STALE" if aid == "hall1/conveyor/infeed" and self.faults["telemetry_disconnect"] else "GOOD")
                                  for aid in asset_states},
                "asset_states": asset_states, "sensor_states": sensor_states, "metrics": metrics,
                "faults": dict(self.faults), "parts": locations,
                "virtual_controller": {"robot_phase": self.robot_stage, "cnc_phase": self.cnc_stage,
                                       "agv_remaining_s": self.agv_remaining},
                "scenario": asdict(self.config)}

    def _snapshot_event(self):
        # Event sourcing via immutable, full per-tick checkpoints (small reference pilot only).
        self._emit("SNAPSHOT", "hall1", self.snapshot())

    def check_inventory_invariant(self) -> bool:
        snap = self.snapshot()
        ids = [p for subset in snap["parts"].values() for p in subset]
        return len(ids) == len(set(ids)) and len(ids) + self.completed == self.created
