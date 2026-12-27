"""v2.10 layout review: no hidden DES effects; reviewable and reversible advisories."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import validate, simulate
from industrial_twin.universal_layout_v210 import (audit, policy_validate, route_candidate,
                                                     geometry_stamp, DEFAULT, service_rect)
from industrial_twin.universal_assets import pack, unpack
from industrial_twin.universal_release import release, verify_release


def policy():
    return deepcopy(DEFAULT)


def test_default_and_review_policy_are_optional_and_production_invariant():
    p=fixture();baseline=simulate(p);orig=deepcopy(p)
    r=audit(p,'hall');assert r['boxes_checked']==2
    assert p==orig
    q=deepcopy(p);q['layout_policies']={'hall':policy()};validate(q)
    x=simulate(q)
    assert x['events']==baseline['events']
    assert x['summary']==baseline['summary']
    assert x['ledger']==baseline['ledger']
    assert x['genealogy']==baseline['genealogy']
    assert unpack(pack(q))==q
    assert verify_release(release(q,'LAY-01','preview'))==q


def test_policy_rejects_invalid_units_unknown_fields_and_bad_asset():
    p=fixture()
    for field,val in [('pedestrian_m',-1),('vehicle_m',float('nan')),('service_m','1.0'),('wall_m',50)]:
        q=policy();q[field]=val
        with pytest.raises(ValueError,match='Layout review'):policy_validate(p,'hall',q)
    q=policy();q['unknown']=42
    with pytest.raises(ValueError,match='invalid policy fields'):policy_validate(p,'hall',q)
    q=policy();q['zones']={'unknown':{'side':'north','depth_m':1}}
    with pytest.raises(ValueError,match='mapped asset'):policy_validate(p,'hall',q)
    q=policy();q['zones']={'machine-a':{'side':'up','depth_m':1}}
    with pytest.raises(ValueError,match='world-axis side'):policy_validate(p,'hall',q)
    q=policy();q['zones']={'machine-a':{'side':'west','depth_m':1}}
    p['layout_policies']={'hall':q};validate(p)


def test_service_rectangles_are_audited_against_geometry():
    p=fixture();q=policy();q['zones']={'machine-a':{'side':'west','depth_m':1},
                                        'machine-b':{'side':'east','depth_m':1}}
    clean=audit(p,'hall',q)
    assert len(clean['zones'])==2
    assert all(z['status']=='clear_within_declared_static_boxes' for z in clean['zones'])
    q['zones']['machine-a']={'side':'east','depth_m':10}
    with pytest.raises(ValueError,match='0.1–8 m'):audit(p,'hall',q)
    q['zones']['machine-a']={'side':'east','depth_m':8}
    p['geometry']['hall']['assets'][1]['x']=4  # Make a 7 m static envelope gap.
    bad=audit(p,'hall',q)
    assert bad['score']['conflicts']>=1
    assert 'machine-b' in bad['zones'][0]['obstacles']
    assert service_rect({'x':2,'z':3,'width':4,'depth':2},'south',1)=={'x':2,'z':5,'width':4,'depth':1}


def test_two_equipment_overlap_and_tight_passage_advisories():
    p=fixture();q=policy();q['pedestrian_m']=3
    tight=audit(p,'hall',q)
    assert tight['score']['conflicts']==0
    p['geometry']['hall']['assets'][1]['x']=-2.5
    overlap=audit(p,'hall',q)
    # Distance .5 m between A's right edge and B's left edge.
    assert any(r['kind'].startswith('potential passage') for r in overlap['advisories'])
    p['geometry']['hall']['assets'][1]['x']=-4
    crossing=audit(p,'hall',q)
    assert any(r['kind']=='bounding overlap' for r in crossing['advisories'])


def test_route_candidate_is_reversible_and_does_not_change_carrier_schedule():
    p=fixture();base=simulate(p)
    route=route_candidate(p,'hall','pedestrian',[-8,-8],[8,8],.9,1.0)
    assert route['distance_m']>0 and route['review_state']=='candidate_only'
    binding={key:route[key] for key in ['plant','kind','waypoints','width_m','grid_m','source_geometry_sha256']}
    binding.update(id='walk-01',review_state='user_reviewed_layout_only')
    q=deepcopy(p);q['layout_paths']=[binding]
    validate(q)
    assert audit(q,'hall')['paths']==[{'id':'walk-01','kind':'pedestrian','stale':False}]
    after=simulate(q)
    for k in ['summary','events','ledger','genealogy']:
        assert after[k]==base[k]
    assert unpack(pack(q))==q
    assert verify_release(release(q,'LAY-01','corridor accepted'))==q
    del q['layout_paths'];assert q==p


def test_stale_corridor_when_moving_a_machine_without_breaking_project():
    p=fixture();candidate=route_candidate(p,'hall','pedestrian',[-8,-8],[8,8],.9,1)
    p['layout_paths']=[{**{k:candidate[k] for k in ['plant','kind','waypoints','width_m','grid_m','source_geometry_sha256']},'id':'walk-A','review_state':'user_reviewed_layout_only'}]
    first=geometry_stamp(p,'hall')
    q=deepcopy(p);q['geometry']['hall']['assets'][0]['x']=-6
    # Geometry proxy and operation must be synchronized, as in a reviewed move.
    q['stations'][0]['x']-=1
    validate(q)
    assert geometry_stamp(q,'hall')!=first
    assert audit(q,'hall')['paths'][0]['stale'] is True


def test_invalid_saved_corridor_and_cross_plant_references_are_rejected():
    p=fixture();path=route_candidate(p,'hall','pedestrian',[-8,-8],[8,8],.9,1)
    valid={**{k:path[k] for k in ['plant','kind','waypoints','width_m','grid_m','source_geometry_sha256']},'id':'walk-01','review_state':'user_reviewed_layout_only'}
    for k,v in [('kind','autopilot'),('source_geometry_sha256','bad'),('review_state','certified'),('width_m',-3),('plant','another')]:
        q=deepcopy(p);q['layout_paths']=[{**valid,k:v}]
        with pytest.raises(ValueError,match='Layout review'):validate(q)
    q=deepcopy(p);q['layout_paths']=[valid,{**valid}]
    with pytest.raises(ValueError,match='duplicate'):validate(q)
    q=deepcopy(p);q['layout_paths']=[{**valid,'waypoints':[[0,0],[123,0]]}]
    with pytest.raises(ValueError,match='path points'):validate(q)


def test_route_planner_rejects_obstructed_start_and_non_finite_inputs():
    p=fixture()
    with pytest.raises(ValueError,match='blocked'):route_candidate(p,'hall','pedestrian',[-5,0],[8,8],.9,1)
    with pytest.raises(ValueError,match='invalid route'):route_candidate(p,'hall','forklift',[-8,-8],[8,8],float('nan'),1)
    with pytest.raises(ValueError,match='invalid route'):route_candidate(p,'hall','forklift',[-8,-8],[8,8],.9,0)


def test_editable_classic_uav_pulseforge_all_support_same_optional_layout_contract():
    root=Path(__file__).parents[1]/'src/industrial_twin/static'
    for f in ['universal_pulseforge_handling.json','universal_classic_layout.json','universal_survey_layout.json']:
        project=unpack(json.loads((root/f).read_text()))
        validate(project)
        plant=project['plants'][0]['id']
        result=audit(project,plant)
        assert result['plant']==plant and result['boxes_checked']>=1
        q=deepcopy(project);q['layout_policies']={plant:policy()}
        validate(q)
        assert unpack(pack(q))==q


def test_reviewed_worker_visual_uses_named_qualified_assignment_without_des_side_effect():
    p=fixture();p['worker_rosters']={'hall':[{'id':'W01','role':'operator','skills':['make']}]}
    baseline=simulate(p)
    route=route_candidate(p,'hall','pedestrian',[-8,-8],[8,8],.9,1)
    q=deepcopy(p)
    q['layout_paths']=[{**{k:route[k] for k in ('plant','kind','waypoints','width_m','grid_m','source_geometry_sha256')},
                       'id':'walk-task','review_state':'user_reviewed_layout_only'}]
    q['worker_walk_visuals']={'W01':{'plant':'hall','station':'make','path_id':'walk-task','duration_min':1}}
    validate(q)
    test=simulate(q)
    assert test['summary']==baseline['summary']
    assert test['events']==baseline['events']
    assert test['ledger']==baseline['ledger']
    assert test['genealogy']==baseline['genealogy']
    assert unpack(pack(q))==q
    assert verify_release(release(q,'LAY2','worker motion'))==q


def test_worker_visual_refuses_missing_roster_skill_and_unreviewed_paths():
    p=fixture();route=route_candidate(p,'hall','pedestrian',[-8,-8],[8,8],.9,1)
    p['layout_paths']=[{**{k:route[k] for k in ('plant','kind','waypoints','width_m','grid_m','source_geometry_sha256')},
                       'id':'walk-task','review_state':'user_reviewed_layout_only'}]
    p['worker_walk_visuals']={'W01':{'plant':'hall','station':'make','path_id':'walk-task','duration_min':1}}
    with pytest.raises(ValueError,match='named roster'):validate(p)
    p['worker_rosters']={'hall':[{'id':'W01','role':'operator','skills':['make']}]}
    validate(p)
    p['worker_walk_visuals']['W01']['station']='invalid'
    with pytest.raises(ValueError,match='qualified'):validate(p)
    p['worker_walk_visuals']['W01']['station']='make'
    p['worker_walk_visuals']['W01']['duration_min']=61
    with pytest.raises(ValueError,match='fit within'):validate(p)
    p['worker_walk_visuals']['W01']['duration_min']=1
    p['layout_paths'][0]['kind']='forklift'
    with pytest.raises(ValueError,match='pedestrian'):validate(p)
