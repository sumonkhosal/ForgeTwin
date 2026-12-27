"""Durable SQLite event store; idempotent events and replayable snapshots."""
from __future__ import annotations
import json
import uuid
import re
import sqlite3
import threading
from pathlib import Path
from datetime import datetime, timezone


class EventStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=15000")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            virtual_time_s INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            asset_id TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            ingested_at TEXT NOT NULL,
            origin TEXT NOT NULL,
            quality TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            UNIQUE(run_id, seq)
          );
          CREATE INDEX IF NOT EXISTS ix_events_run_seq ON events (run_id,seq);
          CREATE INDEX IF NOT EXISTS ix_events_run_tick ON events (run_id,virtual_time_s);
          CREATE TABLE IF NOT EXISTS scenario_templates (
            template_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
            config_json TEXT NOT NULL, created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS run_notes (
            note_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, at_s INTEGER NOT NULL,
            severity TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL
          );
          CREATE INDEX IF NOT EXISTS ix_notes_run ON run_notes (run_id,at_s);
          CREATE TABLE IF NOT EXISTS workspace_layout (
            key TEXT PRIMARY KEY, revision INTEGER NOT NULL,
            positions_json TEXT NOT NULL, updated_at TEXT NOT NULL
          );
        """)
        self.db.commit()

    def append(self, events: list[dict]) -> int:
        if not events:
            return 0
        now = datetime.now(timezone.utc).isoformat()
        records = [
            (e["event_id"], e["run_id"], e["sequence_number"], e["virtual_time_s"],
             e["event_type"], e["asset_id"], e["observed_at"], now,
             e["origin"], e["quality"], json.dumps(e["payload"], separators=(",", ":"), sort_keys=True))
            for e in events
        ]
        with self.lock, self.db:
            before = self.db.total_changes
            self.db.executemany("""INSERT OR IGNORE INTO events
                (event_id,run_id,seq,virtual_time_s,event_type,asset_id,observed_at,ingested_at,origin,quality,payload_json)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", records)
            return self.db.total_changes - before

    @staticmethod
    def _row(row):
        if row is None:
            return None
        record = dict(zip(["event_id", "run_id", "seq", "virtual_time_s", "event_type", "asset_id", "observed_at", "ingested_at", "origin", "quality", "payload"], row))
        record["payload"] = json.loads(record["payload"])
        return record

    def events(self, run_id: str, limit: int = 100, after_seq: int = 0, include_snapshots: bool = False):
        if not (1 <= limit <= 1000 and after_seq >= 0):
            raise ValueError("Invalid event pagination")
        predicate = "" if include_snapshots else " AND event_type != 'SNAPSHOT'"
        with self.lock:
            cur = self.db.execute(f"""SELECT event_id,run_id,seq,virtual_time_s,event_type,asset_id,observed_at,ingested_at,origin,quality,payload_json
                FROM events WHERE run_id=? AND seq>?{predicate} ORDER BY seq ASC LIMIT ?""", (run_id, after_seq, limit))
            return [self._row(row) for row in cur.fetchall()]

    def replay(self, run_id: str, at_s: int):
        if at_s < 0:
            raise ValueError("Cannot replay negative time")
        with self.lock:
            row = self.db.execute("""SELECT event_id,run_id,seq,virtual_time_s,event_type,asset_id,observed_at,ingested_at,origin,quality,payload_json
                FROM events WHERE run_id=? AND event_type='SNAPSHOT' AND virtual_time_s<=?
                ORDER BY virtual_time_s DESC,seq DESC LIMIT 1""", (run_id, at_s)).fetchone()
        event = self._row(row)
        return None if event is None else {"replayed_at_s": at_s, "source_event_id": event["event_id"], "state": event["payload"],
                                                "replay_provenance": "Historical snapshot of a SIMULATED run"}

    def runs(self, limit: int = 50):
        with self.lock:
            rows = self.db.execute("""SELECT run_id,MIN(ingested_at),MAX(ingested_at),MAX(virtual_time_s),COUNT(*)
                FROM events GROUP BY run_id ORDER BY MAX(ingested_at) DESC LIMIT ?""", (limit,)).fetchall()
        return [{"run_id": r[0], "first_ingested_at": r[1], "last_ingested_at": r[2],
                 "duration_s": r[3], "event_count": r[4]} for r in rows]

    def max_tick(self, run_id: str) -> int:
        with self.lock:
            row = self.db.execute("SELECT COALESCE(MAX(virtual_time_s),0) FROM events WHERE run_id=?", (run_id,)).fetchone()
        return int(row[0])

    def event_count(self, run_id: str) -> int:
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM events WHERE run_id=?", (run_id,)).fetchone()[0]

    def trends(self, run_id: str, max_points: int = 160) -> dict:
        """Downsample committed per-tick checkpoints without fabricating measurements."""
        if type(max_points) is not int or not 20 <= max_points <= 500:
            raise ValueError("max_points must be 20..500")
        last = self.max_tick(run_id)
        stride = max(1, (last + max_points - 1) // max_points)
        with self.lock:
            rows = self.db.execute("""SELECT virtual_time_s, payload_json FROM events
                WHERE run_id=? AND event_type='SNAPSHOT'
                AND (virtual_time_s % ? = 0 OR virtual_time_s=?)
                ORDER BY virtual_time_s ASC, seq ASC""", (run_id, stride, last)).fetchall()
        # Repeated snapshots at identical virtual time can occur after fault injection.
        by_time = {int(t): json.loads(value) for t, value in rows}
        points = []
        for tick, snap in sorted(by_time.items()):
            m = snap["metrics"]
            points.append({"t": tick, "delivered": m["delivered"], "created": m["created"],
                           "wip": m["work_in_progress"], "input_buffer": m["input_buffer"],
                           "output_buffer": m["output_buffer"], "throughput": m["throughput_per_hour"],
                           "cycle_time": m["mean_cycle_time_s"],
                           "active_faults": sum(bool(x) for x in snap["faults"].values()),
                           "cnc_utilization_pct": round(m["cnc_busy_s"] / tick * 100, 1) if tick else 0})
        return {"run_id": run_id, "origin": "SIMULATED", "downsample_interval_s": stride,
                "points": points, "total_duration_s": last, "metric_quality": "SYNTHETIC"}

    def part_trace(self, run_id: str, part_id: str) -> dict:
        import re
        if not re.fullmatch(r"W[0-9]{5}", part_id):
            raise ValueError("part_id must match W00001")
        with self.lock:
            rows = self.db.execute("""SELECT event_id,run_id,seq,virtual_time_s,event_type,asset_id,
                observed_at,ingested_at,origin,quality,payload_json FROM events
                WHERE run_id=? AND event_type!='SNAPSHOT'
                AND json_extract(payload_json, '$.part_id')=? ORDER BY seq LIMIT 200""",
                (run_id, part_id)).fetchall()
        return {"run_id": run_id, "part_id": part_id, "origin": "SIMULATED",
                "events": [self._row(row) for row in rows]}

    def event_summary(self, run_id: str) -> dict:
        with self.lock:
            rows = self.db.execute("""SELECT event_type,COUNT(*) FROM events
                WHERE run_id=? AND event_type!='SNAPSHOT' GROUP BY event_type
                ORDER BY COUNT(*) DESC,event_type""", (run_id,)).fetchall()
        return {"run_id": run_id, "counts": [{"event_type": key, "count": n} for key, n in rows]}

    def templates(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT template_id,name,description,config_json,created_at FROM scenario_templates ORDER BY created_at DESC, template_id DESC").fetchall()
        return [{"template_id": a, "name": b, "description": c, "configuration": json.loads(d), "created_at": e} for a,b,c,d,e in rows]

    def save_template(self, name: str, description: str, configuration: dict) -> dict:
        if type(name) is not str or not 1 <= len(name.strip()) <= 60:
            raise ValueError('Template name must be 1..60 characters')
        if type(description) is not str or len(description) > 240:
            raise ValueError('Template description must be at most 240 characters')
        from .scenario_lab import make_scenario
        from dataclasses import asdict
        clean = asdict(make_scenario('balanced', configuration))
        record = {"template_id": uuid.uuid4().hex, "name": name.strip(), "description": description.strip(),
                  "configuration": clean, "created_at": datetime.now(timezone.utc).isoformat()}
        with self.lock, self.db:
            n = self.db.execute('SELECT COUNT(*) FROM scenario_templates').fetchone()[0]
            if n >= 100:
                raise ValueError('Template library limit (100) reached')
            self.db.execute('INSERT INTO scenario_templates VALUES (?,?,?,?,?)',
                            (record['template_id'],record['name'],record['description'],json.dumps(clean,sort_keys=True),record['created_at']))
        return record

    def delete_template(self, template_id: str) -> dict:
        if type(template_id) is not str or not re.fullmatch('[a-f0-9]{32}', template_id):
            raise ValueError('Invalid template ID')
        with self.lock, self.db:
            cur=self.db.execute('DELETE FROM scenario_templates WHERE template_id=?',(template_id,))
            if cur.rowcount != 1:
                raise ValueError('Unknown template ID')
        return {'deleted': template_id}

    def notes(self, run_id: str) -> list[dict]:
        if not self.event_count(run_id):
            raise ValueError('Unknown run ID')
        with self.lock:
            rows=self.db.execute('SELECT note_id,run_id,at_s,severity,note,created_at FROM run_notes WHERE run_id=? ORDER BY at_s,note_id',(run_id,)).fetchall()
        return [dict(zip(('note_id','run_id','at_s','severity','note','created_at'),r)) for r in rows]

    def add_note(self, run_id: str, at_s: int, severity: str, note: str) -> dict:
        if type(at_s) is not int or at_s < 0 or at_s > self.max_tick(run_id) or not self.event_count(run_id):
            raise ValueError('Unknown run or note timestamp outside recorded bounds')
        if severity not in ('info','warning','critical'):
            raise ValueError('Note severity must be info, warning or critical')
        if type(note) is not str or not 1 <= len(note.strip()) <= 400:
            raise ValueError('Note must be 1..400 characters')
        item={'note_id':uuid.uuid4().hex,'run_id':run_id,'at_s':at_s,'severity':severity,
              'note':note.strip(),'created_at':datetime.now(timezone.utc).isoformat()}
        with self.lock, self.db:
            if self.db.execute('SELECT COUNT(*) FROM run_notes WHERE run_id=?',(run_id,)).fetchone()[0] >= 500:
                raise ValueError('Run note limit (500) reached')
            self.db.execute('INSERT INTO run_notes VALUES(?,?,?,?,?,?)',tuple(item.values()))
        return item

    def delete_note(self, run_id: str, note_id: str) -> dict:
        if type(note_id) is not str or not re.fullmatch('[a-f0-9]{32}', note_id):
            raise ValueError('Invalid note ID')
        with self.lock,self.db:
            cur=self.db.execute('DELETE FROM run_notes WHERE run_id=? AND note_id=?',(run_id,note_id))
            if cur.rowcount != 1:
                raise ValueError('Unknown note ID')
        return {'deleted':note_id}

    def read_layout(self) -> dict:
        from .workspace import DEFAULT_POSITIONS
        with self.lock:
            row=self.db.execute("SELECT revision,positions_json,updated_at FROM workspace_layout WHERE key='main'").fetchone()
        if row is None:
            return {'revision':0,'positions':DEFAULT_POSITIONS,'updated_at':None,'model':'DRAWING_ONLY'}
        return {'revision':row[0],'positions':json.loads(row[1]),'updated_at':row[2],'model':'DRAWING_ONLY'}

    def write_layout(self, positions: dict, expected_revision: int) -> dict:
        from .workspace import validate_layout
        clean=validate_layout(positions)
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError('Expected layout revision must be a nonnegative integer')
        with self.lock,self.db:
            current=self.db.execute("SELECT revision FROM workspace_layout WHERE key='main'").fetchone()
            actual=current[0] if current else 0
            if expected_revision != actual:
                raise ValueError('Layout revision conflict; reload before saving')
            new_rev=actual+1
            self.db.execute("""INSERT INTO workspace_layout(key,revision,positions_json,updated_at)
                VALUES('main',?,?,?) ON CONFLICT(key) DO UPDATE SET revision=excluded.revision,
                positions_json=excluded.positions_json,updated_at=excluded.updated_at""",
                (new_rev,json.dumps(clean,sort_keys=True),datetime.now(timezone.utc).isoformat()))
        return self.read_layout()

    def run_comparison(self, run_ids: list[str]) -> dict:
        if not isinstance(run_ids,list) or not 2 <= len(run_ids) <= 3 or len(set(run_ids)) != len(run_ids):
            raise ValueError('Compare 2 or 3 distinct recorded runs')
        results=[]
        for rid in run_ids:
            if type(rid) is not str or not re.fullmatch(r'pilot-[a-f0-9]{12}',rid):
                raise ValueError('Invalid run ID')
            replay=self.replay(rid,self.max_tick(rid))
            if replay is None:
                raise ValueError('Unknown run ID')
            snap=replay['state']; m=snap['metrics']
            results.append({'run_id':rid,'duration_s':snap['virtual_time_s'],'origin':'SIMULATED',
                            'scenario':snap['scenario'], 'metrics':{
                              k:m[k] for k in ('created','delivered','work_in_progress','throughput_per_hour','mean_cycle_time_s','cnc_busy_s')},
                            'active_faults':[k for k,v in snap['faults'].items() if v],
                            'notes':len(self.notes(rid))})
        base=results[0]['metrics']
        for result in results:
            met=result['metrics'];result['delta_delivered_vs_first']=met['delivered']-base['delivered']
            result['delta_throughput_vs_first']=round(met['throughput_per_hour']-base['throughput_per_hour'],2)
        return {'origin':'SIMULATED_ONLY','comparable_horizons':len(set(r['duration_s'] for r in results))==1,
                'warning':'Different run durations, faults and scenario settings may invalidate performance comparisons',
                'runs':results}

    def all_events(self, run_id: str, max_count: int = 20000) -> list[dict]:
        if not self.event_count(run_id):
            raise ValueError('Unknown run ID')
        if self.event_count(run_id)>max_count:
            raise ValueError('Run exceeds export limit of 20,000 events')
        with self.lock:
            rows=self.db.execute("""SELECT event_id,run_id,seq,virtual_time_s,event_type,asset_id,
                observed_at,ingested_at,origin,quality,payload_json FROM events WHERE run_id=? ORDER BY seq""",(run_id,)).fetchall()
        return [self._row(r) for r in rows]

    def close(self):
        with self.lock:
            self.db.close()
