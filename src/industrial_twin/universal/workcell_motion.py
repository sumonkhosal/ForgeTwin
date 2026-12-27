"""v2.13 opt-in, source-bound workcell motion *visual evidence*.

Robot DH geometry is educational and only accepted when a constant base translation
can account for the stored TCP samples. CNC paths require the SAME original CAM
JSON export as the v2.09 binding; no made-up cutting or machine-state sequence.
Neither changes DES times, machine actions, tool offsets, or controller safety.
"""
from copy import deepcopy
import math

from .lab_evidence import digest, digest_matches, _need, _number

SCHEMA = 'forgetwin-workcell-motion-v213-1'
MAX_CAM_MOVES = 2500


def _binding(project, station):
    link = project.get('lab_evidence', {}).get(station)
    _need(isinstance(link, dict), 'select an accepted v2.09 Robotics/CNC binding first')
    return link


def _robot(link):
    from industrial_twin.robotics.cobot_paths import frames
    rows = link['payload']['samples']; model = link['payload']['model']
    origins = []
    for row in rows:
        local = frames(row[4:10], model)['tcp_m']
        origins.append([row[i+1] - local[i] for i in range(3)])
    base = origins[0]
    max_resid = max(math.dist(base, p) for p in origins)
    _need(max_resid <= .002, 'source TCP cannot be explained by constant-translation educational DH FK (likely rotated base/tool frame); only original TCP playback is permitted')
    _need(all(_number(x, -50, 50) for x in base), 'invalid reconstructed base')
    return {'model': model, 'base_xyz_m': [round(v, 6) for v in base],
            'max_tcp_residual_mm': round(max_resid*1000, 4),
            'method': 'sampled_joints_educational_UR_DH_translation_only',
            'sample_count': len(rows)}


def _cam(link, report):
    _need(isinstance(report, dict) and digest_matches(report, link['source_sha256']),
          'reselect the exact original CAM JSON; source fingerprint differs')
    _need(report.get('schema_version') == 'forgetwin-cam-1'
          and report.get('validated_for_machine') is False, 'CAM preview is not the accepted unverified format')
    moves = report.get('toolpath')
    _need(isinstance(moves, list) and 1 <= len(moves) <= MAX_CAM_MOVES,
          'CAM path needs 1–2500 moves')
    _need(_number(report.get('estimated_cycle_s'), 0.001, 86400)
          and abs(report['estimated_cycle_s']-link['duration_s']) <= .01,
          'CAM duration differs from the accepted lab evidence')
    _need(isinstance(report.get('stock_mm'), list) and len(report['stock_mm']) == 3
          and all(_number(v, .01, 50000) for v in report['stock_mm']), 'invalid CAM stock')
    t = 0.; rows = []; previous = None
    for move in moves:
        _need(isinstance(move, dict), 'invalid CAM move')
        a, b = move.get('from_mm'), move.get('to_mm')
        _need(isinstance(a, list) and isinstance(b, list) and len(a) == len(b) == 3
              and all(_number(v, -50000, 50000) for v in a+b), 'invalid CAM XYZ')
        _need(move.get('mode') in ('G0', 'G1') and _number(move.get('feed_mm_min'), .001, 1e6)
              and type(move.get('tool')) is int and type(move.get('operation')) is int,
              'invalid CAM feed, mode, tool or operation')
        _need(previous is None or math.dist(a, previous) < .01,
              'CAM path contains an unexplained discontinuity')
        dt = math.dist(a, b) / move['feed_mm_min'] * 60
        _need(_number(dt, 0, 86400) and t + dt <= link['duration_s'] + .1,
              'computed CAM travel exceeds the accepted source duration')
        rows.append([round(t, 5), round(t+dt, 5),
                     *[round(v/1000, 6) for v in a],
                     *[round(v/1000, 6) for v in b],
                     move['mode'], move['tool']])
        t += dt; previous = b
    _need(abs(t - report.get('estimated_motion_s', -1)) <= .08,
          'CAM computed travel does not match its source estimate')
    _need(t <= link['duration_s'] + .1, 'invalid CAM total duration')
    return {'moves': rows, 'motion_s': round(t, 4),
            'non_motion_s': round(max(0, link['duration_s'] - t), 4),
            'stock_m': [round(x/1000, 6) for x in report['stock_mm']],
            'frame': 'illustrative_asset_center_not_machine_zero_or_G54',
            'method': 'piecewise_CAM_source_feed_estimate_not_machine_execution'}


def preview(project, station, report=None):
    from .project import validate
    validate(project)
    link = _binding(project, station)
    if link['kind'] == 'robot':
        _need(report is None, 'robot articulated review uses the accepted stored samples only')
        payload = _robot(link)
    else:
        payload = _cam(link, report)
    candidate = {'schema': SCHEMA, 'station': station, 'plant': link['plant'],
                 'slot': link['slot'], 'asset': link['asset'], 'kind': link['kind'],
                 'lab_evidence_sha256': link['evidence_sha256'],
                 'source_sha256': link['source_sha256'],
                 'source_revision': link['revision'], 'payload': payload}
    candidate['review_sha256'] = digest(candidate)
    return {'candidate': candidate, 'summary': {'station': station, 'kind': link['kind'],
            'source_sha256': link['source_sha256'], 'payload': payload if link['kind']=='robot' else {
                'moves':len(payload['moves']), 'motion_s':payload['motion_s'], 'non_motion_s':payload['non_motion_s']}},
            'warning': ('Educational DH articulation only; no OEM collision or tool calibration. '
                        if link['kind']=='robot' else
                        'CAM feed-based tool-center preview; no G54 coordinate alignment, tool change, door, spindle or material removal validation. ')
                       + 'Source duration does not change manufacturing cycle time.'}


