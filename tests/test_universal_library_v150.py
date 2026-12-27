from copy import deepcopy
from industrial_twin.storage import EventStore
from industrial_twin.universal_library import EquipmentLibrary
from test_universal_spatial_v150 import spatial_fixture
import pytest

def test_library_deduplicates_transform_and_persists(tmp_path):
    path=tmp_path/'library.sqlite';st=EventStore(path);lib=EquipmentLibrary(st);asset=spatial_fixture()['geometry']['mix']['assets'][0];a=lib.save(asset);b=deepcopy(asset);b.update(x=12,z=-5,yaw=90,id='other');assert lib.save(b)==a;assert len(lib.list())==1;st.db.close()
    st=EventStore(path);lib=EquipmentLibrary(st);assert lib.get(a['id'])['params']==asset['params'];assert lib.get(a['id'])['x']==0;lib.remove(a['id']);assert not lib.list();st.db.close()

def test_library_rejects_invalid_geometry():
    st=EventStore(':memory:');lib=EquipmentLibrary(st);a=spatial_fixture()['geometry']['mix']['assets'][0];a['params']['width']=-1
    with pytest.raises(ValueError):lib.save(a)
    assert lib.list()==[];st.db.close()

def test_legacy_mesh_catalog():
    import json,hashlib
    from pathlib import Path
    from industrial_twin.universal_geometry import validate_assets
    root=Path(__file__).resolve().parents[1]/'src/industrial_twin/static';rows=json.loads((root/'universal_mesh_catalog_v150.json').read_text());assert len(rows)==23
    for k,r in rows.items():
        assert r['source_sha256']==hashlib.sha256((root/r['source']).read_bytes()).hexdigest()
        validate_assets([dict(id=k,type='custom_mesh',name=r['name'],x=0,z=0,yaw=0,params={key:r[key] for key in ['width','height','depth']},mesh=r['mesh'])],500,500)
