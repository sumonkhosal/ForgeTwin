"""ForgeTwin v2.09: explicit, immutable-in-effect lab evidence bound to a DES workcell.

This module ONLY reads JSON evidence; it cannot command robots, run G-code, or change
manufacturing time. SHA-256 identifies the reviewed input, not its authenticity.
"""
from copy import deepcopy
from hashlib import sha256
import json
import math
import re

SCHEMA = 'forgetwin-lab-binding-v209-1'
ID = re.compile(r'^[A-Za-z0-9_.-]{1,80}$')
MAX_SAMPLES = 2500


def canonical(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, float):
        return int(x) if math.isfinite(x) and x.is_integer() else x
    if isinstance(x, list):
        return [canonical(v) for v in x]
    if isinstance(x, dict):
        return {k: canonical(v) for k, v in x.items()}
    return x


def raw_digest(x):
    return sha256(json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def digest(x):
    return raw_digest(canonical(x))


def digest_matches(x, expected):
    return expected == digest(x) or expected == raw_digest(x)


def _need(ok, description):
    if not ok:
        raise ValueError('Lab evidence: ' + description)


def _number(x, low=-1e6, high=1e6):
    return type(x) in (int, float) and math.isfinite(x) and low <= x <= high


def _text(x, size=120):
    return isinstance(x, str) and 1 <= len(x.strip()) <= size and not any(ord(c) < 32 for c in x)


def _target(project, station, slot, asset):
    stations = {s['id']: s for s in project['stations']}
    _need(station in stations, 'select a known operation')
    st = stations[station]
    _need(type(slot) is int and 0 <= slot < st['positions'], 'select a valid operation slot')
    slots = project.get('machine_slots', {}).get(station, [])
    _need(slot < len(slots) and slots[slot].get('asset') == asset,
          'bind a specifically mapped machine slot before importing lab evidence')
    assets = {a['id']: a for a in project.get('geometry', {}).get(st['plant'], {}).get('assets', [])}
    _need(asset in assets, 'the machine slot needs a placed equipment asset')
    _need(assets[asset]['type'] not in ('wall', 'roof_panel', 'column', 'fence', 'storage_zone'),
          'lab evidence cannot be attached to a structural asset')
    return st


def _timing(seconds, minutes):
    delta = seconds - minutes * 60
    return {'difference_s': round(delta, 4),
            'matches': abs(delta) <= max(1.0, min(30.0, seconds * .05)),
            'policy': 'Review only. Simulation uses station.minutes; evidence never changes station duration.'}


def _robot_samples(report):
    from industrial_twin.robotics.studio import SCHEMA as ROBOT_SCHEMA, validate_station
    from industrial_twin.robotics.cobot_paths import LIMITS
    _need(report.get('source') == 'ForgeTwin v0.30 sampled robotics planning, no controller output',
          'expected Robotics Studio v0.30 export')
    raw = report.get('station'); preview = report.get('preview')
    _need(isinstance(raw, dict) and isinstance(preview, dict), 'missing robot station or preview')
    st = validate_station(raw)
    _need(preview.get('schema_version') == ROBOT_SCHEMA and preview.get('status') == 'PREVIEWED'
          and preview.get('origin') == 'SIMULATED' and preview.get('hardware_output') is False
          and preview.get('controller_validated') is False and preview.get('errors') == [],
          'robot trajectory is incomplete, has unknown units or is not a simulation-only preview')
    _need(preview.get('model') == st['model'], 'robot model does not match the exported station')
    points = preview.get('trajectory')
    _need(isinstance(points, list) and 2 <= len(points) <= MAX_SAMPLES,
          'robot trajectory must have 2–2500 samples')
    seconds = preview.get('duration_s')
    _need(_number(seconds, .0001, 86400), 'invalid robot duration in seconds')
    _need(preview.get('samples') == len(points), 'trajectory sample count mismatch')
    samples = []
    last_t = -1.0
    for i, row in enumerate(points):
        _need(isinstance(row, dict), 'invalid trajectory sample')
        t, xyz, joints = row.get('t_s'), row.get('tcp_world_m'), row.get('joints_rad')
        _need(_number(t, 0, 86400) and t > last_t if i else t == 0,
              'timestamps must start at 0 and strictly increase in seconds')
        _need(isinstance(xyz, list) and len(xyz) == 3 and all(_number(v, -50, 50) for v in xyz),
              'robot TCP must contain three finite metre values')
        _need(isinstance(joints, list) and len(joints) == 6 and all(_number(j, *LIMITS[k]) for k, j in enumerate(joints)),
              'joint samples violate modelled six-axis limits')
        samples.append([round(t, 5), *[round(v, 6) for v in xyz], *[round(v, 7) for v in joints]])
        last_t = t
    _need(abs(last_t - seconds) <= .02, 'trajectory endpoint must match duration')
    return st['model'], samples, seconds


def prepare(project, station, slot, filename, report, revision, *, yaw_deg=0, base_height_m=0,
            program_id=None, machine_id=None, fixture_id=None):
    """Return a review candidate. Does not modify the input project."""
    from .project import validate
    validate(project)
    _need(_text(filename, 180) and filename.lower().endswith('.json') and '/' not in filename and '\\' not in filename,
          'select a local JSON export filename (no directory paths)')
    _need(_text(revision, 64), 'declare the source revision')
    _need(_number(yaw_deg, -360, 360) and _number(base_height_m, 0, 10),
          'invalid yaw or base height')
    _need(isinstance(report, dict), 'source must be a JSON object')
    _need(len(json.dumps(report, allow_nan=False)) <= 3_000_000, 'source is too large')
    _need(type(slot) is int, 'slot must be an integer')
    slots = project.get('machine_slots', {}).get(station, [])
    _need(0 <= slot < len(slots), 'operation needs a mapped machine slot')
    asset = slots[slot].get('asset')
    st = _target(project, station, slot, asset)
    if 'preview' in report and 'station' in report:
        kind = 'robot'; model, samples, seconds = _robot_samples(report)
        payload = {'model': model, 'samples': samples, 'coordinate_frame': 'robot_source_world_XY_horizontal_Z_up_m'}
        source_schema = 'forgetwin-robot-studio-v030-export'
        identity = {'program_id': program_id or st['id'], 'machine_id': machine_id or model,
                    'fixture_id': fixture_id or 'not-declared'}
    else:
        _need(report.get('schema_version') == 'forgetwin-cam-1' and report.get('validated_for_machine') is False
              and isinstance(report.get('toolpath'), list) and bool(report['toolpath']),
              'expected an unverified ForgeTwin CAM preview with a nonempty toolpath')
        seconds = report.get('estimated_cycle_s')
        _need(_number(seconds, .0001, 86400), 'invalid CAM estimated cycle seconds')
        _need(_text(program_id, 80) and _text(machine_id, 80) and _text(fixture_id, 80),
              'CAM evidence needs declared program, machine and fixture IDs')
        _need(st['kind'] == 'cnc', 'CAM evidence requires a CNC-kind operation; cannot assign a machining report to a packaging, tank, or unrelated station')
        identity = {'program_id': program_id, 'machine_id': machine_id, 'fixture_id': fixture_id}
        payload = {'source_status': 'unverified CAM simulation; no G-code execution or observed machining states'}
        source_schema = 'forgetwin-cam-1'; kind = 'cnc'
    timing = _timing(seconds, st['minutes'])
    candidate = {'schema': SCHEMA, 'kind': kind, 'station': station, 'slot': slot,
                 'asset': asset, 'plant': st['plant'], 'revision': revision.strip(),
                 'source_file': filename, 'source_schema': source_schema, 'source_sha256': digest(report),
                 'source_status': 'simulated_not_controller_validated',
                 'duration_s': seconds, 'station_minutes_at_review': st['minutes'],
                 'yaw_deg': round(yaw_deg, 4), 'base_height_m': round(base_height_m, 4),
                 'identity': identity, 'timing': timing, 'payload': payload}
    candidate['evidence_sha256'] = digest(candidate)
    return {'candidate': candidate, 'timing': timing,
            'warning': ('Duration mismatch; explicitly acknowledge before accepting. ' if not timing['matches'] else '')
            + 'Simulation-only data; no collision, controller, payload, fixture or safety qualification.',
            'summary': {'kind': kind, 'operation': station, 'slot': slot + 1, 'asset': asset,
                        'source_file': filename, 'revision': revision, 'source_sha256': candidate['source_sha256'],
                        'seconds': seconds, 'station_seconds': st['minutes']*60,
                        'sample_count': len(payload.get('samples', []))}}


def validate_links(project, maps=None):
    links = project.get('lab_evidence', {})
    _need(isinstance(links, dict) and len(links) <= 250, 'invalid lab evidence registry')
    for sid, row in links.items():
        _need(isinstance(row, dict) and row.get('schema') == SCHEMA and sid == row.get('station'),
              'invalid binding or operation key')
        _need(set(row) == {'schema','kind','station','slot','asset','plant','revision','source_file',
                          'source_schema','source_sha256','source_status','duration_s',
                          'station_minutes_at_review','yaw_deg','base_height_m','identity','timing','payload','evidence_sha256'},
              'unknown/missing lab binding fields')
        _need(_text(row['revision'], 64) and _text(row['source_file'], 180)
              and row['source_file'].lower().endswith('.json')
              and bool(re.fullmatch(r'[a-f0-9]{64}', row['source_sha256'])),
              'invalid source provenance')
        _need(row['kind'] in ('robot', 'cnc') and row['source_status'] == 'simulated_not_controller_validated',
              'unsupported lab source type/status')
        _need(_number(row['duration_s'], .0001, 86400)
              and _number(row['yaw_deg'], -360, 360)
              and _number(row['base_height_m'], 0, 10)
              and type(row['station_minutes_at_review']) is int,
              'invalid duration, orientation or placement')
        st = _target(project, sid, row['slot'], row['asset'])
        if row['kind'] == 'cnc':
            _need(st['kind'] == 'cnc', 'CAM evidence requires a CNC-kind operation; review stale binding')
        _need(row['plant'] == st['plant'], 'binding plant does not match operation')
        _need(row['station_minutes_at_review'] == st['minutes'],
              'station duration changed; remove/review lab binding before validating')
        _need(row['timing'] == _timing(row['duration_s'], st['minutes']),
              'binding duration comparison changed')
        _need(isinstance(row['identity'], dict) and set(row['identity']) == {'program_id','machine_id','fixture_id'}
              and all(_text(v, 80) for v in row['identity'].values()), 'invalid source program/machine identity')
        _need(row['source_schema'] == ('forgetwin-robot-studio-v030-export' if row['kind']=='robot' else 'forgetwin-cam-1'),
              'source type/schema mismatch')
        if row['kind'] == 'robot':
            payload=row['payload']; samples = payload.get('samples') if isinstance(payload, dict) else None
            _need(isinstance(payload, dict) and payload.get('coordinate_frame') == 'robot_source_world_XY_horizontal_Z_up_m'
                  and _text(payload.get('model')) and isinstance(samples, list)
                  and 2 <= len(samples) <= MAX_SAMPLES, 'invalid robot payload')
            last=-1
            from industrial_twin.robotics.cobot_paths import LIMITS
            for i, s in enumerate(samples):
                _need(isinstance(s,list) and len(s)==10 and all(_number(v) for v in s)
                      and (s[0] == 0 if i == 0 else s[0] > last)
                      and all(-50 <= v <= 50 for v in s[1:4])
                      and all(LIMITS[k][0] <= s[4+k] <= LIMITS[k][1] for k in range(6)),
                      'invalid robot sample or timestamps/joint limits')
                last=s[0]
            _need(abs(last-row['duration_s']) <= .02, 'robot sample duration differs from declared')
        else:
            _need(row['payload'] == {'source_status': 'unverified CAM simulation; no G-code execution or observed machining states'},
                  'unexpected CNC execution payload')
        clone = dict(row); signature = clone.pop('evidence_sha256')
        _need(digest_matches(clone, signature), 'evidence checksum mismatch; import/review again')
    return links


def apply(project, candidate, acknowledge_mismatch=False):
    from .project import validate
    validate(project)
    _need(isinstance(candidate, dict), 'invalid review candidate')
    temp = deepcopy(project)
    # A changed source invalidates any separately reviewed articulated/CAM preview.
    if temp.get('workcell_handoffs', {}).get(candidate.get('station'), {}).get('mode') != 'manual':
        temp.get('workcell_handoffs', {}).pop(candidate.get('station'), None)
    if not temp.get('workcell_handoffs'):
        temp.pop('workcell_handoffs', None)
    temp.get('workcell_motion', {}).pop(candidate.get('station'), None)
    if not temp.get('workcell_motion'): temp.pop('workcell_motion', None)
    temp.setdefault('lab_evidence', {})[candidate.get('station')] = deepcopy(candidate)
    validate_links(temp)
    _need(candidate['timing']['matches'] or acknowledge_mismatch is True,
          'duration mismatch needs an explicit review acknowledgement')
    from .ports import clear_dependent
    changed_station = candidate.get('station') if 'candidate' in locals() else station
    prior_port = temp.get('workcell_ports',{}).get(changed_station)
    if prior_port and (changed_station not in temp.get('workcell_handoffs',{}) or
                      prior_port['handoff_sha256'] != temp['workcell_handoffs'][changed_station]['review_sha256']):
        clear_dependent(temp,changed_station)
    validate(temp)
    return temp


def delete(project, station):
    from .project import validate
    # Permit removal of a stale binding after its station/geometry was edited.
    # Validate the resulting project, rather than trapping users in an invalid state.
    temp = deepcopy(project)
    _need(station in temp.get('lab_evidence', {}), 'no lab binding for operation')
    if temp.get('workcell_handoffs', {}).get(station, {}).get('mode') != 'manual':
        temp.get('workcell_handoffs', {}).pop(station, None)
    if not temp.get('workcell_handoffs'):
        temp.pop('workcell_handoffs', None)
    temp.get('workcell_motion', {}).pop(station, None)
    if not temp.get('workcell_motion'): temp.pop('workcell_motion', None)
    del temp['lab_evidence'][station]
    if not temp['lab_evidence']:
        del temp['lab_evidence']
    from .ports import clear_dependent
    changed_station = candidate.get('station') if 'candidate' in locals() else station
    prior_port = temp.get('workcell_ports',{}).get(changed_station)
    if prior_port and (changed_station not in temp.get('workcell_handoffs',{}) or
                      prior_port['handoff_sha256'] != temp['workcell_handoffs'][changed_station]['review_sha256']):
        clear_dependent(temp,changed_station)
    validate(temp)
    return temp
