"""Persistent, simulation-only Robotics Lab ↔ 3D factory trajectory bridge.

Frames: planning uses right-handed ROS-style Z-up (X,Y,Z), Godot uses
X-right/Y-up/Z-depth; local transform is [ROS X, ROS Z, -ROS Y].
This module does not connect to hardware and makes no clearance guarantees.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import uuid

from industrial_twin.core.asset_paths import repo_root
from .cobot_paths import plan as plan_cobot, ROBOT_MODELS

SCHEMA = 'forgetwin-robot-factory-bridge-1'
GODOT_CELL_ID = 'godot:demo_cobot'
MAX_RECORDS = 18


def _atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.forge-robot-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _finite(value: object, name: str, lower: float, upper: float) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f'{name} out of bounds')
    return float(value)


def _pose(x: float, z: float, yaw: float) -> dict:
    return {'x_m': _finite(x, 'base x', -40, 40),
            'z_m': _finite(z, 'base z', -25, 25),
            'yaw_deg': _finite(yaw, 'base yaw', -360, 360)}


class RobotBridge:
    def __init__(self, db_path: str, project_dir: Path | None = None):
        self.lock = threading.RLock()
        self.path = None if db_path == ':memory:' else Path(str(db_path) + '.robotcells.json')
        self.project_dir = project_dir or repo_root()
        native = self.project_dir / 'godot_factory' / 'data'
        self.godot_path = native / 'robot_paths_v012.json' if native.is_dir() else None
        self.revision = 0
        self.records = []
        if self.path and self.path.exists():
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            if saved.get('schema_version') != SCHEMA or not isinstance(saved.get('records'), list):
                raise ValueError('Unsupported saved robot path library format')
            self.records = saved['records'][-MAX_RECORDS:]
            self.revision = int(saved.get('revision', 0))
        # Ship and display an empty data contract even before planning.
        if self.godot_path and not self.godot_path.exists():
            self._sync_godot()

    def cells(self, world_assets: list) -> dict:
        cells = [{'workspace': 'godot', 'asset_id': GODOT_CELL_ID,
                  'name': 'Godot main hall · articulated demo cobot',
                  'base_pose': _pose(10, 12, 0), 'accuracy': 'reference mesh + animated DH proxy'}]
        for asset in world_assets:
            if asset['type'] != 'cobot':
                continue
            cells.append({'workspace': 'browser', 'asset_id': asset['id'],
                          'name': 'Browser factory · ' + asset['name'],
                          'base_pose': _pose(asset['x'], asset['z'], asset['yaw']),
                          'accuracy': 'procedural model + animated DH proxy'})
        return {'schema_version': SCHEMA, 'cells': cells,
                'revision': self.revision, 'records': self.summaries(),
                'godot_sync_available': self.godot_path is not None}

    def summaries(self) -> list:
        with self.lock:
            return [{'plan_id': r['plan_id'], 'asset_id': r['asset_id'],
                     'workspace': r['workspace'], 'model': r['model'],
                     'strategy': r['chosen_strategy'], 'status': r['result']['status'],
                     'created_utc': r['created_utc']}
                    for r in reversed(self.records)]

    def _target(self, data: dict, world_assets: list) -> tuple[str, str, dict]:
        workspace = data.get('workspace', 'godot')
        asset_id = data.get('asset_id', GODOT_CELL_ID if workspace == 'godot' else 'cobot-01')
        if workspace == 'godot' and asset_id == GODOT_CELL_ID:
            return workspace, asset_id, _pose(10, 12, 0)
        if workspace == 'browser':
            for asset in world_assets:
                if asset['id'] == asset_id and asset['type'] == 'cobot':
                    return workspace, asset_id, _pose(asset['x'], asset['z'], asset['yaw'])
        raise ValueError('Target must be an existing eligible virtual cobot')

    def calculate(self, request: dict, world_assets: list) -> dict:
        if not isinstance(request, dict):
            raise ValueError('JSON object expected')
        workspace, asset_id, pose = self._target(request, world_assets)
        model = request.get('model', 'ur10e')
        if model not in ROBOT_MODELS:
            raise ValueError('Unsupported kinematic robot model')
        calculation = plan_cobot(request)
        # Record rejected/no-path studies as evidence too; never turn them into playback.
        record = {'plan_id': 'rbt-' + uuid.uuid4().hex[:12], 'created_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
                  'workspace': workspace, 'asset_id': asset_id, 'base_pose': pose,
                  'model': model, 'chosen_strategy': calculation['recommended_strategy'],
                  'result': calculation,
                  'validation': 'SIMULATION_ONLY; position IK; sampled proxy collision checks; no physical controller output'}
        with self.lock:
            self.records.append(record)
            self.records = self.records[-MAX_RECORDS:]
            self.revision += 1
            self._save()
        return {**calculation, 'plan_id': record['plan_id'], 'workspace': workspace,
                'asset_id': asset_id, 'stored': True,
                'godot_sync_available': self.godot_path is not None}

    def get(self, plan_id: str | None = None, *, workspace: str | None = None, asset_id: str | None = None) -> dict | None:
        with self.lock:
            for entry in reversed(self.records):
                if plan_id and entry['plan_id'] != plan_id:
                    continue
                if workspace and entry['workspace'] != workspace:
                    continue
                if asset_id and entry['asset_id'] != asset_id:
                    continue
                return copy.deepcopy(entry)
        return None

    def choose(self, plan_id: str, strategy: str) -> dict:
        if not isinstance(strategy, str) or len(strategy) > 64:
            raise ValueError('Invalid strategy')
        with self.lock:
            entry = next((e for e in self.records if e['plan_id'] == plan_id), None)
            if not entry:
                raise ValueError('Unknown plan ID')
            if not any(c['strategy'] == strategy and c['feasible'] for c in entry['result']['candidates']):
                raise ValueError('Only feasible saved candidates can be selected')
            entry['chosen_strategy'] = strategy
            self.revision += 1
            self._save()
            return copy.deepcopy(entry)

    def document(self, workspace: str = 'godot') -> dict:
        if workspace not in ('godot', 'browser', 'all'):
            raise ValueError('Invalid workspace')
        with self.lock:
            relevant = [copy.deepcopy(r) for r in self.records if workspace == 'all' or r['workspace'] == workspace]
            return {'schema_version': SCHEMA, 'version': '0.12.0', 'revision': self.revision,
                    'origin': 'SIMULATED', 'coordinate_system': 'robot local Z-up to Godot local Y-up',
                    'records': relevant, 'warning': 'Research demonstration; not physical robot programs'}

    def _sync_godot(self) -> None:
        if self.godot_path:
            _atomic_json(self.godot_path, self.document('godot'))

    def _save(self) -> None:
        if self.path:
            _atomic_json(self.path, self.document('all'))
        self._sync_godot()
