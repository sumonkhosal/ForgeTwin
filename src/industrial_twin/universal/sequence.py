"""ForgeTwin v2.17: opt-in, reviewed VIRTUAL fixture and output release gates.

This is minute-resolution DES sequencing and job-associated material *custody evidence*,
not tracking physical parts or commanding fixture/gripper/door hardware. Input/output
inventory and serial genealogy remain owned by universal_project.simulate().
"""
from copy import deepcopy
from .lab_evidence import digest, digest_matches, _need

SCHEMA = 'forgetwin-virtual-custody-sequence-v217-1'
MODE = 'virtual_fixture_release'


def _check(project, row):
    _need(isinstance(row, dict) and set(row) == {
        'schema', 'station', 'plant', 'mode', 'fixture_confirm_min',
        'release_check_min', 'coordination_sha256', 'handoff_sha256',
        'assumption', 'review_sha256'
    }, 'unexpected v2.17 sequence fields')
    station = next((s for s in project['stations'] if s['id'] == row['station']), None)
    _need(station is not None and row['schema'] == SCHEMA and row['mode'] == MODE
          and station['plant'] == row['plant'], 'sequence station/plant/mode mismatch')
    coordination = project.get('workcell_coordination', {}).get(row['station'])
    handoff = project.get('workcell_handoffs', {}).get(row['station'])
    _need(coordination is not None and handoff is not None,
          'review v2.14 handoff and v2.16 coordination before sequencing')
    _need(row['coordination_sha256'] == coordination['review_sha256']
          and row['handoff_sha256'] == handoff['review_sha256'],
          'handoff or dock coordination changed: review v2.17 again')
    a, b = row['fixture_confirm_min'], row['release_check_min']
    _need(type(a) is int and type(b) is int and 1 <= a <= 120 and 1 <= b <= 120,
          'fixture and release check times must be whole minutes (1–120)')
    total = station['minutes'] + handoff['load_min'] + handoff['unload_min'] + a + b
    shift = next(x['shift_hours'] for x in project['plants'] if x['id'] == station['plant']) * 60
    _need(total <= 10080 and (station['continuous'] or total <= shift),
          'declared workcell sequence cannot fit the processing horizon/shift')
    _need(isinstance(row['assumption'], str) and 8 <= len(row['assumption'].strip()) <= 240,
          'document the unverified fixture/release checks (8–240 characters)')
    _need(digest_matches({k:v for k,v in row.items() if k != 'review_sha256'}, row['review_sha256']),
          'sequence checksum mismatch')


def validate_sequences(project, maps=None):
    rows = project.get('workcell_sequences', {})
    _need(isinstance(rows, dict) and len(rows) <= 250, 'invalid v2.17 sequence register')
    for sid, row in rows.items():
        _need(isinstance(sid, str) and isinstance(row, dict) and sid == row.get('station'),
              'v2.17 sequence register key mismatch')
        _check(project, row)
    return rows


def preview(project, station, fixture_confirm_min, release_check_min, assumption):
    from .project import validate
    validate(project)
    st = next((s for s in project['stations'] if s['id'] == station), None)
    _need(st is not None, 'unknown v2.17 station')
    coord = project.get('workcell_coordination', {}).get(station)
    h = project.get('workcell_handoffs', {}).get(station)
    _need(coord is not None and h is not None,
          'v2.16 coordination with reviewed staging and handoff is required')
    candidate = {'schema':SCHEMA, 'station':station, 'plant':st['plant'], 'mode':MODE,
        'fixture_confirm_min':fixture_confirm_min, 'release_check_min':release_check_min,
        'coordination_sha256':coord['review_sha256'], 'handoff_sha256':h['review_sha256'],
        'assumption':assumption.strip() if isinstance(assumption, str) else assumption}
    candidate['review_sha256'] = digest(candidate)
    _check(project, candidate)
    return {'candidate':candidate, 'summary':{
        'station':station, 'plant':st['plant'], 'mode':MODE,
        'load_min':h['load_min'], 'fixture_confirm_min':fixture_confirm_min,
        'processing_min':st['minutes'], 'unload_min':h['unload_min'],
        'release_check_min':release_check_min,
        'nominal_cycle_min':st['minutes']+h['load_min']+h['unload_min']+
            fixture_confirm_min+release_check_min},
        'warning':'Virtual planning gates only. No gripper, fixture, spindle, door, light curtain, safety PLC or sensor feedback. Inventory is still ledger-authoritative.'}


def apply(project, candidate):
    from .project import validate
    validate(project)
    _need(isinstance(candidate, dict), 'missing sequence candidate')
    result = deepcopy(project)
    result.setdefault('workcell_sequences', {})[candidate.get('station')] = deepcopy(candidate)
    validate(result)
    return result


def delete(project, station):
    from .project import validate
    result = deepcopy(project)
    _need(station in result.get('workcell_sequences', {}), 'no sequence policy at station')
    clear_dependent(result, station)
    validate(result)
    return result


def clear_dependent(project, station):
    project.get('workcell_sequences', {}).pop(station, None)
    if not project.get('workcell_sequences'):
        project.pop('workcell_sequences', None)
