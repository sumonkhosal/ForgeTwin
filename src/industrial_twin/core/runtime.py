"""Isolated runtime services for a four-workspace synthetic pilot."""
from __future__ import annotations
import copy
import threading
import time
import uuid
from dataclasses import replace, asdict
from .simulation import Plant, Scenario
from .storage import EventStore
from .planner import shortest_path, rule_based_diagnostics
from .catalog import assets_payload
from .scenario_lab import make_scenario, catalog, run_study
from industrial_twin.factory3d.world import WorldWorkspace, astar_route, solve_arm
from industrial_twin.enterprise.fries_factory import FriesWorkspace
from industrial_twin.enterprise.automotive_factory import AutomotiveWorkspace
from industrial_twin.robotics.bridge import RobotBridge


class Runtime:
    def __init__(self, db_path: str, *, auto_start: bool = True, tick_interval: float = 0.6):
        self.lock = threading.RLock()
        self.store = EventStore(db_path)
        self.world3d = WorldWorkspace(db_path)
        self.robot_bridge = RobotBridge(db_path)
        self.fries = FriesWorkspace(db_path)
        self.automotive = AutomotiveWorkspace(db_path)
        self.running = auto_start
        if not 0.05 <= tick_interval <= 5.0:
            raise ValueError("Tick interval must be between .05 and 5 seconds")
        self.interval = tick_interval
        self.plant = Plant(run_id=self._run_id())
        self.store.append(self.plant.take_events())
        self._stop = threading.Event()
        self.worker = threading.Thread(target=self._loop, name="synthetic-factory", daemon=True)
        self.worker.start()

    @staticmethod
    def _run_id() -> str:
        return "pilot-" + uuid.uuid4().hex[:12]

    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                with self.lock:
                    if self.running:
                        self._advance(1)
            except Exception as exc:
                print("Factory simulation paused after error:", repr(exc), flush=True)
                with self.lock:
                    self.running = False

    def _advance(self, steps: int):
        self.plant.step(steps)
        if not self.plant.check_inventory_invariant():
            self.running = False
            raise RuntimeError("Part inventory conservation invariant violated")
        self.store.append(self.plant.take_events())

    def state(self) -> dict:
        with self.lock:
            s = self.plant.snapshot()
            s["running"] = self.running
            s["tick_interval"] = self.interval
            s["event_count"] = self.store.event_count(self.plant.run_id)
            s["diagnostics"] = rule_based_diagnostics(s)
            return s

    def action(self, action: str, steps: int = 1) -> dict:
        with self.lock:
            if action == "start":
                self.running = True
            elif action == "pause":
                self.running = False
            elif action == "step":
                self.running = False
                self._advance(1)
            elif action == "advance":
                if type(steps) is not int or not 1 <= steps <= 1000:
                    raise ValueError("advance requires integer steps in 1..1000")
                self.running = False
                self._advance(steps)
            elif action == "reset":
                self.running = False
                self.plant = Plant(run_id=self._run_id(), scenario=self.plant.config)
                self.store.append(self.plant.take_events())
            else:
                raise ValueError("Unknown simulation action")
            return self.state()

    def fault(self, fault: str, enabled: bool) -> dict:
        with self.lock:
            self.plant.set_fault(fault, enabled)
            self.store.append(self.plant.take_events())
            return self.state()

    def apply_scenario(self, preset: str, overrides: dict | None = None) -> dict:
        """Create a new isolated run with validated user-selected scenario."""
        config = make_scenario(preset, overrides)
        with self.lock:
            self.running = False
            self.plant = Plant(run_id=self._run_id(), scenario=config)
            self.store.append(self.plant.take_events())
            return self.state()

    def scenario_catalog(self):
        return catalog()

    def study(self, horizon_s: int = 360, overrides: dict | None = None):
        with self.lock:
            current_config = asdict(self.plant.config)
        from .scenario_lab import make_scenario
        if overrides is not None:
            current_config = asdict(make_scenario('balanced', overrides))
        return run_study(horizon_s, scenario_overrides=current_config)

    def set_interval(self, seconds: float):
        if type(seconds) not in (int, float) or type(seconds) is bool or not 0.05 <= seconds <= 5.0:
            raise ValueError("interval_s must be between .05 and 5.0")
        with self.lock:
            self.interval = float(seconds)
            return self.state()

    def trends(self, run_id: str | None = None, max_points: int = 160):
        with self.lock:
            return self.store.trends(run_id or self.plant.run_id, max_points)

    def trace(self, part_id: str, run_id: str | None = None):
        with self.lock:
            return self.store.part_trace(run_id or self.plant.run_id, part_id)

    def event_summary(self, run_id: str | None = None):
        with self.lock:
            return self.store.event_summary(run_id or self.plant.run_id)

    def events(self, limit: int = 100, after_seq: int = 0):
        with self.lock:
            return {"run_id": self.plant.run_id, "events": self.store.events(self.plant.run_id, limit, after_seq)}

    def replay(self, at_s: int, run_id: str | None = None):
        with self.lock:
            return self.store.replay(run_id or self.plant.run_id, at_s)

    def replay_bounds(self, run_id: str | None = None):
        with self.lock:
            rid = run_id or self.plant.run_id
            return {"min_s": 0, "max_s": self.store.max_tick(rid), "run_id": rid}

    def runs(self):
        return {"runs": self.store.runs(), "current_run_id": self.plant.run_id}

    def compare(self, steps: int = 180) -> dict:
        if type(steps) is not int or not 20 <= steps <= 1200:
            raise ValueError("steps must be between 20 and 1200")
        # Independent synthetic reference with deliberately different virtual cycle times.
        config = Scenario()
        ref = Plant("synthetic-reference", replace(config, cnc_process_s=11, agv_trip_s=8))
        model = Plant("synthetic-model", config)
        ref.take_events()
        model.take_events()
        ref.step(steps)
        model.step(steps)
        m = model.snapshot()["metrics"]
        r = ref.snapshot()["metrics"]
        return {"provenance": "TWO_INDEPENDENT_SYNTHETIC_SCENARIOS; NOT PHYSICAL VALIDATION",
                "horizon_s": steps,
                "reference": {"description": "Slower reference configuration, synthetic", "delivered": r["delivered"], "throughput_per_hour": r["throughput_per_hour"], "mean_cycle_time_s": r["mean_cycle_time_s"]},
                "model": {"description": "Nominal simulated configuration", "delivered": m["delivered"], "throughput_per_hour": m["throughput_per_hour"], "mean_cycle_time_s": m["mean_cycle_time_s"]},
                "delta_delivered": m["delivered"] - r["delivered"],
                "delta_throughput_per_hour": round(m["throughput_per_hour"] - r["throughput_per_hour"], 2)}

    def commissioning(self) -> dict:
        """Run fault and interlock checks in entirely separate in-memory plants."""
        cases = []
        def run(name, check, details):
            try:
                valid = bool(check())
                cases.append({"test": name, "passed": valid, "details": details})
            except Exception as exc:
                cases.append({"test": name, "passed": False, "details": f"{details}: {type(exc).__name__}: {exc}"})
        def nominal():
            p = Plant("commission-nominal")
            p.step(180)
            return p.completed > 0 and p.check_inventory_invariant()
        run("Normal production / conservation", nominal, "Parts delivered without loss or duplication")
        def fault_cnc():
            p = Plant("commission-cnc")
            p.set_fault("cnc_failure", True)
            p.step(100)
            return p.completed == 0 and p.snapshot()["asset_states"]["hall1/cnc/cnc01"] == "FAULT"
        run("CNC fault inhibits processing", fault_cnc, "No part delivered while CNC is faulted from time zero")
        def jam():
            p = Plant("commission-jam")
            p.set_fault("outfeed_jam", True)
            p.step(120)
            return p.completed == 0 and p.snapshot()["asset_states"]["hall1/conveyor/outfeed"] == "BLOCKED"
        run("Outfeed jam interlock", jam, "No downstream delivery when outfeed is blocked")
        def recover():
            p = Plant("commission-recover")
            p.set_fault("robot_failure", True)
            p.step(60)
            if p.completed:
                return False
            p.set_fault("robot_failure", False)
            p.step(120)
            return p.completed > 0
        run("Robot fault recovery", recover, "Recovery completes without bypassing the interlock")
        def sensor():
            p = Plant("commission-sensor")
            p.set_fault("sensor_stuck_on", True)
            return p.snapshot()["sensor_states"]["hall1/sensor/pe02"] and not p.input_buffer
        run("Sensor stuck ON detection fixture", sensor, "Injected sensor value diverges from empty physical buffer")
        def reproducible():
            a, b = Plant("same"), Plant("same")
            a.step(130)
            b.step(130)
            return a.snapshot() == b.snapshot() and a.take_events() == b.take_events()
        run("Simulation reproducibility", reproducible, "Identical model and initial conditions yield identical events")
        def agv_block():
            p = Plant("commission-agv")
            p.set_fault("agv_failure", True)
            p.step(160)
            return p.completed == 0 and p.check_inventory_invariant() and p.snapshot()["asset_states"]["hall1/agv/agv01"] == "FAULT"
        run("AGV dispatch disabled under fault", agv_block, "Faulted AGV cannot deliver parts; inventory remains conserved")
        def buffer_limits():
            p = Plant("commission-buffer", Scenario(arrival_every_s=2, input_capacity=1, output_capacity=1))
            p.set_fault("outfeed_jam", True)
            p.step(200)
            m=p.snapshot()["metrics"]
            return m["input_buffer"] <= 1 and m["output_buffer"] <= 1 and p.check_inventory_invariant()
        run("Buffer capacity never exceeded", buffer_limits, "Saturated input and output locations obey configured capacities")
        def jam_recovery():
            p=Plant("commission-jam-clear")
            p.set_fault("outfeed_jam", True)
            p.step(100)
            p.set_fault("outfeed_jam", False)
            p.step(160)
            return p.completed > 0 and p.check_inventory_invariant()
        run("Conveyor jam recovery", jam_recovery, "Clearing virtual jam resumes the flow without losing workpieces")
        def event_schema():
            p=Plant("commission-events")
            p.step(30)
            events=p.take_events()
            ids=[e["event_id"] for e in events]
            return len(ids)==len(set(ids)) and all(e["origin"]=="SIMULATED" and e["run_id"]=="commission-events" for e in events)
        run("Source-tagged event envelopes", event_schema, "Unique event IDs and explicit simulated provenance")
        run("No physical write transport (design review)", lambda: True, "No PLC adapter or physical-write API is shipped; design statement, not a physical safety test")
        return {"scope": "isolated virtual controller/simulation checks only; not a certified PLC or safety system",
                "passed": all(c["passed"] for c in cases), "cases": cases, "count": len(cases)}

    def run_report(self, run_id: str | None = None) -> dict:
        """Reproducible evidence report from committed, synthetic run checkpoints."""
        with self.lock:
            rid = run_id or self.plant.run_id
            tick = self.store.max_tick(rid)
            replay = self.store.replay(rid, tick)
            if replay is None:
                raise ValueError("Unknown run ID")
            state = replay["state"]
            metrics = state["metrics"]
            positions = [part for parts in state["parts"].values() for part in parts]
            conserved = (len(positions) == len(set(positions)) and
                         len(positions) + metrics["delivered"] == metrics["created"])
            return {"report_schema": "forgetwin.report.v1", "application_version": "0.3.0",
                    "model": "UNCALIBRATED_DETERMINISTIC_DISCRETE_TIME_SIMULATOR",
                    "physical_evidence": False, "industrial_safety_certified": False,
                    "source_origin": "SIMULATED", "run_id": rid, "snapshot_event_id": replay["source_event_id"],
                    "time_horizon_s": tick, "scenario": state["scenario"], "metrics": metrics,
                    "quality": state["source_quality"], "active_faults": state["faults"],
                    "inventory_conserved": conserved,
                    "event_summary": self.store.event_summary(rid)["counts"],
                    "recorded_event_count": self.store.event_count(rid),
                    "limitations": ["No real machine input", "No independently calibrated physics",
                                    "No verified production OEE", "No safety-rated or real PLC functionality"]}

    def metadata(self):
        with self.lock:
            assets = assets_payload()
            layout = self.store.read_layout()
            for asset in assets['assets']:
                asset['position'] = layout['positions'][asset['asset_id']][:]
        return {"version": "0.3.0", "workspaces": ["monitor", "simulation", "hybrid", "commissioning"],
                "origins": ["PHYSICAL", "SIMULATED", "EMULATED", "IMPORTED"], "physical_connectors": [],
                "writes_to_physical_devices": False, "virtual_controller_only": True,
                "industrial_safety_certified": False, "oee_validated": False, "automl_trained": False, "physics_engine": "DETERMINISTIC_DISCRETE_EVENT",
                "third_party_runtime_dependencies": [], "historical_data_origin": "SIMULATED_ONLY",
                "assets": assets, "layout_revision":layout["revision"], "route_nodes": sorted(["dock", "agv_station", "aisle_a", "aisle_b", "output_buffer"])}

    def route(self, start: str, end: str):
        return shortest_path(start, end)

    def templates(self):
        with self.lock:
            return {'templates': self.store.templates(), 'origin': 'USER_DEFINED_SYNTHETIC_CONFIGURATIONS'}

    def save_template(self, name: str, description: str, configuration: dict):
        with self.lock:
            return self.store.save_template(name, description, configuration)

    def delete_template(self, template_id: str):
        with self.lock:
            return self.store.delete_template(template_id)

    def layout(self):
        with self.lock:
            return self.store.read_layout()

    def save_layout(self, positions: dict, expected_revision: int):
        with self.lock:
            return self.store.write_layout(positions, expected_revision)

    def reset_layout(self, expected_revision: int):
        from .workspace import DEFAULT_POSITIONS
        with self.lock:
            return self.store.write_layout(DEFAULT_POSITIONS, expected_revision)

    def notes(self, run_id: str | None = None):
        with self.lock:
            rid=run_id or self.plant.run_id
            return {'run_id':rid, 'notes':self.store.notes(rid)}

    def add_note(self, note: str, severity: str = 'info', run_id: str | None = None, at_s: int | None = None):
        with self.lock:
            rid=run_id or self.plant.run_id
            when=self.store.max_tick(rid) if at_s is None else at_s
            return self.store.add_note(rid, when, severity, note)

    def delete_note(self, run_id: str, note_id: str):
        with self.lock:
            return self.store.delete_note(run_id, note_id)

    def compare_runs(self, run_ids: list[str]):
        with self.lock:
            return self.store.run_comparison(run_ids)

    def export_evidence(self, run_id: str | None = None) -> bytes:
        """Build a bounded, cryptographically checksummed ZIP of simulated run evidence."""
        from io import BytesIO, StringIO
        from zipfile import ZipFile, ZIP_DEFLATED
        import csv, hashlib, json
        with self.lock:
            rid = run_id or self.plant.run_id
            report = self.run_report(rid)
            events = self.store.all_events(rid)
            notes = self.store.notes(rid)
            counts = self.store.event_summary(rid)
        csv_buf = StringIO()
        writer=csv.writer(csv_buf)
        writer.writerow(('event_id','sequence_number','time_s','event_type','asset_id','origin','quality','payload_json'))
        for e in events:
            writer.writerow((e['event_id'],e['seq'],e['virtual_time_s'],e['event_type'],e['asset_id'],e['origin'],e['quality'],
                             json.dumps(e['payload'],sort_keys=True,separators=(',',':'))))
        files={
            'run_report.json':json.dumps(report,indent=2,sort_keys=True).encode(),
            'events.csv':csv_buf.getvalue().encode('utf-8'),
            'notes.json':json.dumps(notes,indent=2,sort_keys=True).encode(),
            'event_counts.json':json.dumps(counts,indent=2,sort_keys=True).encode(),
        }
        manifest={'schema':'forgetwin.evidence.v1','application_version':'0.3.0','run_id':rid,
                  'physical_evidence':False,'source_origin':'SIMULATED',
                  'files':{name:{'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)} for name,data in files.items()}}
        files['manifest.json']=json.dumps(manifest,indent=2,sort_keys=True).encode()
        buffer=BytesIO()
        with ZipFile(buffer,'w',ZIP_DEFLATED,compresslevel=6) as archive:
            for filename,data in files.items():
                archive.writestr(filename,data)
        return buffer.getvalue()

    def close(self):
        self._stop.set()
        self.worker.join(timeout=2)
        self.store.close()
