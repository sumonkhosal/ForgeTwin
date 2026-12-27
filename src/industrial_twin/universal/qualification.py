"""Read-only project-specific readiness evidence, not certification."""
from .project import validate
from .geometry import layout_report
from .spatial import resolve_spatial
from .release import digest


def readiness(p):
    m = validate(p)
    paths = resolve_spatial(p, m)
    overlaps = layout_report(p)['overlaps']
    rows, slots, buffers = [], [], []
    for pl in p['plants']:
        pid = pl['id']; g = p.get('geometry', {}).get(pid, {})
        assets = {a['id']: a for a in g.get('assets', [])}
        motion = {r['asset'] for r in p.get('motion_profiles', {}).get(pid, []) if r['travel'] != 0}
        links = {r['asset'] for r in p.get('assembly_links', {}).get(pid, []) if len({k[1] for k in r['keys']}) > 1 or 'visible_phase' in r}
        groups = {(r['station'], r['slot']): r for r in p.get('detailed_scene', {}).get('plants', {}).get(pid, {}).get('slots', [])}
        local_slots = []
        for st in p['stations']:
            if st['plant'] != pid: continue
            sid = st['id']; assigned = p.get('machine_slots', {}).get(sid)
            for i in range(st['positions']):
                aid = assigned[i]['asset'] if assigned is not None else (g.get('bindings', {}).get(sid, '') if i == 0 else '')
                sample = groups.get((sid, i)); has_sample = bool(sample and any(frame != sample['idle'] for frame in sample['frames']))
                local_slots.append(dict(plant=pid, operation=sid, slot=i+1, asset=aid, mapped=bool(aid), attachment=aid in motion, articulated=aid in links, sampled_visual=has_sample, detailed_group=sample is not None, detailed_linked=bool(sample and sample.get('link'))))
        local_buffers = []
        for b in p['buffers']:
            if b['plant'] != pid: continue
            access = p.get('buffer_access', {}).get(b['id'])
            local_buffers.append(dict(plant=pid, buffer=b['id'], material=b['material'], access_declared=access is not None, asset=access['asset'] if access else '', material_geometry=b['material'] in p.get('material_visuals', {})))
        slots.extend(local_slots); buffers.extend(local_buffers)
        rows.append(dict(plant=pid, assets=len(assets), wall_segments=sum(a['type']=='wall' for a in assets.values()), roof_panels=sum(a['type']=='roof_panel' for a in assets.values()), slots=len(local_slots), mapped=sum(s['mapped'] for s in local_slots), configured_motion=sum(s['attachment'] or s['articulated'] for s in local_slots), sampled_motion=sum(s['sampled_visual'] for s in local_slots), any_configured_visual=sum(s['attachment'] or s['articulated'] or s['sampled_visual'] for s in local_slots), detailed_linked=sum(s['detailed_linked'] for s in local_slots), buffers=len(local_buffers), mapped_buffers=sum(b['access_declared'] for b in local_buffers), footprint_overlaps=sum(o['plant']==pid for o in overlaps)))
    return dict(format='forgetwin-readiness-1', project_hash=digest(p), plants=rows, slots=slots, buffers=buffers, overlaps=overlaps, resolved_spatial_routes=sorted(paths), summary={k:sum(r[k] for r in rows) for k in ('assets','slots','mapped','configured_motion','sampled_motion','any_configured_visual','detailed_linked','buffers','mapped_buffers','footprint_overlaps')}, external_gates=[{'gate':gate,'status':'NOT QUALIFIED BY THIS REPORT'} for gate in ('Native Windows and separate legacy WebGL endurance','Independent human construction and usability','Physical kinematics, structural and transport safety','Exact legacy visual and analytic equivalence')], limits='Project validation and static declared coverage only. Sampled visual states and configured keyframes are not certified motion. Buffer access is not sized storage or a verified vehicle path. This report does not run a simulation or certify an industrial or software release.')
