import json
from copy import deepcopy
from pathlib import Path
import pytest
from industrial_twin.universal_assets import pack,unpack,FORMAT
from industrial_twin.universal_geometry import capture
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_release import release,verify_release
from test_universal_project import example


def fixture(n=4,second=0):
    p=example();cat=json.loads((Path(__file__).resolve().parents[1]/'src/industrial_twin/static/universal_mesh_catalog_v142.json').read_text())['press_brake_reference']
    for pid,count in [('mix',n),('finish',second)]:
        if not count:continue
        next(x for x in p['plants'] if x['id']==pid).update(width=200,depth=200)
        assets=[dict(id=f'press{i}',name=f'Press {i}',type='custom_mesh',x=-90+12*(i%16),z=-90+12*(i//16),yaw=0,params={k:cat[k] for k in ('width','height','depth')},mesh=cat['mesh']) for i in range(count)]
        p=capture(p,pid,assets,{})
    return p


def test_dedup_cross_plant_and_exact_roundtrip():
    p=fixture(100,100);q=pack(p);assert q['format']==FORMAT;assert len(q['meshes'])==1
    assert len(json.dumps(q,separators=(',',':')))<1_000_000
    r=unpack(json.loads(json.dumps(q)));assert r==p;validate(r)
    assert r['geometry']['mix']['assets'][0]['mesh'] is r['geometry']['finish']['assets'][0]['mesh']
    assert simulate(p)['summary']==simulate(r)['summary']


def test_release_roundtrip_and_tamper():
    p=fixture();r=release(p,'A','fixture');q=pack(r);assert verify_release(unpack(json.loads(json.dumps(q))))==p
    q=deepcopy(q);q['meshes'][0]['vertices'][0][0]=.123456
    with pytest.raises(ValueError,match='checksum'):verify_release(unpack(q))


def test_capture_request_combines_library():
    p=fixture(1);request={'project':p,'assets':p['geometry']['mix']['assets'],'plant':'mix','bindings':{}}
    q=pack(request);assert len(q['meshes'])==1;assert unpack(q)==request


@pytest.mark.parametrize('ref',[-1,True,1,0.5,'0',None])
def test_invalid_refs(ref):
    q=pack(fixture());q['payload']['geometry']['mix']['assets'][0]['mesh_ref']=ref
    with pytest.raises(ValueError,match='reference'):unpack(q)


def test_unused_and_mixed_refs_rejected():
    q=pack(fixture());q['meshes'].append(q['meshes'][0]);
    with pytest.raises(ValueError,match='Unused'):unpack(q)
    q=pack(fixture());q['payload']['geometry']['mix']['assets'][0]['mesh']=q['meshes'][0]
    with pytest.raises(ValueError,match='reference'):unpack(q)


def test_expansion_budget(monkeypatch):
    import industrial_twin.universal_assets as assets
    q=pack(fixture());monkeypatch.setattr(assets,'EXPANDED_MESH_LIMIT',100)
    with pytest.raises(ValueError,match='budget'):unpack(q)


def test_legacy_and_nonrepeated_formats_preserved():
    for p in (example(),fixture(1)):
        assert pack(p)==p and unpack(p)==p


def test_distinct_meshes_and_instance_metadata():
    p=fixture();a=p['geometry']['mix']['assets'];a[1]['mesh']=deepcopy(a[1]['mesh']);a[1]['mesh']['vertices'][0][0]=.123456;a[2]['yaw']=90
    q=pack(p);assert len(q['meshes'])==2;assert unpack(q)==p
