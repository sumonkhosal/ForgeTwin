"""v2.11: opt-in *real DES constraints* and source-bound review guards."""
from copy import deepcopy
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import simulate, validate, schema
from industrial_twin.universal_layout_v210 import geometry_stamp
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release,verify_release


def path(p,rid,kind,waypoints):
    return dict(id=rid,plant='hall',kind=kind,waypoints=waypoints,width_m=1 if kind=='pedestrian' else 2.4,
                grid_m=1,source_geometry_sha256=geometry_stamp(p,'hall'),review_state='user_reviewed_layout_only')


def worker_fixture():
    p=fixture();p['stations'][0]['positions']=1;p['machine_slots']['make']=p['machine_slots']['make'][:1]
    p['materials'].append(dict(id='finished',name='Finished'));p['buffers'].append(dict(id='finished',plant='hall',material='finished',capacity=100,initial=0))
    second=dict(schema()['defaults']['stations'],id='inspect',name='Inspect',plant='hall',kind='inspection',
                x=24,z=15,width=2,depth=2,height=2,inputs={'product':1},output='finished',minutes=60,positions=1,workers=1)
    p['stations'].append(second);p['demand'][0]['buffer']='finished'
    p['worker_rosters']={'hall':[dict(id='W01',role='inspector',skills=['make','inspect'])]}
    p['layout_paths']=[path(p,'walk-01','pedestrian',[[-7,7],[7,7]])]
    p['workforce_travel']={'hall':dict(speed_m_min=3,home_stations={'W01':'make'},links=[])}
    p['workforce_travel']['hall']['links']=[{'from':'make','to':'inspect','path_id':'walk-01'}]
    validate(p)
    return p


def traffic_fixture():
    p=fixture();p['stations'][0]['positions']=1;p['machine_slots']['make']=p['machine_slots']['make'][:1]
    second=deepcopy(p['stations'][0]);second.update(id='make2',name='Second independent producer',x=20,z=10)
    p['stations'].append(second)
    p['local_handling']={'hall':dict(stations=['make','make2'],carriers=2,minutes=1)}
    mission=dict(waypoints=[[-8,-7],[8,-7]],speed_m_min=8,load_min=0,unload_min=0)
    p['handling_routes']={'make':deepcopy(mission),'make2':deepcopy(mission)}
    p['layout_paths']=[path(p,'laneA','agv',[[-8,-7],[8,-7]]),path(p,'laneB','agv',[[-8,-7],[8,-7]])]
    p['traffic_control']={'hall':dict(station_paths={'make':'laneA','make2':'laneB'},
                                      conflict_groups=[['laneA','laneB']],headway_min=2)}
    validate(p)
    return p


def invariant(r):
    assert r['summary']['audit_errors']==0
    assert r['genealogy']['summary']['audit_errors']==0
    assert all(x['error']==0 for x in r['ledger'])


def test_worker_travel_actually_delays_jobs_and_preserves_ledger():
    p=worker_fixture();baseline=deepcopy(p);del baseline['workforce_travel']
    reference=simulate(baseline);out=simulate(p)
    invariant(out)
    assert out['summary']['delivered']<reference['summary']['delivered']
    departures=[e for e in out['events'] if e['kind']=='worker_travel_departure']
    arrivals=[e for e in out['events'] if e['kind']=='worker_travel_arrival']
    assert len(departures)>0 and len(departures)==len(arrivals)
    assert all(e['arrival']-e['t']==5 and e['distance_m']==14 for e in departures)
    assert out['workforce_travel'][0]['travel_min']>0
    assert out['cost']['labor_travel_eur']>0
    assert out['worker_rosters'][0]['travel_trips']>0
    for first in departures:
        window=[e for e in out['events'] if e['kind']=='start' and 'W01' in e.get('worker_ids',[])
                and first['t']<=e['t']<first['arrival']]
        assert not window


