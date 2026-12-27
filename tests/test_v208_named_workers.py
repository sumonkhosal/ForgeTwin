"""Optional skill-constrained, exclusive, named worker resources."""
from copy import deepcopy
import pytest
from test_universal_resources_v157 import fixture
from industrial_twin.universal_project import simulate,validate


def test_worker_ids_are_nonoverlapping_and_change_throughput():
    p=fixture();p['worker_rosters']={'hall':[{'id':'worker-1','role':'operator','skills':['make']}]}
    r=simulate(p)
    assert r['summary']['delivered']==24
    assigned=[x for x in r['events'] if x['kind']=='worker_assigned']
    released=[x for x in r['events'] if x['kind']=='worker_released']
    assert assigned and len(released)==len(assigned)
    assert all(x['worker_ids']==['worker-1'] for x in assigned+released)
    assert all(a['t']>=b['assignment_end'] for a,b in zip(assigned[1:],assigned[:-1]))
    assert r['worker_rosters'][0]['jobs_assigned']==24
    assert r['summary']['audit_errors']==0 and r['genealogy']['summary']['audit_errors']==0
    p['worker_rosters']['hall'].append({'id':'worker-2','role':'operator','skills':['make']})
    q=simulate(p);assert q['summary']['delivered']==48
    assert q['worker_rosters'][1]['jobs_assigned']==24


def test_unconfigured_rosters_do_not_change_legacy_labor():
    p=fixture();a=simulate(p);p['worker_rosters']={};b=simulate(p)
    assert a['summary']==b['summary'];assert a['events']==b['events']


def test_qualification_and_id_guards():
    p=fixture();p['worker_rosters']={'hall':[{'id':'W1','role':'operator','skills':['missing']}]}
    with pytest.raises(ValueError,match='qualified'):validate(p)
    p['worker_rosters']['hall'][0]['skills']=['make'];validate(p)
    p['worker_rosters']['hall'].append(deepcopy(p['worker_rosters']['hall'][0]))
    with pytest.raises(ValueError,match='duplicate'):validate(p)
