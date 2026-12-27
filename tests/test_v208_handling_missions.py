"""v2.08: opt-in, user-reviewed waypoint missions affect the real DES."""
from copy import deepcopy
import math
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import simulate, validate
from industrial_twin.universal_assets import pack,unpack


def mission(carriers=1,speed=1):
    p=fixture()
    p['local_handling']={'hall':{'carriers':carriers,'minutes':5,'stations':['make']}}
    p['handling_routes']={'make':{'waypoints':[[-5,0],[-5,5],[5,5]],'speed_m_min':speed,'load_min':2,'unload_min':3}}
    p['playback_event_limit']=200000
    return p

def test_mission_timed_stock_and_named_resource():
    p=mission()
    r=simulate(p)
    moves=[e for e in r['events'] if e['kind']=='handling_departure']
    assert moves and r['summary']['audit_errors']==0 and r['genealogy']['summary']['audit_errors']==0
    assert all(e['vehicle']=='hall-carrier-1' and e['distance_m']==15 and e['travel_min']==15 and e['arrival']-e['t']==20 and e['return_t']-e['t']==35 for e in moves)
    assert len({e['vehicle'] for e in moves})==1
    arrived={(e['job'],e['t']) for e in r['events'] if e['kind']=='handling_arrival'}
    assert all((e['job'],e['arrival']) in arrived for e in moves if e['arrival'] <= p['days']*1440)
    returns=[e for e in r['events'] if e['kind']=='handling_return']
    assert returns and all(returns[i]['t']<=moves[i+1]['t'] for i in range(min(len(returns),len(moves)-1)))
    assert r['local_handling'][0]['vehicle_trips']['hall-carrier-1']==len(moves)
    assert r['event_log_truncated'] is False

def test_route_is_real_capacity_constraint_and_deterministic():
    fast=mission(carriers=2,speed=5)
    slow=mission(carriers=1,speed=.5)
    a=simulate(fast);b=simulate(slow)
    assert a['summary']['delivered']>b['summary']['delivered']
    assert simulate(slow)['events']==b['events']
    assert b['summary']['audit_errors']==0
    assert b['genealogy']['summary']['audit_errors']==0
    assert len({e['vehicle'] for e in a['events'] if e['kind']=='handling_departure'})==2

def test_legacy_fixed_carrier_preserves_previous_behavior():
    p=fixture();p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':60}}
    r=simulate(p)
    assert r['summary']['delivered']==23
    assert all('waypoints' not in e and e['arrival']-e['t']==60 for e in r['events'] if e['kind']=='handling_departure')
    assert not any(e['kind']=='handling_return' for e in r['events'])

def test_invalid_missions_rejected():
    p=mission()
    samples=[('zero-length', [[0,0],[0,0]],'zero-length'),('off-hall',[[0,0],[21,0]],'within the hall'),('bad-shape',[[0,0],[0]],'within the hall')]
    for _,path,message in samples:
        q=deepcopy(p);q['handling_routes']['make']['waypoints']=path
        with pytest.raises(ValueError,match=message):validate(q)
    q=deepcopy(p);q['handling_routes']['make']['speed_m_min']=0
    with pytest.raises(ValueError,match='speed'):validate(q)
    q=deepcopy(p);del q['local_handling']
    with pytest.raises(ValueError,match='requires enabled'):validate(q)
    q=deepcopy(p);q['handling_routes']['make']['load_min']=1.5
    with pytest.raises(ValueError,match='speed'):validate(q)

def test_portable_roundtrip_preserves_missions_and_no_mutation():
    p=mission();original=deepcopy(p)
    assert unpack(pack(p))==p
    simulate(p)
    assert p==original