def validate_motion(project, maps=None):
    records = project.get('workcell_motion', {})
    _need(isinstance(records, dict) and len(records) <= 250,
          'invalid workcell motion records')
    from .lab_evidence import validate_links
    # Cross-check with accepted records; `validate_links` is also called by the project validator.
    links = validate_links(project)
    for station, row in records.items():
        _need(isinstance(row, dict) and set(row) == {'schema','station','plant','slot','asset','kind',
              'lab_evidence_sha256','source_sha256','source_revision','payload','review_sha256'},
              'unexpected workcell motion fields')
        link = links.get(station)
        _need(link is not None and station == row['station'] and row['schema'] == SCHEMA
              and all(row[k] == link[v] for k, v in (
              ('plant','plant'),('slot','slot'),('asset','asset'),('kind','kind'),
              ('lab_evidence_sha256','evidence_sha256'),('source_sha256','source_sha256'),
              ('source_revision','revision'))), 'stale/mismatched linked workcell evidence')
        _need(digest_matches({k:v for k,v in row.items() if k!='review_sha256'}, row['review_sha256']),
              'workcell evidence checksum mismatch')
        if row['kind'] == 'robot':
            _need(row['payload'] == _robot(link), 'robot source / FK derivation changed')
        else:
            pay = row['payload']
            _need(isinstance(pay,dict) and set(pay) == {'moves','motion_s','non_motion_s','stock_m','frame','method'}
                  and pay['frame'] == 'illustrative_asset_center_not_machine_zero_or_G54'
                  and pay['method'] == 'piecewise_CAM_source_feed_estimate_not_machine_execution'
                  and isinstance(pay['moves'],list) and 1 <= len(pay['moves']) <= MAX_CAM_MOVES,
                  'invalid CAM motion evidence')
            _need(len(pay['stock_m'])==3 and all(_number(v, .00001,50) for v in pay['stock_m'])
                  and _number(pay['motion_s'], 0, 86400) and _number(pay['non_motion_s'], 0, 86400),
                  'invalid CAM units/duration')
            previous=None
            for i,move in enumerate(pay['moves']):
                _need(isinstance(move,list) and len(move)==10
                      and all(_number(v, -50, 86400) for v in move[:8])
                      and move[8] in ('G0','G1') and type(move[9]) is int,
                      'invalid CAM saved segment')
                _need(move[0] <= move[1] and move[0] >= 0 and move[1] <= link['duration_s'] + .1,
                      'CAM segment time exceeds recorded evidence')
                _need(previous is None or (move[0]>=previous[0]-1e-4
                      and math.dist(move[2:5],previous[5:8]) <= .00002),
                      'CAM path discontinuity / timestamp order')
                previous=move
            _need(abs(pay['moves'][-1][1] - pay['motion_s']) <= .001
                  and abs(pay['motion_s']+pay['non_motion_s']-link['duration_s']) <= .02,
                  'CAM recorded durations inconsistent')
    return records


def apply(project, candidate):
    from .project import validate
    validate(project)
    _need(isinstance(candidate, dict), 'missing reviewed workcell candidate')
    temp = deepcopy(project)
    prior = temp.get('workcell_handoffs', {}).get(candidate.get('station'))
    if prior and prior.get('mode') != 'manual' and prior.get('motion_review_sha256') != candidate.get('review_sha256'):
        # New motion evidence invalidates a previously reviewed source-linked handoff.
        temp['workcell_handoffs'].pop(candidate.get('station'), None)
        if not temp['workcell_handoffs']:
            temp.pop('workcell_handoffs')
    temp.setdefault('workcell_motion', {})[candidate.get('station')] = deepcopy(candidate)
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
    temp = deepcopy(project)
    _need(station in temp.get('workcell_motion', {}), 'no workcell motion to remove')
    if temp.get('workcell_handoffs', {}).get(station, {}).get('mode') != 'manual':
        temp.get('workcell_handoffs', {}).pop(station, None)
    if not temp.get('workcell_handoffs'):
        temp.pop('workcell_handoffs', None)
    del temp['workcell_motion'][station]
    if not temp['workcell_motion']:
        del temp['workcell_motion']
    from .ports import clear_dependent
    changed_station = candidate.get('station') if 'candidate' in locals() else station
    prior_port = temp.get('workcell_ports',{}).get(changed_station)
    if prior_port and (changed_station not in temp.get('workcell_handoffs',{}) or
                      prior_port['handoff_sha256'] != temp['workcell_handoffs'][changed_station]['review_sha256']):
        clear_dependent(temp,changed_station)
    validate(temp)
    return temp
