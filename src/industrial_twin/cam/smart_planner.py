"""ForgeTwin Smart CAM v0.20 -- bounded, explainable 2.5D preview planner.

Pure local and deterministic. Features are either manually specified or explicitly
reviewed STEP hole candidates. It does not recognize arbitrary CAD geometry,
simulate physical cutting, or generate production-validated CNC programs.
"""
from __future__ import annotations

import math
from collections import defaultdict
from .toolpath import MACHINE, TOOLMAP, TOOLS, _n, _check_rect, run_cam
from .nc_preflight import preflight

PHASES = {'face': 0, 'pocket': 1, 'hole': 2, 'contour': 3}
LABELS = {0: 'Surface preparation', 1: 'Internal pocket milling',
          1.5: 'Secondary detail re-pass (not verified rest machining)',
          1.6: 'Restricted stock-scored corner cleanup (unverified)',
          2: 'Drilling', 3: 'Outside profile'}


def _feature(f, stock, index):
    if not isinstance(f, dict):
        raise ValueError(f'Feature {index}: expected an object')
    kind = f.get('type')
    if kind not in PHASES:
        raise ValueError(f'Feature {index}: supported types: face, pocket, hole, contour')
    depth = _n(f.get('depth_mm', .5 if kind == 'face' else 4), f'feature {index} depth', .2, stock[2])
    if kind == 'hole':
        diameter = _n(f.get('diameter_mm', 5), f'feature {index} diameter', .5, 40)
        tool = next((x for x in TOOLS if x['kind'] == 'drill' and abs(x['diameter_mm'] - diameter) < .01), None)
        if tool is None:
            available = ', '.join(f"Ø{t['diameter_mm']:g}" for t in TOOLS if t['kind'] == 'drill')
            raise ValueError(f'Feature {index}: Ø{diameter:g} hole has no matching drill in preview library ({available}); add verified tool in a future workflow')
        x = _n(f.get('x_mm'), f'feature {index} x', diameter/2, stock[0]-diameter/2)
        y = _n(f.get('y_mm'), f'feature {index} y', diameter/2, stock[1]-diameter/2)
        requested = f.get('tool_id')
        if requested is not None and (type(requested) is not int or requested != tool['id']):
            raise ValueError(f'Feature {index}: drill override must match the hole diameter and exact drill')
        operation = {'type':'drill','tool_id': tool['id'], 'points_mm': [[x,y]],
                     'depth_mm':depth, 'optimize_order':True}
        _optional_settings(f, operation, tool, index)
        return {'phase': PHASES[kind], 'feature': index, 'center': [x,y],
                'operation': operation,
                'explanation':f"Exact Ø{diameter:g} mm drill T{tool['id']} selected (example only)"}
    rect = f.get('rect_mm')
    if rect is None:
        rect = [f.get('x_mm'),f.get('y_mm'),f.get('width_mm'),f.get('height_mm')]
    # _check_rect requires valid stock bounds, but this validation cannot certify stock geometry.
    x,y,w,h = _check_rect(rect,stock)
    mill = [t for t in TOOLS if t['kind']=='endmill']
    if kind == 'contour':
        # A smaller cutter may produce a shorter offset, but it must remain inside stock.
        candidates = [t for t in mill if x >= t['diameter_mm']/2 and y >= t['diameter_mm']/2
                      and x+w+t['diameter_mm']/2 <= stock[0] and y+h+t['diameter_mm']/2 <= stock[1]]
        if not candidates:
            raise ValueError(f'Feature {index}: outside contour requires cutter-center margin around the rectangle')
        tool = max(candidates, key=lambda t:t['diameter_mm'])
    elif kind == 'pocket':
        candidates = [t for t in mill if min(w,h) > t['diameter_mm']+1e-7]
        if not candidates:
            raise ValueError(f'Feature {index}: rectangular pocket narrower than available end mills')
        tool = max(candidates,key=lambda t:t['diameter_mm'])
    else:
        candidates = [t for t in mill if min(w,h)>t['diameter_mm']+1e-7]
        if not candidates:
            raise ValueError(f'Feature {index}: face region too small for available end mills')
        tool = max(candidates,key=lambda t:t['diameter_mm'])
    requested = f.get('tool_id')
    if requested is not None:
        if type(requested) is not int or requested not in TOOLMAP:
            raise ValueError(f'Feature {index}: unknown tool override')
        alternative = TOOLMAP[requested]
        if alternative['kind'] not in ('endmill', 'ball'):
            raise ValueError(f'Feature {index}: tool incompatible with milling')
        radius = alternative['diameter_mm']/2
        if kind == 'contour' and (x < radius or y < radius or x+w+radius > stock[0] or y+h+radius > stock[1]):
            raise ValueError(f'Feature {index}: overridden cutter has insufficient contour margin')
        if kind in ('pocket','face') and min(w,h) <= alternative['diameter_mm']:
            raise ValueError(f'Feature {index}: overridden cutter is wider than feature')
        tool = alternative
    op = {'type':kind,'tool_id':tool['id'], 'rect_mm':[x,y,w,h], 'depth_mm':depth}
    if kind in ('pocket','contour'): op['stepdown_mm']=min(2.,depth)
    if kind in ('pocket','face'): op['stepover_pct']=45 if kind=='pocket' else 60
    _optional_settings(f, op, tool, index)
    reason={'face':'Facing with a bounded parallel raster',
            'pocket':'Stepdown + selectable zig-zag or concentric offset pocket (not engagement-controlled)',
            'contour':'Tool-center outside profile, with radial offset'}[kind]
    return {'phase':PHASES[kind], 'feature':index, 'center':[x,y],
            'operation':op, 'explanation':f"{reason}; T{tool['id']} Ø{tool['diameter_mm']:g} mm"}