def test_without_optin_same_baseline_and_roundtrip():
    p=worker_fixture();del p['workforce_travel'];a=simulate(p)
    q=deepcopy(p);del q['layout_paths'];b=simulate(q)
    assert a['summary']==b['summary'] and a['events']==b['events']
    p=worker_fixture();assert unpack(pack(p))==p
    assert verify_release(release(p,'V211-1','reviewed worker travel'))==p


def test_worker_route_stale_or_missing_or_unconnected_rejected():
    p=worker_fixture();q=deepcopy(p);q['stations'][1]['x']+=.5
    with pytest.raises(ValueError,match='current, explicitly reviewed'):validate(q)
    q=deepcopy(p);q['workforce_travel']['hall']['links'][0]['path_id']='missing'
    with pytest.raises(ValueError,match='current, explicitly reviewed'):validate(q)
    q=deepcopy(p);q['workforce_travel']['hall']['home_stations']={}
    with pytest.raises(ValueError,match='every named worker'):validate(q)
    q=deepcopy(p);q['workforce_travel']['hall']['links'][0]['to']='wrong'
    with pytest.raises(ValueError,match='same plant'):validate(q)
    q=deepcopy(p);q['workforce_travel']['hall']['speed_m_min']=float('nan')
    with pytest.raises(ValueError,match='speed'):validate(q)


def test_single_lane_crossing_is_exclusive_and_delays_handling():
    p=traffic_fixture();base=deepcopy(p);del base['traffic_control']
    before=simulate(base);after=simulate(p);invariant(after)
    assert after['traffic_control'][0]['blocked_dispatches']>0
    assert after['traffic_control'][0]['traffic_wait_min']>0
    assert after['local_handling'][0]['queue_min']>before['local_handling'][0]['queue_min']
    reservations=[e for e in after['events'] if e['kind']=='traffic_reserved']
    assert reservations
    for a,b in zip(reservations,reservations[1:]):
        assert b['t']>=a['until'] # all missions share declared crossing group
    assert after['summary']['audit_errors']==0
    assert verify_release(release(p,'V211-2','controlled crossing'))==p


def test_traffic_guards_for_reviewed_vehicle_paths():
    p=traffic_fixture()
    q=deepcopy(p);q['traffic_control']['hall']['station_paths']['make']='missing'
    with pytest.raises(ValueError,match='reviewed vehicle corridor'):validate(q)
    q=deepcopy(p);q['traffic_control']['hall']['conflict_groups']=[['laneA','missing']]
    with pytest.raises(ValueError,match='crossing group'):validate(q)
    q=deepcopy(p);q['handling_routes']['make']['waypoints']=[[-9,-7],[8,-7]]
    with pytest.raises(ValueError,match='corridor waypoints must match'):validate(q)
    q=deepcopy(p);q['traffic_control']['hall']['headway_min']=-1
    with pytest.raises(ValueError,match='headway'):validate(q)
    q=deepcopy(p);q['layout_paths'][0]['kind']='pedestrian'
    with pytest.raises(ValueError,match='reviewed vehicle corridor'):validate(q)
    q=deepcopy(p);q['stations'][1]['x']-=1
    with pytest.raises(ValueError,match='current, reviewed vehicle corridor'):validate(q)


def test_no_spontaneous_project_mutation_or_safety_claim():
    p=traffic_fixture();original=deepcopy(p);r=simulate(p)
    assert p==original
    assert any('not dynamic collision' in s.lower() for s in r['limits'])
    assert r['summary']['audit_errors']==0


def test_geometry_fingerprint_is_stable_under_browser_integer_float_normalization():
    p=worker_fixture();original=geometry_stamp(p,'hall')
    q=deepcopy(p)
    for key in ('x','z','width','depth','height'):
        if type(q['stations'][0][key]) is float and q['stations'][0][key].is_integer():
            q['stations'][0][key]=int(q['stations'][0][key])
    assert geometry_stamp(q,'hall')==original
    validate(q)
