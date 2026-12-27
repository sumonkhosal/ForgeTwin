"""Read-only resource diagnostics and bounded fictional automotive capacity studies."""
from copy import deepcopy
import hashlib
import json
import math

REASONS = ('busy', 'shift', 'outage', 'labor', 'release_wait', 'starved', 'blocked', 'ready')


def resource_report(report, network):
    """Partition calendar machine-minutes using the event engine's first wait reason.

    Reasons are exclusive at a given instant, but are not causal proof of bottlenecks.
    A partially occupied stage can have otherwise idle positions assigned one reason.
    """
    horizon = report['config']['days'] * 1440
    rows, errors = [], []
    for m in report['stage_metrics']:
        s = network.STAGES[m['id']]
        total = horizon * s['machines']
        durations = {k: m.get(k + '_machine_min', 0) for k in REASONS}
        # 'busy_machine_min' is active processing; the engine adds zero idle minutes
        # under 'busy' because all positions are occupied in that state.
        if any(v < 0 for v in durations.values()) or sum(durations.values()) != total:
            errors.append(s['id'])
        waiting = {k: durations[k] for k in ('labor','starved','blocked','release_wait','ready')}
        reason = max(waiting, key=waiting.get) if any(waiting.values()) else 'none'
        available = total - durations['shift'] - durations['outage']
        rows.append({'stage':s['id'], 'plant':s['plant'], 'operation':s['name'],
                     'positions':s['machines'], 'calendar_min':total,
                     'available_min':available, 'active_pct_available':round(100*durations['busy']/available,3) if available else None,
                     'minutes':durations, 'largest_idle_reason':reason,
                     'started':m.get('started',0),'completed':m.get('completed',0)})
    return {'rows':rows,'errors':errors,'scope':'Full horizon, exclusive first-reason machine minutes; utilization or idle reason alone does not establish a causal bottleneck.'}


def automotive_trial(config, stage, factor):
    """Single-factor, paired-seed experiment; no model changes until explicitly applied."""
    from . import multiplant_network as car
    c=car.validate(config)
    if not isinstance(stage,str) or stage not in car.STAGES or type(factor) not in (int,float) or not math.isfinite(factor) or not .5<=factor<=1.5 or factor==1:
        raise ValueError('Choose an automotive stage and relative cycle factor 0.5–1.5, excluding 1')
    changed=deepcopy(c)
    old=c['cycle_multiplier'].get(stage,1)
    changed['cycle_multiplier'][stage]=round(old*factor,8)
    changed=car.validate(changed)
    a,b=car.simulate(c),car.simulate(changed)
    def slim(r):
        s=r['summary']; stage_row=next(x for x in resource_report(r,car)['rows'] if x['stage']==stage)
        return {'fingerprint':r['fingerprint'],'delivered':s['delivered'],'backlog':s['backlog'],'made':s['made'],'scrap':s['scrap'],'energy_kwh':s['energy_kwh'],'modeled_cost_eur':s['cost']['total_modeled_eur'],'stage':stage_row,'identity_errors':s['identity_balance_errors']}
    x,y=slim(a),slim(b)
    return {'stage':stage,'factor':factor,'base_multiplier':old,'trial_multiplier':changed['cycle_multiplier'][stage], 'base':x,'trial':y,'delivery_delta':y['delivered']-x['delivered'],'scope':'Paired deterministic automotive simulation. Only the selected stage cycle multiplier changes. Not a validated process improvement or engineering instruction.'}


def automotive_reference(stage):
    from . import multiplant_network as car
    supported={'E10':'cam','B10':'robot'}
    if not isinstance(stage,str) or stage not in supported: raise ValueError('No representative engineering study assigned to this automotive stage')
    study=car.engineering_study(supported[stage])
    digest=hashlib.sha256(json.dumps(study,sort_keys=True,allow_nan=False).encode()).hexdigest()
    return {**study,'evidence_sha256':digest,'relation':'Illustrative reference only; not released work-order tooling, not used to set the modeled stage duration.'}
