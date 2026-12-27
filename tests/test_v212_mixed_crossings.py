"""v2.12 regression: explicit pedestrian/vehicle shared crossings only."""
from copy import deepcopy
import pytest
from test_v211_operational_motion import worker_fixture, path, invariant
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release,verify_release


def crossing_fixture():
    p=worker_fixture()
    p['worker_rosters']={'hall':[dict(id='W01',role='inspector',skills=['inspect']),
                                 dict(id='W02',role='operator',skills=['make'])]}
    p['workforce_travel']['hall']['home_stations']={'W01':'make','W02':'make'}
    # A vertical vehicle corridor crosses the horizontal reviewed pedestrian
    # corridor at (0,7) in hall-centred metres. No real-world survey implied.
    points=[[0,-8],[0,8]]
    p['layout_paths'].append(path(p,'laneA','agv',points))
    p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':1}}
    p['handling_routes']={'make':{'waypoints':deepcopy(points),'speed_m_min':8,
                                   'load_min':0,'unload_min':0}}
    p['traffic_control']={'hall':{'station_paths':{'make':'laneA'},
                                  'conflict_groups':[],'headway_min':1}}
    p['mixed_crossings']={'hall':[{'id':'CROSS-01','pedestrian_path':'walk-01',
        'vehicle_path':'laneA','headway_min':1,'marker':[0,7]}]}
    validate(p)
    return p


def test_mixed_crossing_blocks_pedestrian_during_carrier_reservation():
    p=crossing_fixture();r=simulate(p);invariant(r)
    groups=r['mixed_crossings'][0]
    assert groups['pedestrian_blocks']>=1
    assert groups['pedestrian_wait_min']>=1
    assert groups['carrier_reservations']>=1
    assert groups['pedestrian_reservations']>=1
    holds=[e for e in r['events'] if e['kind']=='traffic_reserved'
           and 'mixed:hall:CROSS-01' in e['resources']]
    travels=[e for e in r['events'] if e['kind']=='worker_travel_departure'
             and e['worker']=='W01']
    assert holds and travels
    for h in holds:
        for w in travels:
            assert not (h['t'] < w['arrival'] and w['t'] < h['until'])
    assert any(e['kind']=='pedestrian_crossing_wait' for e in r['events'])
    assert any('NO collision' in limitation for limitation in r['limits'])
    assert unpack(pack(p))==p
    assert verify_release(release(p,'V212-1','mixed-crossing simulation'))==p


def test_no_crossing_means_exact_v211_simulation():
    p=crossing_fixture();q=deepcopy(p);del q['mixed_crossings']
    a=simulate(q);b=simulate(deepcopy(q))
    assert a==b
    assert 'mixed_crossings' not in a
    assert 'pedestrian_crossing_reserved' not in {e['kind'] for e in a['events']}


def test_crossing_can_hold_carrier_during_active_worker_trip():
    # In this independent geometry/timing case, inspect has a preloaded input
    # so the W01 worker sets off immediately. The first make carrier must wait
    # until pedestrian travel and its configured crossing headway are complete.
    p=crossing_fixture()
    next(x for x in p['buffers'] if x['id']=='product')['initial']=2
    p['workforce_travel']['hall']['speed_m_min']=0.1
    r=simulate(p);invariant(r)
    assert r['mixed_crossings'][0]['carrier_blocks']>0
    assert r['traffic_control'][0]['traffic_wait_min']>0
    worker=[e for e in r['events'] if e['kind']=='pedestrian_crossing_reserved']
    carrier=[e for e in r['events'] if e['kind']=='traffic_reserved' and 'mixed:hall:CROSS-01' in e['resources']]
    assert worker and carrier
    assert min(e['t'] for e in carrier)>=min(e['until'] for e in worker)


def test_rejects_stale_and_unrelated_and_distant_path_markers():
    p=crossing_fixture()
    for edit,match in [
        (lambda q: q['mixed_crossings']['hall'][0].update(vehicle_path='missing'), 'current reviewed'),
        (lambda q: q['mixed_crossings']['hall'][0].update(marker=[16,13]), 'near BOTH'),
        (lambda q: q['mixed_crossings']['hall'][0].update(headway_min=-1), 'headway'),
        (lambda q: q['mixed_crossings']['hall'].append(deepcopy(q['mixed_crossings']['hall'][0])), 'duplicate'),
        (lambda q: q['stations'][1].update(x=q['stations'][1]['x']+0.5), 'current, explicitly reviewed'),
    ]:
        q=deepcopy(p);edit(q)
        with pytest.raises(ValueError,match=match):validate(q)
    q=deepcopy(p);del q['traffic_control']
    with pytest.raises(ValueError,match='both enabled'):validate(q)
    q=deepcopy(p);del q['workforce_travel']
    with pytest.raises(ValueError,match='both enabled'):validate(q)


def test_user_project_is_not_mutated_by_simulator():
    p=crossing_fixture();before=deepcopy(p);simulate(p);assert p==before
