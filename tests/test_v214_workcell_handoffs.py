"""v2.14 handoff assumptions create real job occupancy, never physical control."""
from copy import deepcopy
import pytest
from test_universal_resources_v157 import fixture
from test_v213_workcell_motion import linked_robot, linked_cnc
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release, verify_release
from industrial_twin.universal_workcell_motion_v213 import preview as motion_preview, apply as motion_apply, delete as motion_delete
from industrial_twin.universal_lab_evidence_v209 import delete as lab_delete
from industrial_twin.universal_handoffs_v214 import preview, apply, delete


def assign(p, mode='manual', load=5, unload=5):
    candidate = preview(p, 'make', mode, load, unload,
       'Synthetic timing assumption for demonstration only; not physically measured.')['candidate']
    return apply(p, candidate)


def test_worker_station_held_longer_and_material_ledger_is_balanced():
    p = fixture()
    p['worker_rosters']={'hall':[{'id':'W01','role':'operator','skills':['make']}]}
    p['detail_playback']=True
    baseline=simulate(p)
    q=assign(p)
    r=simulate(q)
    assert r['summary']['delivered'] < baseline['summary']['delivered']
    assert r['summary']['audit_errors']==0
    assert r['genealogy']['summary']['audit_errors']==0
    assert not any(x['error'] for x in r['ledger'])
    hand=r['workcell_handoffs'][0]
    assert hand['cycle_min']==p['stations'][0]['minutes']+10
    starts=[x for x in r['events'] if x['kind']=='start' and x['station']=='make']
    loads=[x for x in r['events'] if x['kind']=='workcell_load_start']
    processes=[x for x in r['events'] if x['kind']=='workcell_process_start']
    unloads=[x for x in r['events'] if x['kind']=='workcell_unload_start']
    assert starts and loads and processes and unloads
    a=starts[0]
    assert a['end_t']-a['t']==hand['cycle_min']
    assert processes[0]['t']==a['t']+5
    assert unloads[0]['t']==a['t']+5+p['stations'][0]['minutes']
    assert all(e['assignment_end'] - e['t']==hand['cycle_min']
               for e in r['events'] if e['kind']=='worker_assigned')
    assert q==unpack(pack(q))
    assert verify_release(release(q,'V214-1','reviewed handoff assumptions'))==q
    assert delete(q,'make')==p


def test_no_handoffs_stays_compatible_with_v213():
    p=fixture();q=deepcopy(p);q['workcell_handoffs']={}
    a=simulate(p);b=simulate(q)
    for field in ('summary','events','ledger','genealogy','stations'):
        assert a[field]==b[field]


def test_manual_requires_worker_and_honors_shifts():
    p=fixture();p['stations'][0]['workers']=0
    with pytest.raises(ValueError,match='requires at least one'):preview(p,'make','manual',1,1,'A user-entered synthetic time estimate.')
    p=fixture();p['stations'][0]['minutes']=p['plants'][0]['shift_hours']*60
    with pytest.raises(ValueError,match='fit the station'):preview(p,'make','manual',1,1,'A user-entered synthetic time estimate.')


def test_source_bound_robot_and_cnc_handoffs_and_deletion_cascade():
    p=linked_robot()
    p=motion_apply(p,motion_preview(p,'make')['candidate'])
    q=assign(p,'robot_assisted',2,2)
    validate(q)
    assert q['workcell_handoffs']['make']['motion_review_sha256']==p['workcell_motion']['make']['review_sha256']
    assert 'workcell_handoffs' not in motion_delete(q,'make')
    assert 'workcell_handoffs' not in lab_delete(q,'make')
    with pytest.raises(ValueError,match='source motion changed'):
        tampered=deepcopy(q)
        tampered['workcell_handoffs']['make']['motion_review_sha256']='0'*64
        # A changed digest itself is blocked (either source identity or checksum).
        validate(tampered)
    p,cam=linked_cnc();p=motion_apply(p,motion_preview(p,'make',cam)['candidate'])
    q=assign(p,'cnc_attended',2,3)
    assert simulate(q)['summary']['audit_errors']==0
    assert 'workcell_handoffs' not in lab_delete(q,'make')


def test_rejects_nonexistent_source_and_tampered_assumptions():
    p=fixture()
    with pytest.raises(ValueError,match='accepted v2.13'):preview(p,'make','robot_assisted',1,1,'Planning-only timing assumption.')
    q=assign(p)
    tampered=deepcopy(q);tampered['workcell_handoffs']['make']['load_min']=100
    with pytest.raises(ValueError,match='checksum'):validate(tampered)
    tampered=deepcopy(q);tampered['stations'][0]['minutes']+=1
    with pytest.raises(ValueError,match='station recipe changed'):validate(tampered)
    for val in [0,2.5,999,True]:
        with pytest.raises(ValueError,match='durations'):preview(p,'make','manual',val,1,'Planning-only timing assumption.')


def test_preexisting_local_handling_still_delays_output_without_double_booking():
    p=fixture();p['detail_playback']=True
    p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':5}}
    q=assign(p)
    r=simulate(q)
    assert r['summary']['audit_errors']==0
    assert r['genealogy']['summary']['audit_errors']==0
    fin=[e for e in r['events'] if e['kind']=='finish' and e['station']=='make']
    arrivals=[e for e in r['events'] if e['kind']=='handling_arrival' and e['station']=='make']
    assert fin and arrivals and arrivals[0]['t']>=fin[0]['t']+5
