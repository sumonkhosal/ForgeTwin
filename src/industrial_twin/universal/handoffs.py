"""ForgeTwin v2.14 — opt-in *declared* station load/unload resource phases.

The source-bound robot and CAM programs are not proof of a physical pick, grip,
fixture release or door interlock. The policy adds user-entered full-minute load
and unload phases to a manufacturing job; existing DES buffers, resource booking,
rejections, local handling and genealogy retain authority. No device commands.
"""
from copy import deepcopy
from .lab_evidence import digest, digest_matches, raw_digest, _need

SCHEMA = 'forgetwin-workcell-handoff-v214-1'
MODES = {'manual', 'robot_assisted', 'cnc_attended'}


def recipe_signature(project, station):
    row = next((v for v in project['stations'] if v['id'] == station), None)
    _need(row is not None, 'choose an existing station')
    # Full station recipe hash means any edited resource or layout requirement
    # invalidates the prior review and requires explicit re-acceptance.
    return digest(row)


def source_identity(project, station, mode):
    if mode == 'manual':
        return None
    motion = project.get('workcell_motion', {}).get(station)
    _need(isinstance(motion, dict), 'attach accepted v2.13 workcell motion before source-linked handoff')
    wanted = {'robot_assisted': 'robot', 'cnc_attended': 'cnc'}[mode]
    _need(motion.get('kind') == wanted, 'workcell motion kind is incompatible with handoff mode')
    return motion['review_sha256']


def _check(project, row):
    _need(isinstance(row, dict) and set(row) == {
        'schema', 'station', 'plant', 'mode', 'load_min', 'unload_min',
        'recipe_sha256', 'motion_review_sha256', 'assumption', 'review_sha256'
    }, 'unexpected handoff fields')
    station = row['station']
    st = next((x for x in project['stations'] if x['id'] == station), None)
    _need(st is not None and row['schema'] == SCHEMA and row['plant'] == st['plant'],
          'handoff station/plant mismatch')
    _need(isinstance(row['mode'], str) and row['mode'] in MODES and type(row['load_min']) is int and
          type(row['unload_min']) is int and 1 <= row['load_min'] <= 240 and
          1 <= row['unload_min'] <= 240, 'load and unload durations must be integers from 1 to 240 min')
    _need(st['workers'] >= 1 if row['mode'] in ('manual', 'cnc_attended') else True,
          'manual/CNC-attended handoff requires at least one station worker')
    total = st['minutes'] + row['load_min'] + row['unload_min']
    shift = next(x['shift_hours'] for x in project['plants'] if x['id'] == st['plant']) * 60
    _need(total <= 10080 and (st['continuous'] or total <= shift),
          'total load + production + unload must fit the station horizon/shift')
    _need(isinstance(row['assumption'], str) and 8 <= len(row['assumption'].strip()) <= 240,
          'document the unverified timing assumption in 8–240 characters')
    _need(digest_matches(next(v for v in project['stations'] if v['id'] == station), row['recipe_sha256']),
          'station recipe changed: review the handoff again')
    _need(row['motion_review_sha256'] == source_identity(project, station, row['mode']),
          'source motion changed: review/remove the handoff')
    _need(digest_matches({k: v for k, v in row.items() if k != 'review_sha256'}, row['review_sha256']),
          'handoff checksum mismatch')
    return st


def validate_handoffs(project, maps=None):
    rows = project.get('workcell_handoffs', {})
    _need(isinstance(rows, dict) and len(rows) <= 250, 'invalid handoff register')
    for sid, row in rows.items():
        _need(isinstance(sid, str) and isinstance(row, dict) and sid == row.get('station'),
              'handoff key differs from station')
        _check(project, row)
    return rows


def preview(project, station, mode, load_min, unload_min, assumption):
    from .project import validate
    validate(project)
    _need(isinstance(mode, str) and mode in MODES, 'unknown handoff mode')
    st = next((x for x in project['stations'] if x['id'] == station), None)
    _need(st is not None, 'unknown station')
    candidate = {'schema': SCHEMA, 'station': station, 'plant': st['plant'],
                 'mode': mode, 'load_min': load_min, 'unload_min': unload_min,
                 'recipe_sha256': recipe_signature(project, station),
                 'motion_review_sha256': source_identity(project, station, mode),
                 'assumption': assumption.strip() if isinstance(assumption, str) else assumption}
    candidate['review_sha256'] = digest(candidate)
    _check(project, candidate)
    return {'candidate': candidate,
            'summary': {'station': station, 'mode': mode, 'production_min': st['minutes'],
                        'load_min': load_min, 'unload_min': unload_min,
                        'effective_cycle_min': st['minutes'] + load_min + unload_min,
                        'resource_policy': 'same station positions and workers occupied for entire job'},
            'warning': 'Declared phase durations, NOT extracted from robot/CAM samples. No gripper, door, fixture, collision, or physical transfer validation.'}


def apply(project, candidate):
    from .project import validate
    validate(project)
    _need(isinstance(candidate, dict), 'missing handoff candidate')
    temp = deepcopy(project)
    from .ports import clear_dependent
    clear_dependent(temp,candidate.get('station'))
    temp.setdefault('workcell_handoffs', {})[candidate.get('station')] = deepcopy(candidate)
    validate(temp)
    return temp


def delete(project, station):
    from .project import validate
    temp = deepcopy(project)
    _need(station in temp.get('workcell_handoffs', {}), 'no handoff policy at station')
    from .ports import clear_dependent
    clear_dependent(temp,station)
    temp['workcell_handoffs'].pop(station)
    if not temp['workcell_handoffs']:
        temp.pop('workcell_handoffs')
    validate(temp)
    return temp