def _optional_settings(feature, operation, tool, index):
    """Bounded manual settings; no cutting-data recommendation is implied."""
    if 'pattern' in feature:
        if operation['type']!='pocket' or feature['pattern'] not in ('raster','offset','raster_y','oneway_x'):
            raise ValueError(f'Feature {index}: pocket pattern must be raster, raster_y, oneway_x or offset on pocket features')
        operation['pattern']=feature['pattern']
    for key, lo, hi in (('feed_mm_min',20,2500),('rpm',100,min(MACHINE['spindle_max_rpm'],tool['max_rpm'])),
                        ('stepdown_mm',.2,15),('stepover_pct',10,80)):
        if key not in feature: continue
        if key == 'stepdown_mm' and operation['type'] not in ('pocket','contour'):
            raise ValueError(f'Feature {index}: stepdown is unsupported for this operation')
        if key == 'stepover_pct' and operation['type'] not in ('pocket','face'):
            raise ValueError(f'Feature {index}: stepover is unsupported for this operation')
        operation[key] = _n(feature[key], f'feature {index} {key}',lo,hi)


def _stage_pocket_items(items, request, stock, safe, rapid, keepouts):
    """Optional full-area re-pass or restricted, geometrically scored corner cleanup.

    The new mode compares bounded 2D swept cutter disks at roughing depth slices
    and admits only measurable corner-cleanup paths. Not industrial rest milling.
    """
    mode = request.get('pocket_stages', 'single')
    if mode not in ('single', 'rough_detail', 'rough_rest'):
        raise ValueError('pocket_stages must be single, rough_detail or rough_rest')
    if mode == 'single':
        return items
    detail_pct = _n(request.get('detail_feed_pct', 100), 'detail feed percent', 40, 100) / 100
    staged = []
    for item in items:
        if item['operation']['type'] != 'pocket':
            staged.append(item)
            continue
        op = item['operation']
        rect = op['rect_mm']
        if min(rect[2], rect[3]) <= TOOLMAP[2]['diameter_mm']:
            raise ValueError('Two-tool pocket sequence requires clearance for the Ø10 roughing cutter')
        rough = dict(item)
        rough_op = dict(op)
        rough_op['tool_id'] = 2
        # Tool-library reference, not transferable cutter engagement data.
        rough_op['feed_mm_min'] = TOOLMAP[2]['example_feed_mm_min']
        rough_op['rpm'] = min(5000, TOOLMAP[2]['max_rpm'])
        rough['operation'] = rough_op
        rough['explanation'] = 'Ø10 broad pocket sweep, no engagement or physical stock-volume validation'
        if mode == 'rough_rest':
            from .rest_machining import build_corner_rest
            rest_op, evidence = build_corner_rest(
                rough_op, stock_mm=stock, safe_z_mm=safe, rapid_mm_min=rapid,
                fixture_keepouts=keepouts, detail_feed_pct=detail_pct*100)
            rough['rest_evidence'] = evidence
            staged.append(rough)
            if rest_op is not None:
                cleanup = dict(item)
                cleanup['phase'] = 1.6
                cleanup['operation'] = rest_op
                cleanup['explanation'] = 'Short Ø6 corner paths generated only when a modeled planar residual is reduced; NOT full rest machining'
                staged.append(cleanup)
            continue
        detail = dict(item)

        detail_op = dict(op)
        detail_op['tool_id'] = 1
        detail_op['pattern'] = 'raster_y'  # a distinct second-pass direction
        detail_op['stepover_pct'] = min(35.0, op.get('stepover_pct', 45))
        detail_op['feed_mm_min'] = round(TOOLMAP[1]['example_feed_mm_min'] * detail_pct, 3)
        detail_op['rpm'] = min(5000, TOOLMAP[1]['max_rpm'])
        detail['phase'] = 1.5
        detail['operation'] = detail_op
        detail['explanation'] = 'Ø6 full-area detail re-pass; NOT verified rest milling, finish, or surface quality'
        staged.extend([rough, detail])
    return staged


