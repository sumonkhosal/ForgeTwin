from test_universal_project import example
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import simulate


def test_history_is_opt_in_and_does_not_change_results():
    p=example();base=simulate(p);p.update(traceability=True,detail_playback=True)
    r=simulate(p);g=r['genealogy'];h=g['job_history'];assert r['summary']==base['summary'];assert len(h)==r['summary']['work_orders']==20
    for lot in g['lots']:
        if lot.get('job'):
            j=h[lot['job']];assert j['start']<j['completed']==j['settled']==lot['t'];assert j['output_lot']==lot['lot']
    p.pop('detail_playback');assert 'job_history' not in simulate(p)['genealogy']


def test_deferred_local_handling_retains_real_times_and_active_jobs():
    p=fixture();p['local_handling']={'hall':{'stations':['make'],'carriers':1,'minutes':60}}
    g=simulate(p)['genealogy'];h=g['job_history'];j=h[1];assert j['start']==0 and j['completed']==60 and j['carrier_departure']==60 and j['settled']==120
    assert g['lots'][j['output_lot']-1]['t']==120
    assert any('completed' in h[job] and 'settled' not in h[job] for job in g['active_jobs']);assert g['summary']['audit_errors']==0


def test_scrap_no_fabricated_output_and_transfers_keep_lot_id():
    p=example();p.update(detail_playback=True,traceability=True);p['stations'][1]['reject_pct']=100
    g=simulate(p)['genealogy'];assert len(g['scrap'])==10
    for e in g['scrap']:
        h=g['job_history'][e['job']];assert h['rejected'] and h['output_lot'] is None and h['settled']==e['t']
        for a in e['parents']:
            assert any(a['lot']==q['lot'] for move in g['transfers'] for q in move['parts'])


def test_history_is_independent_of_bounded_playback():
    p=fixture();p.update(days=22,playback_event_limit=20000);p['buffers'][0].update(initial=10000,capacity=10000);p['buffers'][1]['capacity']=10000;p['suppliers']=[dict(id='replenish',name='Replenish',buffer='raw',lead_min=1,review_min=60,reorder_point=5000,target=10000,cost_eur=1)];p['stations'][0]['minutes']=1;p['demand'][0]['daily']=1000
    r=simulate(p);assert r['event_log_truncated'];assert len(r['genealogy']['job_history'])==r['summary']['work_orders'];assert r['genealogy']['summary']['audit_errors']==0
