"""v2.16 shared bidirectional DES staging. This is not safety PLC logic."""
from collections import defaultdict
from copy import deepcopy
import pytest
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_coordination_v216 import preview, apply, delete
from industrial_twin.universal_ports_v215 import delete as delete_port
from industrial_twin.universal_handoffs_v214 import delete as delete_handoff
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release, verify_release
from test_v215_spatial_handoffs import two_stations, add_port, NOTE

NOTE216='Shared bidirectional staging is a synthetic time-resource assumption, not a safety interlock.'

def shared():
    p=two_stations()
    for sid in ('make-a','make-b'):
        p=add_port(p,sid,'dock-01')
    return p

def lock(p,sid):
    return apply(p,preview(p,sid,NOTE216)['candidate'])

def test_serialized_unload_extends_machine_occupation_and_preserves_ledger():
    base=shared(); b=simulate(base)
    p=lock(lock(base,'make-a'),'make-b')
    r=simulate(p)
    assert r['summary']['audit_errors']==0
    assert r['genealogy']['summary']['audit_errors']==0
    assert all(e['error']==0 for e in r['ledger'])
    assert r['summary']['delivered'] <= b['summary']['delivered']
    assert any(x['blocked_unloads']>0 for x in r['workcell_coordination'])
    assert sum(x['unload_wait_min'] for x in r['workcell_coordination'])>0
    assert sum(x['unload_reservations'] for x in r['workcell_coordination'])>0
    # The entire staging point is one non-overlapping DES resource.
    reservations=sorted((e['t'], e['release_t'],e['kind']) for e in r['events']
      if e['kind'] in ('spatial_pickup_claim','spatial_unload_claim'))
    assert len(reservations)>4
    for a,b2 in zip(reservations,reservations[1:]):
        assert b2[0]>=a[1],(a,b2)
    # A job's release to stock must not precede completed unloading.
    finish={e['job']:e['t'] for e in r['events'] if e['kind']=='finish'}
    assert all(e['t']==finish[e['job']] for e in r['events'] if e['kind']=='workcell_unload_complete')
    assert all(e['physical_interlock_verified'] is False for e in r['events'] if e['kind']=='workcell_unload_wait')
    assert verify_release(release(p,'v216-1',NOTE216))==p
    assert unpack(pack(p))==p


def test_state_sequences_and_legacy_no_policy_fidelity():
    p=shared();baseline=simulate(p)
    empty=deepcopy(p);empty['workcell_coordination']={}
    assert simulate(empty)['summary']==baseline['summary']
    assert simulate(empty)['events']==baseline['events']
    q=lock(lock(p,'make-a'),'make-b');r=simulate(q)
    sequences=defaultdict(list)
    for e in r['events']:
        if e['kind']=='workcell_state':sequences[e['job']].append(e['state'])
    assert sequences
    for seq in sequences.values():
        assert seq[0]=='loading'
        if 'completed' in seq:
            assert seq[-1]=='completed'
            assert seq.index('processing') < seq.index('unloading') < seq.index('completed')
        if 'waiting_for_unload' in seq:
            assert seq.index('processing')<seq.index('waiting_for_unload')<seq.index('unloading')


def test_source_changes_tampering_and_cascade_removal():
    p=shared()
    with pytest.raises(ValueError, match='checksum'):
        cand=preview(p,'make-a',NOTE216)['candidate'];cand['assumption']+='x';apply(p,cand)
    q=lock(p,'make-a')
    changed=deepcopy(q);changed['workcell_ports']['make-a']['review_sha256']='0'*64
    with pytest.raises(ValueError):validate(changed)
    assert 'workcell_coordination' not in delete(q,'make-a')
    assert 'workcell_coordination' not in delete_port(q,'make-a')
    assert 'workcell_coordination' not in delete_handoff(q,'make-a')
    assert delete(q,'make-a')==p


def test_unrelated_station_or_misaligned_unload_rejected():
    p=shared()
    with pytest.raises(ValueError,match='staging'):
        preview(delete_port(p,'make-a'),'make-a',NOTE216)
    bad=deepcopy(p)
    port=bad['workcell_ports']['make-a']
    # Source-valid but physically distinct dropoff is not the same shared resource.
    from industrial_twin.universal_lab_evidence_v209 import digest
    port['dropoff_xy']=[port['pickup_xy'][0]+3.5,port['pickup_xy'][1]]
    port['review_sha256']=digest({k:v for k,v in port.items() if k!='review_sha256'})
    validate(bad)
    with pytest.raises(ValueError,match='3 m'):
        preview(bad,'make-a',NOTE216)
