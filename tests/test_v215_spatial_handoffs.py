"""v2.15: plan-only spatial loading serialization, never hardware safety control."""
from copy import deepcopy
import pytest
from industrial_twin.universal_project import validate,simulate,schema,blank
from industrial_twin.universal_handoffs_v214 import preview as hpreview,apply as happly,delete as hdelete
from industrial_twin.universal_ports_v215 import preview,apply,delete
from industrial_twin.universal_assets import pack,unpack
from industrial_twin.universal_release import release,verify_release

NOTE='Synthetic staging coordinates and load windows; not measured or safety qualified.'

def two_stations():
    p=blank();p.update(name='v2.15 two-station loading stress case',days=1,detail_playback=True,traceability=True)
    p['plants']=[dict(id='hall',name='Shared dock hall',workers=2,shift_hours=24,width=40,depth=30)]
    p['materials']=[dict(id=x,name=x) for x in ('raw','product')]
    p['buffers']=[dict(id='raw',plant='hall',material='raw',capacity=250,initial=220),dict(id='product',plant='hall',material='product',capacity=250,initial=0)]
    for sid,x in [('make-a',5),('make-b',7)]:
        p['stations'].append(dict(schema()['defaults']['stations'],id=sid,plant='hall',x=x,z=5,positions=1,minutes=5,continuous=True,
                            inputs={'raw':1},output='product',workers=1,kw=0))
    p['demand']=[dict(id='demand',buffer='product',daily=220)]
    validate(p)
    for sid in ('make-a','make-b'):
        p=happly(p,hpreview(p,sid,'manual',8,1,NOTE)['candidate'])
    return p

def add_port(p,sid,shared):
    st=next(st for st in p['stations'] if st['id']==sid)
    cx=st['x']+st['width']/2-20;cz=st['z']+st['depth']/2-15
    return apply(p,preview(p,sid,[cx,cz],[cx,cz],shared,NOTE)['candidate'])

def test_shared_staging_serializes_load_and_affects_throughput():
    p=two_stations();baseline=simulate(p)
    q=add_port(add_port(p,'make-a','shared-D01'),'make-b','shared-D01')
    r=simulate(q)
    assert r['summary']['delivered']<baseline['summary']['delivered']
    assert r['summary']['audit_errors']==0 and r['genealogy']['summary']['audit_errors']==0
    assert all(row['error']==0 for row in r['ledger'])
    claims=[e for e in r['events'] if e['kind']=='spatial_pickup_claim']
    assert len(claims)>3
    for a,b in zip(claims,claims[1:]):assert b['t']>=a['release_t']
    assert any(s.get('staging_busy_idle_min',0)>0 for s in r['stations'])
    assert len(r['spatial_handoffs'])==1 and r['spatial_handoffs'][0]['reservations']==len(claims)
    assert any(e['kind']=='spatial_dropoff_declaration' for e in r['events'])
    assert verify_release(release(q,'v215-1',NOTE))==q
    assert unpack(pack(q))==q
    assert delete(delete(q,'make-a'),'make-b')==p


def test_separate_staging_preserves_same_des_results():
    p=two_stations();base=simulate(p)
    q=add_port(add_port(p,'make-a','a'),'make-b','b')
    r=simulate(q)
    assert r['summary']==base['summary']
    assert r['ledger']==base['ledger']
    assert not any(s.get('staging_busy_idle_min',0) for s in r['stations'])


def test_absent_ports_preserves_v214_exactly():
    p=two_stations();q=deepcopy(p);q['workcell_ports']={}
    a=simulate(p);b=simulate(q)
    for key in ('summary','events','ledger','genealogy','stations'):
        assert a[key]==b[key]


def test_rejects_invalid_points_stale_geometry_and_shared_id_mismatch():
    p=two_stations()
    for xy in ([99,0],[float('nan'),0],[0,0],['2',0]):
        with pytest.raises(ValueError,match='pickup and dropoff|4 m'):preview(p,'make-a',xy,[-14,-9],'same',NOTE)
    q=add_port(p,'make-a','shared-D01')
    with pytest.raises(ValueError,match='3 m'):
        preview(q,'make-b',[-12,-5],[-12,-5],'shared-D01',NOTE)
    q['plants'][0]['width']+=1
    with pytest.raises(ValueError,match='geometry changed'):validate(q)


def test_cascaded_removal_and_unchanged_review():
    p=two_stations();q=add_port(p,'make-a','shared')
    assert 'workcell_ports' not in hdelete(q,'make-a')
    with pytest.raises(ValueError,match='handoff'):preview(hdelete(two_stations(),'make-a'),'make-a',[-14,-9],[-14,-9],'x',NOTE)
    cand=preview(q,'make-a',[-14,-9],[-14,-9],'another',NOTE)['candidate']
    cand['pickup_xy'][0]+=.01
    with pytest.raises(ValueError,match='checksum'):apply(q,cand)
