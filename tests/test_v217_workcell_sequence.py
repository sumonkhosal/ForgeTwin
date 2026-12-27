"""Review-bound virtual fixture/release policy; NO real safety interlocks."""
from collections import defaultdict
from copy import deepcopy
import pytest
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_sequence_v217 import preview, apply, delete
from industrial_twin.universal_coordination_v216 import delete as delete_coordination
from industrial_twin.universal_ports_v215 import delete as delete_port
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release
from test_v216_workcell_coordination import shared,lock

NOTE='Both virtual fixture and release checks are unverified planning durations, not sensors.'

def base():
    p=shared()
    return lock(lock(p,'make-a'),'make-b')

def configured():
    p=base()
    for sid in ('make-a','make-b'):
        p=apply(p,preview(p,sid,2,3,NOTE)['candidate'])
    return p


def test_actual_throughput_and_stock_after_virtual_release_gate():
    baseline=simulate(base());q=configured();r=simulate(q)
    assert baseline['summary']['delivered']==159
    assert r['summary']['delivered']==119
    assert r['summary']['audit_errors']==r['genealogy']['summary']['audit_errors']==0
    assert all(rec['error']==0 for rec in r['ledger'])
    assert len(r['workcell_sequences'])==2
    assert all(x['release_checks']>=x['jobs_completed']>0 for x in r['workcell_sequences'])
    assert all(x['custody_open']==x['active_jobs'] for x in r['workcell_sequences'])
    sequences=defaultdict(list)
    for e in r['events']:
        if e['kind']=='workcell_custody':
            sequences[e['job']].append((e['state'],e['t']))
            assert e['physical_transfer_verified'] is False
    for jid,rows in sequences.items():
        states=[x[0] for x in rows]
        assert states==['loading','fixture_pending','in_fixture_processing',
             'processed_pending_unload','unloading','pending_release','output_buffer'][:len(states)]
        if 'output_buffer' in states:
            assert states==['loading','fixture_pending','in_fixture_processing',
                'processed_pending_unload','unloading','pending_release','output_buffer']
            assert rows[-1][1]-rows[-2][1]==3
    finish={e['job']:e['t'] for e in r['events'] if e['kind']=='finish'}
    released={e['job']:e['t'] for e in r['events'] if e['kind']=='workcell_custody' and e['state']=='output_buffer'}
    assert released=={jid:t for jid,t in finish.items() if jid in released}


def test_backward_compatibility_and_source_cascade():
    b=base();baseline=simulate(b)
    empty=deepcopy(b);empty['workcell_sequences']={}
    assert simulate(empty)['events']==baseline['events']
    assert simulate(empty)['summary']==baseline['summary']
    q=configured()
    assert unpack(pack(q))==q
    assert verify_release(release(q,'v217-virtual',NOTE))==q
    r=delete(q,'make-a')
    assert 'make-a' not in r['workcell_sequences'] and 'make-b' in r['workcell_sequences']
    r=delete_coordination(q,'make-a')
    assert 'make-a' not in r.get('workcell_sequences',{})
    r=delete_port(q,'make-a')
    assert 'make-a' not in r.get('workcell_sequences',{})
    assert delete(delete(configured(),'make-a'),'make-b')==base()


def test_review_is_source_bound_and_rejects_invalid_assumptions():
    b=base()
    for fixture,release in ((0,3),(1,0),(121,1),(1,121),(2.0,3),(2,True)):
        with pytest.raises(ValueError):preview(b,'make-a',fixture,release,NOTE)
    with pytest.raises(ValueError):preview(shared(),'make-a',2,3,NOTE)
    cand=preview(b,'make-a',2,3,NOTE)['candidate']
    changed=deepcopy(cand);changed['release_check_min']=4
    with pytest.raises(ValueError,match='checksum'):apply(b,changed)
    q=apply(b,cand)
    tampered=deepcopy(q);tampered['workcell_coordination']['make-a']['review_sha256']='0'*64
    with pytest.raises(ValueError):validate(tampered)
    bad=deepcopy(q);bad['workcell_sequences']['make-a']['fixture_confirm_min']=80
    with pytest.raises(ValueError):validate(bad)


def test_processing_starts_after_declared_fixture_confirmation():
    r=simulate(configured());by_job=defaultdict(dict)
    for e in r['events']:
        if e['kind'] in ('workcell_load_start','workcell_process_start','workcell_fixture_confirm_start',
                        'workcell_unload_start','workcell_release_check_start','finish'):
            by_job[e['job']][e['kind']]=e['t']
    completed=[e for e in by_job.values() if 'finish' in e]
    assert completed
    for e in completed:
        assert e['workcell_fixture_confirm_start']-e['workcell_load_start']==8
        assert e['workcell_process_start']-e['workcell_fixture_confirm_start']==2
        assert e['finish']-e['workcell_release_check_start']==3


def test_carrier_custody_is_not_released_before_actual_arrival():
    q=configured()
    q['local_handling']={'hall':{'stations':['make-a'],'carriers':1,'minutes':12}}
    validate(q)
    r=simulate(q)
    assert r['summary']['audit_errors']==0 and r['genealogy']['summary']['audit_errors']==0
    events=defaultdict(list)
    for e in r['events']:
        if e['kind']=='workcell_custody':events[e['job']].append((e['state'],e['t']))
    routed=[x for x in events.values() if any(st=='carrier_in_transit' for st,_ in x)]
    assert routed
    for track in routed:
        states=[x[0] for x in track]
        assert states.index('pending_release') < states.index('carrier_pending') < states.index('carrier_in_transit')
        if 'output_buffer' in states:
            assert states.index('carrier_in_transit') < states.index('output_buffer')
            assert track[states.index('output_buffer')][1] >= track[states.index('carrier_in_transit')][1]+12
