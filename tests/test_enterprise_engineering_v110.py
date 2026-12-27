from industrial_twin import multiplant_v065 as car, uav_network_v068 as survey
from industrial_twin.enterprise_v100 import build
import pytest
@pytest.mark.parametrize('n',[car,survey])
def test_evidence(n):
    c=n.validate(); c['days']=2
    r=n.simulate(c);e=build(r,n);a=e['engineering110']
    assert a['fingerprint']==r['fingerprint']
    assert a['revision_hash']==e['plm']['revision']['sha256']
    assert all(x['errors']==0 for x in a['checks'])
    assert len(a['parts'])==len(e['plm']['revision']['definition']['items'])
    assert len(a['assets'])>10
    assert all('unverified' in x['supplier_status'] for x in a['procurement'])
    assert all(x['state']=='Open' for x in a['gaps'])
    assert all(x['status'].startswith('Display proxy') for x in a['assets'])
    assert len(a['positions'])==sum(x['machines'] for x in n.STAGES.values())
