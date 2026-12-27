"""Reviewed v2.13 source-bound visual evidence, never controller or DES timing."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release, verify_release
from industrial_twin.universal_lab_evidence_v209 import prepare, apply as lab_apply, delete as lab_delete
from industrial_twin.universal_workcell_motion_v213 import preview, apply, delete
from industrial_twin.robot_studio_v028 import demo, preview as robot_preview
from industrial_twin.cam_v013 import run_cam, SAMPLE_CAM


def robot_report():
    return {'station':demo(),'preview':robot_preview(demo()),
            'source':'ForgeTwin v0.30 sampled robotics planning, no controller output'}


def linked_robot():
    p=fixture()
    rec=prepare(p,'make',0,'robot.json',robot_report(),'R01')['candidate']
    return lab_apply(p,rec,True)


def linked_cnc():
    p=fixture();p['stations'][0]['kind']='cnc';cam=run_cam(SAMPLE_CAM)
    rec=prepare(p,'make',0,'cam.json',cam,'CAM-R1',program_id='PR1',machine_id='VMC1',fixture_id='FIX1')['candidate']
    return lab_apply(p,rec,True),cam


def test_robot_source_bound_educational_fk_and_persistence():
    p=linked_robot();r=preview(p,'make')
    assert r['candidate']['kind']=='robot'
    assert r['candidate']['payload']['max_tcp_residual_mm'] < 1
    q=apply(p,r['candidate']);validate(q)
    assert unpack(pack(q)) == q
    assert verify_release(release(q,'V213-1','reviewed visual articulation')) == q
    assert delete(q,'make') == p
    base=simulate(p);extra=simulate(q)
    assert base['summary']==extra['summary']
    assert base['events']==extra['events']
    assert base['ledger']==extra['ledger']
    assert base['genealogy']==extra['genealogy']
    assert extra['workcell_motion'][0]['kind']=='robot'


def test_source_mismatch_and_motion_tampering_refused():
    p,cam=linked_cnc();altered=deepcopy(cam)
    altered['toolpath'][0]['to_mm'][0] += .001
    with pytest.raises(ValueError,match='fingerprint'):
        preview(p,'make',altered)
    q=apply(p,preview(p,'make',cam)['candidate'])
    t=deepcopy(q);t['workcell_motion']['make']['payload']['moves'][0][2]+=1
    with pytest.raises(ValueError,match='checksum'):validate(t)
    t=deepcopy(q);t['workcell_motion']['make']['source_sha256']='f'*64
    with pytest.raises(ValueError,match='stale/mismatched'):validate(t)


def test_cam_feed_based_motion_and_non_motion_time():
    p,cam=linked_cnc();candidate=preview(p,'make',cam)['candidate']
    pay=candidate['payload'];assert pay['moves'] and pay['motion_s']>0 and pay['non_motion_s']>0
    assert pay['frame']=='illustrative_asset_center_not_machine_zero_or_G54'
    assert pay['moves'][0][8] in ('G0','G1')
    assert abs(pay['motion_s']+pay['non_motion_s']-p['lab_evidence']['make']['duration_s'])<.02
    q=apply(p,candidate);validate(q)
    a=simulate(p);b=simulate(q)
    for key in ('summary','events','ledger','genealogy','stations','machine_slots'):
        assert a.get(key)==b.get(key)
    assert unpack(pack(q))==q


def test_unsupported_robot_base_rotation_rejected():
    p=linked_robot();q=deepcopy(p)
    source=q['lab_evidence']['make'];source['payload']['samples'][1][1]+=.15
    from industrial_twin.universal_lab_evidence_v209 import digest
    raw=dict(source);raw.pop('evidence_sha256');source['evidence_sha256']=digest(raw)
    validate(q)
    with pytest.raises(ValueError,match='constant-translation'):preview(q,'make')


def test_old_binding_can_be_replaced_or_removed_safely():
    p=linked_robot();q=apply(p,preview(p,'make')['candidate'])
    assert 'workcell_motion' in q
    removed=lab_delete(q,'make');assert 'lab_evidence' not in removed and 'workcell_motion' not in removed
    rec=prepare(q,'make',0,'robot.json',robot_report(),'R02')['candidate']
    r=lab_apply(q,rec,True)
    assert 'workcell_motion' not in r
    assert r['lab_evidence']['make']['revision']=='R02'
    validate(r)


def test_bad_cam_path_discontinuity_is_rejected_even_if_source_sha_matches():
    p,cam=linked_cnc();r=preview(p,'make',cam)['candidate']
    q=apply(p,r);tampered=deepcopy(q)
    tampered['workcell_motion']['make']['payload']['moves'][1][2]+=.1
    from industrial_twin.universal_lab_evidence_v209 import digest
    row=tampered['workcell_motion']['make'];row['review_sha256']=digest({k:v for k,v in row.items() if k!='review_sha256'})
    with pytest.raises(ValueError,match='discontinuity'):validate(tampered)


def test_all_three_carried_forward_networks_support_reviewed_motion():
    from industrial_twin.live_solvers import solve_cam_toolpath
    from industrial_twin.universal_lab_evidence_v209 import prepare as prep_lab, apply as apply_lab
    root=Path(__file__).parents[1]
    examples=[('PulseForge_v217_Inspection_Release.json','qc_N'),
              ('SurveyUAV_v217_Assembly_Release.json','C40'),
              ('Classic1600_v217_CNC_Release.json','E10')]
    for file,station in examples:
        p=unpack(json.loads((root/'examples/workcells'/file).read_text()))
        validate(p)
        kind=p['lab_evidence'][station]['kind']
        if kind=='robot':
            p_clean=deepcopy(p);p_clean.pop('workcell_motion',None)
            for k in ('workcell_handoffs','workcell_ports','workcell_coordination','workcell_sequences'):
                if isinstance(p_clean.get(k),dict): p_clean[k].pop(station,None)
            c=preview(p_clean,station,None)['candidate']
            q=apply(p_clean,c);validate(q)
            assert q['lab_evidence']==p['lab_evidence']
            assert unpack(pack(q))==q
        else:
            live_cam=solve_cam_toolpath(stock_mm=[180,120,20])
            p_clean=deepcopy(p);p_clean.pop('workcell_motion',None);p_clean.pop('lab_evidence',None)
            for k in ('workcell_handoffs','workcell_ports','workcell_coordination','workcell_sequences'):
                if isinstance(p_clean.get(k),dict): p_clean[k].pop(station,None)
            rev=prep_lab(p_clean,station,0,'live_cam_report.json',live_cam,'LIVE-CAM-R01',program_id='LIVE-CAM',machine_id='VF2-REF',fixture_id='FIX-01')
            p_lab=apply_lab(p_clean,rev['candidate'],acknowledge_mismatch=True)
            c=preview(p_lab,station,live_cam)['candidate']
            q=apply(p_lab,c);validate(q)
            assert unpack(pack(q))==q
