"""v2.09 acceptance: source-bound preview, reversible attachments and DES neutrality."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release, verify_release
from industrial_twin.universal_lab_evidence_v209 import prepare, apply, delete
from industrial_twin.robot_studio_v028 import demo, preview
from industrial_twin.cam_v013 import run_cam, SAMPLE_CAM


def robot_export():
    return {'station': demo(), 'preview': preview(demo()),
            'source': 'ForgeTwin v0.30 sampled robotics planning, no controller output'}


def candidate(p=None):
    p = p or fixture()
    return prepare(p, 'make', 0, 'forgetwin_robot_studio_v030_planning_evidence.json', robot_export(), 'R01')['candidate']


def test_robot_real_studio_export_and_reversible_candidate():
    p=fixture();original=deepcopy(p)
    reply=prepare(p,'make',0,'robot-export.json',robot_export(),'R01')
    rec=reply['candidate'];assert rec['payload']['samples']
    assert rec['kind']=='robot' and rec['source_status']=='simulated_not_controller_validated'
    assert reply['timing']['matches'] is False
    with pytest.raises(ValueError,match='explicit review'):apply(p,rec)
    assert p==original
    bound=apply(p,rec,True);assert bound['lab_evidence']['make']==rec
    assert unpack(pack(bound))==bound
    assert verify_release(release(bound,'R01','source attached'))==bound
    assert delete(bound,'make')==p


def test_robot_evidence_does_not_change_material_flow_or_resource_usage():
    p=fixture();base=simulate(p)
    q=apply(p,candidate(p),True)
    outcome=simulate(q)
    assert outcome['summary']==base['summary']
    assert outcome['events']==base['events']
    assert outcome['ledger']==base['ledger']
    assert outcome['genealogy']==base['genealogy']
    assert outcome['project_hash']!=base['project_hash']
    assert outcome['lab_evidence'][0]['source_sha256']==q['lab_evidence']['make']['source_sha256']
    assert outcome['limits'][-1].startswith('Lab evidence') or any('Lab evidence' in s for s in outcome['limits'])


def test_robot_rejects_invalid_trajectory_incomplete_nonmonotonic_units_and_joint_bounds():
    p=fixture()
    changes=[('status',lambda r:r['preview'].update(status='INCOMPLETE')),
             ('hardware',lambda r:r['preview'].update(hardware_output=True)),
             ('time',lambda r:r['preview']['trajectory'][1].update(t_s=0)),
             ('tcp',lambda r:r['preview']['trajectory'][1].update(tcp_world_m=[0,0,999])),
             ('joint',lambda r:r['preview']['trajectory'][1].update(joints_rad=[300,0,0,0,0,0])),
             ('count',lambda r:r['preview'].update(samples=999))]
    for tag,change in changes:
        export=robot_export();change(export)
        with pytest.raises(ValueError,match='Lab evidence:'):
            prepare(p,'make',0,'robot-export.json',export,'R01')


def test_binding_rejects_source_tampering_wrong_slot_and_stale_duration():
    p=fixture();bound=apply(p,candidate(p),True)
    q=deepcopy(bound);q['lab_evidence']['make']['payload']['samples'][1][1]+=1
    with pytest.raises(ValueError,match='checksum'):validate(q)
    q=deepcopy(bound);q['lab_evidence']['make']['slot']=1
    with pytest.raises(ValueError,match='mapped machine slot|checksum'):validate(q)
    q=deepcopy(bound);q['stations'][0]['minutes']=61
    with pytest.raises(ValueError,match='station duration changed'):validate(q)
    # Important: an invalidated historical revision must still be removable.
    restored=delete(q,'make');validate(restored)
    assert 'lab_evidence' not in restored


def test_wrong_machine_mapping_and_missing_selection_rejected():
    p=fixture()
    with pytest.raises(ValueError,match='mapped machine slot'):
        prepare(p,'make',2,'export.json',robot_export(),'R01')
    q=deepcopy(p);del q['machine_slots']
    with pytest.raises(ValueError,match='mapped machine slot'):
        prepare(q,'make',0,'export.json',robot_export(),'R01')


def test_real_cam_generated_preview_requires_declared_identity():
    p=fixture();p['stations'][0]['kind']='cnc'; report=run_cam(SAMPLE_CAM)
    with pytest.raises(ValueError,match='program, machine and fixture'):
        prepare(p,'make',1,'cam-preview.json',report,'CAM-revA')
    r=prepare(p,'make',1,'cam-preview.json',report,'CAM-revA',
              program_id='OP-123',machine_id='VMC-01',fixture_id='G54-FIX-12')
    assert r['candidate']['kind']=='cnc'
    assert r['candidate']['payload']['source_status'].startswith('unverified CAM')
    b=apply(p,r['candidate'],True)
    assert b['lab_evidence']['make']['identity']['fixture_id']=='G54-FIX-12'
    assert simulate(b)['summary']==simulate(p)['summary']


def test_cnc_cannot_claim_hardware_validated():
    report=run_cam(SAMPLE_CAM);report['validated_for_machine']=True
    with pytest.raises(ValueError,match='unverified'):
        prepare(fixture(),'make',0,'cam-export.json',report,'A',
                program_id='P01',machine_id='M01',fixture_id='F01')


def test_reimport_preserves_previous_backup_and_revision_rollback():
    p=fixture();p['stations'][0]['kind']='cnc';a=candidate(p);old=apply(p,a,True)
    b=prepare(old,'make',1,'cam-export.json',run_cam(SAMPLE_CAM),'B',
              program_id='P1',machine_id='M1',fixture_id='F1')['candidate']
    new=apply(old,b,True)
    assert new['lab_evidence']['make']['kind']=='cnc'
    assert old['lab_evidence']['make']['kind']=='robot'
    assert p==delete(new,'make')
    assert new['lab_evidence']['make']['source_sha256']!=old['lab_evidence']['make']['source_sha256']


def test_all_three_network_project_formats_support_optional_link_without_special_cases():
    root=Path(__file__).parents[1]/'src/industrial_twin/static'
    for f in ['universal_pulseforge_handling.json','universal_classic.json','universal_survey.json']:
        p=json.loads((root/f).read_text())
        validate(p)
        # An unbound project remains legal with the new optional data contract.
        assert 'lab_evidence' not in p


def test_cam_semantic_guard_rejects_non_cnc_packaging_station():
    p=fixture(); report=run_cam(SAMPLE_CAM)
    with pytest.raises(ValueError,match='CNC-kind operation'):
        prepare(p,'make',0,'cam-export.json',report,'R1',program_id='P1',machine_id='M1',fixture_id='F1')


def test_cam_binding_invalidated_if_machining_station_reclassified():
    p=fixture();p['stations'][0]['kind']='cnc'
    cam=prepare(p,'make',0,'cam-export.json',run_cam(SAMPLE_CAM),'R1',
                program_id='P1',machine_id='M1',fixture_id='F1')['candidate']
    with_link=apply(p,cam,True)
    with_link['stations'][0]['kind']='bench'
    with pytest.raises(ValueError,match='CNC-kind operation'):validate(with_link)
    assert 'lab_evidence' not in delete(with_link,'make')


def test_three_editable_industries_can_bind_real_lab_source_without_changing_simulation():
    root=Path(__file__).parents[1]/'src/industrial_twin/static'
    from industrial_twin.universal_assets import unpack
    for f,station in [('universal_pulseforge_handling.json','qc_N'),
                      ('universal_classic_layout.json','E10'),
                      ('universal_survey_layout.json','C40')]:
        p=unpack(json.loads((root/f).read_text()))
        report=run_cam(SAMPLE_CAM) if station=='E10' else robot_export()
        kws=dict(program_id='P1',machine_id='M1',fixture_id='F1') if station=='E10' else {}
        cand=prepare(p,station,0,'native-sample.json',report,'R01',**kws)['candidate']
        q=apply(p,cand,True)
        assert simulate(q)['summary']==simulate(p)['summary']
        assert unpack(pack(q))==q