def _combine_drills(items):
    """Merge equal-diameter/depth hole features into one ordered drilling operation."""
    combined=[];groups={}
    for item in items:
        op=item['operation']
        if op['type']!='drill':
            combined.append(item)
            continue
        key=(op['tool_id'],op['depth_mm'],op.get('feed_mm_min'),op.get('rpm'))
        group=groups.get(key)
        if group is not None and len(group['operation']['points_mm'])<80:
            group['operation']['points_mm'].extend(op['points_mm'])
            group['features'].append(item['feature'])
        else:
            group=dict(item)
            group['operation']=dict(op)
            group['operation']['points_mm']=list(op['points_mm'])
            group['features']=[item['feature']]
            groups[key]=group
            combined.append(group)
    return combined


def _reorder(items, smart):
    """Preserve coarse process stages. Within each phase prefer tool reuse and short approaches."""
    phases=defaultdict(list)
    for item in items:phases[item['phase']].append(item)
    ordered=[]; tool=None;point=(0.,0.)
    for phase in sorted(phases):
        remaining=phases[phase][:]
        while remaining:
            if smart:
                # 8 s illustrative tool-change time converted to equivalent rapid travel.
                key=lambda it:(math.dist(point,it['center'])+ (667 if tool not in (None,it['operation']['tool_id']) else 0),it['feature'])
                idx=min(range(len(remaining)),key=lambda i:key(remaining[i]))
            else: idx=0
            it=remaining.pop(idx)
            ordered.append(it);tool=it['operation']['tool_id'];point=tuple(it['center'])
    return ordered


def _job(ordered,stock,safe,rapid,keepouts):
    return {'stock_mm':list(stock), 'safe_z_mm':safe, 'rapid_mm_min':rapid,
            'fixture_keepouts':keepouts, 'operations':[it['operation'] for it in ordered]}


