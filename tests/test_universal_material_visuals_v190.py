from copy import deepcopy
import pytest
from test_universal_project import example
from industrial_twin.universal_project import simulate,validate
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release
from industrial_twin.universal_material_visuals import model_ids

def test_visual_assignments_are_portable_and_nonphysical():
    p=example();p.update(traceability=True,detail_playback=True);base=simulate(p);p['material_visuals']={'rawtile':{'model':sorted(model_ids())[0],'scale':.1}};r=simulate(p)
    assert r['project_hash']!=base['project_hash'];assert {k:v for k,v in r.items() if k!='project_hash'}=={k:v for k,v in base.items() if k!='project_hash'}
    assert unpack(pack(p))==p;assert verify_release(unpack(pack(release(p,'v190','visual'))))==p

@pytest.mark.parametrize('mid,entry',[('missing',{'model':'classic_complete','scale':1}),('tile',{'model':'missing','scale':1}),('tile',{'model':'classic_complete','scale':0}),('tile',{'model':'classic_complete','scale':True}),('tile',{'model':'classic_complete','scale':float('nan')}),('tile',{'model':'classic_complete','scale':11}),('tile',{'model':'classic_complete','scale':1,'extra':0})])
def test_reject_invalid_visual_assignments(mid,entry):
    p=example();p['material_visuals']={mid:entry}
    with pytest.raises(ValueError,match='visual'):validate(p)

def test_custom_obj_mapping_pack_dedup_and_release():
    p=example();a={'id':'mesh','name':'Wedge','type':'custom_mesh','x':0,'z':0,'yaw':0,'params':{'width':1,'height':1,'depth':1},'mesh':{'vertices':[[0,0,0],[1,0,0],[0,1,1]],'triangles':[[0,1,2]]}}
    p['material_visuals']={mid:{'model':'custom','scale':.5,'asset':deepcopy(a)} for mid in ('tile','rawtile')};validate(p);packed=pack(p);assert len(packed['meshes'])==1;assert unpack(packed)==p;assert verify_release(unpack(pack(release(p,'v190','custom'))))==p
    p['material_visuals']['tile']['asset']['mesh']['triangles']=[[0,1,9]]
    with pytest.raises(ValueError,match='triangle'):validate(p)
