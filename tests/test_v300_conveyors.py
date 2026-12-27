import copy
import pytest
from industrial_twin.universal_project import blank,validate,simulate


def scenario(with_conveyor=True, speed=2, capacity=1, days=1):
    p=blank();p.update(name='ForgeTwin 3.0 conveyor demonstration',days=days,seed=42,
                      traceability=True,detail_playback=True)
    p['plants']=[dict(id='P',name='Conveyor test hall',workers=4,shift_hours=24,width=30,depth=20)]
    p['materials']=[dict(id='raw',name='Feedstock'),dict(id='part',name='Part'),dict(id='final',name='Finished unit')]
    p['buffers']=[dict(id=i,plant='P',material=m,capacity=500,initial=n) for i,m,n in
                  [('input','raw',400),('upstream','part',0),('downstream','part',0),('output','final',0)]]
    p['stations']=[dict(id=i,name=i,plant='P',kind='assembly',inputs=inp,output=out,
                        minutes=mins,positions=1,workers=1,kw=1.,continuous=True,
                        reject_pct=0.,reject_to='',x=x,z=2,width=3,depth=3,height=2)
                   for i,inp,out,mins,x in [('A',{'input':1},'upstream',5,2),
                                            ('B',{'downstream' if with_conveyor else 'upstream':1},'output',5,12)]]
    p['demand']=[dict(id='D',buffer='output',daily=400)]
    if with_conveyor:
        p['conveyor_lines']=[dict(id='BELT_A_B',plant='P',source='upstream',destination='downstream',
                        waypoints=[[-10,-4],[-2,-4],[2,-4]],speed_m_min=speed,
                        load_min=1,unload_min=1,capacity_units=capacity,batch_units=1,
                        interval_min=1,assumption='Educational belt speed, batch and duration assumptions only.')]
    return p


def test_conveyor_delays_stock_and_downstream_production():
    baseline=simulate(scenario(False))
    result=simulate(scenario())
    assert result['summary']['delivered'] < baseline['summary']['delivered']
    assert result['summary']['audit_errors']==0
    assert result['genealogy']['summary']['audit_errors']==0
    assert result['conveyor_lines'][0]['departed']>0
    assert result['conveyor_lines'][0]['blocked_reviews']>0
    departures=[e for e in result['events'] if e['kind']=='conveyor_departure']
    arrivals=[e for e in result['events'] if e['kind']=='conveyor_arrival']
    assert departures and arrivals
    first=departures[0]
    assert min(e['t'] for e in arrivals)>=first['arrival']
    assert first['arrival']>first['t']
    assert result['genealogy']['transfers'][0]['route']=='conveyor:BELT_A_B'
    assert result['genealogy']['summary']['transfer_records'] >= len(departures)


def test_conveyor_capacity_and_horizon_preserve_ledger():
    p=scenario(capacity=2,days=1)
    p['conveyor_lines'][0]['speed_m_min']=.1
    out=simulate(p)
    assert out['summary']['audit_errors']==0
    assert out['genealogy']['summary']['audit_errors']==0
    assert out['conveyor_lines'][0]['in_transit_units']<=2
    assert out['summary']['in_transit']>=out['conveyor_lines'][0]['in_transit_units']
    assert any(x['reserved'] for x in out['ledger'] if x['buffer']=='downstream') or out['conveyor_lines'][0]['in_transit_units']==0


@pytest.mark.parametrize('patch',[
    {'source':'missing'}, {'destination':'upstream'}, {'speed_m_min':0},
    {'batch_units':2}, {'waypoints':[[100,0],[101,0]]},
    {'assumption':'short'}, {'capacity_units':0},
])
def test_invalid_conveyor_rejected(patch):
    p=scenario();p['conveyor_lines'][0].update(patch)
    with pytest.raises(ValueError,match='Conveyor'):
        validate(p)


def test_legacy_projects_do_not_gain_conveyor_events():
    p=scenario(False);o=simulate(p)
    assert 'conveyor_lines' not in o
    assert not any('conveyor' in e['kind'] for e in o['events'])