def plan_and_preview(request):
    if not isinstance(request,dict):raise ValueError('Smart CAM request must be object')
    stock=request.get('stock_mm',[180,120,20])
    if not isinstance(stock,(list,tuple)) or len(stock)!=3:raise ValueError('stock_mm must be [X,Y,Z]')
    sx=_n(stock[0],'stock X',20,450);sy=_n(stock[1],'stock Y',20,350);sz=_n(stock[2],'stock Z',2,160)
    stock=(sx,sy,sz)
    safe=_n(request.get('safe_z_mm',12),'safe Z',3,100)
    rapid=_n(request.get('rapid_mm_min',5000),'rapid',200,20000)
    features=request.get('features')
    if not isinstance(features,list) or not 1<=len(features)<=60:
        raise ValueError('Provide 1..60 manually reviewed CAM features')
    if request.get('cad_source') and request.get('operator_review_confirmed') is not True:
        raise ValueError('CAD-derived features require explicit user confirmation of orientation, dimensions and detected geometry')
    if request.get('pocket_stages') == 'rough_rest' and sum(isinstance(f,dict) and f.get('type')=='pocket' for f in features) > 8:
        raise ValueError('Restricted corner-rest study supports at most eight pockets per request')
    keepouts=request.get('fixture_keepouts',[])
    if not isinstance(keepouts,list):raise ValueError('fixture_keepouts must be a list')
    items=_combine_drills(_stage_pocket_items([_feature(f,stock,i+1) for i,f in enumerate(features)],request,stock,safe,rapid,keepouts))
    if len(items)>20:raise ValueError('More than 20 operations after merging holes; split the preview')
    baseline=_reorder(items,False)
    trial=_reorder(items,True)
    raw_job=_job(baseline,stock,safe,rapid,keepouts)
    raw=run_cam(raw_job)
    optimized_job=_job(trial,stock,safe,rapid,keepouts)
    optimized=run_cam(optimized_job)
    # Opt-in to the faster of two stage-preserving deterministic routes.
    want_smart=request.get('strategy','smart')=='smart'
    if request.get('strategy','smart') not in ('smart','standard'):
        raise ValueError('strategy must be smart or standard')
    selected_job,selected,ordered=(optimized_job,optimized,trial) if want_smart and optimized['estimated_cycle_s']<=raw['estimated_cycle_s'] else (raw_job,raw,baseline)
    syntactic=preflight(selected['gcode'],selected['safe_z_mm'])
    if not syntactic['syntax_subset_passed']:
        raise ValueError('Internal subset preflight rejected the generated preview: '+ '; '.join(syntactic['errors'][:3]))
    recs=[]
    for idx,item in enumerate(ordered,1):
        recs.append({'order':idx,'stage':LABELS[item['phase']], 'kind':item['operation']['type'],
                     'tool_id':item['operation']['tool_id'], 'source_features':item.get('features',[item['feature']]),
                     'why':item['explanation'],
                     'feed_mm_min':item['operation'].get('feed_mm_min'),
                     'rpm':item['operation'].get('rpm')})
    assumptions=[
        '2.5D axis-aligned, top-datum features only; source model has no complete CAM setup.',
        'Feed and spindle values are illustrative tool-library defaults, not material or cutter recommendations.',
        'No holder, machine kinematics, tool deflection, cutter engagement, chip load, thermal effects, stock removal or remaining-wall verification.',
        'Virtual fixture zones check selected tool-center segments with simplified radius expansion; real clamps, shank and holder geometry NOT validated.',
        'Estimated cycle time is distance / nominal speed plus fixed overhead; machine acceleration and controller behavior unknown.',
        'No OEM CNC postprocessor, tool offsets or controller validation. G-code is unverified demonstration output only.'
    ]
    digest=request.get('cad_sha256')
    if digest is not None and (not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest)):
        raise ValueError('CAD SHA256 must be a lowercase 64-character hexadecimal digest')
    rest_evidence = [{'feature':it['feature'], **it['rest_evidence']}
                     for it in ordered if 'rest_evidence' in it]
    if rest_evidence:
        assumptions.append('Restricted rest study scores planar Ø10/Ø6 swept geometry at rough depths; reported residual volumes are MODEL-BASED, not measured stock.')
    selected.update({'schema_version':'forgetwin-smart-cam-020','smart_cam':True,
                     'suggested_job':selected_job,'process_plan':recs,'nc_preflight':syntactic,
                     'rest_evidence':rest_evidence,
                     'baseline_cycle_s':raw['estimated_cycle_s'],
                     'time_saving_s':round(max(0,raw['estimated_cycle_s']-selected['estimated_cycle_s']),2),
                     'selected_strategy':'stage-constrained tool/distance ordering' if selected_job is optimized_job else 'stage-constrained feature ordering',
                     'material':str(request.get('material','unspecified'))[:80],
                     'cad_source':bool(request.get('cad_source')),
                     'cad_sha256':digest if request.get('cad_source') else None,
                     'requires_operator_review':True,'machine_ready':False,
                     'assumptions':assumptions})
    return selected
