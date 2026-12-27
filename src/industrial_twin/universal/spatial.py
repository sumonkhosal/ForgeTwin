"""Opt-in hall routing: explicit access points, no inferred machine cycle or safety claim."""
import math


def validate_spatial(p,m):
    from .project import num
    policies=p.get('spatial_routes',{})
    if not isinstance(policies,dict) or len(policies)>50:
        raise ValueError('Spatial routes: maximum 50 configured routes')
    for rid,q in policies.items():
        if rid not in m['routes'] or not isinstance(q,dict) or set(q)!={'start','end','speed_m_min','handling_min','clearance','grid','cost_eur_m'}:
            raise ValueError('Invalid spatial route '+str(rid))
        r=m['routes'][rid];pid=m['buffers'][r['source']]['plant']
        if pid!=m['buffers'][r['destination']]['plant']:
            raise ValueError(f'{rid}: spatial routing requires two buffers in the same hall')
        assets={a['id']:a for a in p.get('geometry',{}).get(pid,{}).get('assets',[]) if a['type']!='roof_panel'}
        for endpoint in ('start','end'):
            a=q[endpoint]
            if isinstance(a,dict) and set(a)=={'buffer'}:
                bid=r['source' if endpoint=='start' else 'destination']
                if a['buffer']!=bid or bid not in p.get('buffer_access',{}):raise ValueError(f'{rid}: missing or mismatched {endpoint} buffer access')
                a=p['buffer_access'][bid]
            if not isinstance(a,dict) or set(a)!={'asset','x','z'} or not isinstance(a['asset'],str) or (a['asset'] and a['asset'] not in assets) or not all(num(a[k],-1000000,1000000) for k in ('x','z')):
                raise ValueError(f'{rid}: invalid {endpoint} access point or missing asset')
        if not all(num(q[k],lo,hi) for k,lo,hi in [('speed_m_min',.01,600),('handling_min',0,1440),('clearance',0,5),('grid',.25,5),('cost_eur_m',0,1000)]):
            raise ValueError(f'{rid}: invalid speed, handling, clearance, grid or distance cost')


def resolve_spatial(p,m):
    from .geometry import native_route
    out={};total_cells=0
    for rid,q in p.get('spatial_routes',{}).items():
        r=m['routes'][rid];pid=m['buffers'][r['source']]['plant'];pl=m['plants'][pid]
        total_cells+=int(pl['width']/q['grid']+1)*int(pl['depth']/q['grid']+1)
        if total_cells>500000:raise ValueError('Combined spatial routing grid budget exceeded')
        assets={a['id']:a for a in p.get('geometry',{}).get(pid,{}).get('assets',[])}
        def endpoint(e):
            if 'buffer' in e:e=p['buffer_access'][e['buffer']]
            if not e['asset']:return [e['x'],e['z']]
            a=assets[e['asset']];angle=math.radians(a['yaw']);c,s=math.cos(angle),math.sin(angle)
            return [a['x']+e['x']*c-e['z']*s,a['z']+e['x']*s+e['z']*c]
        try:
            path=native_route(p,pid,endpoint(q['start']),endpoint(q['end']),q['clearance'],q['grid'],_validated=m)
        except ValueError as e:raise ValueError(f'Spatial route {rid}: {e}') from e
        distance=path['distance_m'];lead=max(1,math.ceil(distance/q['speed_m_min']+q['handling_min']))
        if lead>100000:raise ValueError(f'{rid}: derived route time exceeds limit')
        out[rid]={**path,'route':rid,'lead_min':lead,'roundtrip_min':2*lead,'cost_eur':round(r['cost_eur']+2*distance*q['cost_eur_m'],6),'limits':'Grid-snapped, static route; symmetric return and per-leg handling allowance. No dynamic traffic or certified vehicle clearance.'}
    return out
