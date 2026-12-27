"""Spreadsheet requirements -> generic project. Explicit inputs, no invented policies."""
import csv, io, math
from collections import defaultdict
from .project import blank, validate, num
from .autolayout import propose

# Every operational quantity remains user-declared. IDs of buffers are generated.
FIELDS={
 'plants':'id name workers shift_hours width depth',
 'materials':'id name',
 'storage':'plant material zone capacity initial',
 'operations':'id name plant kind output_material output_zone minutes positions workers kw continuous reject_pct reject_material reject_zone width depth height',
 'recipe':'operation material zone quantity',
 'suppliers':'id name plant material zone lead_min review_min reorder_point target cost_eur',
 'routes':'id name source_plant source_zone destination_plant destination_zone material lead_min interval_min capacity fleet cost_eur',
 'demand':'id plant material zone daily',
}
INTS={'workers','shift_hours','capacity','initial','minutes','positions','quantity','lead_min','review_min','reorder_point','target','interval_min','fleet','daily'}
NUMS={'width','depth','height','kw','reject_pct','cost_eur'}

def parse_sheets(sheets):
    if not isinstance(sheets,dict) or set(sheets)!=set(FIELDS):raise ValueError('All eight worksheet tables are required')
    out={}
    for key,header in FIELDS.items():
        s=sheets[key]; fields=header.split()
        if not isinstance(s,str) or len(s)>500000:raise ValueError(f'{key}: worksheet too large or invalid')
        try: rows=list(csv.reader(io.StringIO(s),delimiter='\t',strict=True))
        except csv.Error as e:raise ValueError(f'{key}: malformed TSV: {e}') from e
        if not rows or rows[0]!=fields:raise ValueError(f'{key}: preserve the exact column headers')
        result=[]
        for index,row in enumerate(rows[1:],2):
            if not row or all(not v.strip() for v in row):continue
            if len(row)!=len(fields):raise ValueError(f'{key} row {index}: expected {len(fields)} tab-separated cells')
            r={}
            for f,v in zip(fields,row):
                v=v.strip()
                try:
                    if f in INTS:v=int(v)
                    elif f in NUMS:
                        v=float(v)
                        if not math.isfinite(v):raise ValueError()
                    elif f=='continuous':
                        if v.lower() not in ('true','false'):raise ValueError()
                        v=v.lower()=='true'
                    elif f not in ('reject_material','reject_zone') and not v:raise ValueError()
                except ValueError:raise ValueError(f'{key} row {index}: invalid/missing {f}') from None
                r[f]=v
            result.append(r)
        if len(result)>(10000 if key=='recipe' else 250):raise ValueError(f'{key}: row limit exceeded')
        out[key]=result
    return out


def compile_requirements(sheets,settings,options):
    """Compile worksheets, validate logical network, optionally place equipment. No mutation."""
    q=parse_sheets(sheets)
    if not isinstance(settings,dict) or set(settings)!={'name','days','seed','electricity_eur_kwh','labor_eur_hour','traceability','detail_playback'}:raise ValueError('Explicit project settings required')
    if not isinstance(options,dict) or set(options) not in ({'layout','clearance','mesh','motion'},{'layout','clearance','mesh','motion','building'}) or any(type(options[k]) is not bool for k in ('layout','mesh','motion')) or not num(options['clearance'],.15,5):raise ValueError('Invalid construction options')
    if options.get('building') is not None and not options['layout']:raise ValueError('Coordinated building requires layout generation')
    p=blank();p.update(settings)
    if p['detail_playback']:p['playback_event_limit']=100000
    p['plants']=q['plants'];p['materials']=q['materials'];idx={};lookup=[]
    for n,r in enumerate(q['storage'],1):
        key=(r['plant'],r['material'],r['zone'])
        if key in idx:raise ValueError('Duplicate storage declaration: '+ '/'.join(key))
        bid=f'buffer-{n}';idx[key]=bid
        p['buffers'].append(dict(id=bid,plant=r['plant'],material=r['material'],capacity=r['capacity'],initial=r['initial']))
        lookup.append(dict(**r,buffer=bid))
    def buffer(plant,material,zone,context):
        key=(plant,material,zone)
        if key not in idx:raise ValueError(f'{context}: missing explicit storage policy for '+ '/'.join(key))
        return idx[key]
    recipes=defaultdict(list)
    for r in q['recipe']:recipes[r['operation']].append(r)
    operations={r['id'] for r in q['operations']}
    if set(recipes)-operations:raise ValueError('Recipe references unknown operation: '+ ', '.join(sorted(set(recipes)-operations)))
    bom=[]
    for row in q['operations']:
        r=dict(row);sid=r['id'];plant=r['plant'];mat=r.pop('output_material');zone=r.pop('output_zone')
        reject_mat=r.pop('reject_material');reject_zone=r.pop('reject_zone')
        if bool(reject_mat)!=bool(reject_zone):raise ValueError(f'{sid}: both reject material and zone or neither')
        ins={}
        for a in recipes[sid]:
            bid=buffer(plant,a['material'],a['zone'],sid)
            if bid in ins:raise ValueError(f'{sid}: duplicate recipe input; combine quantity explicitly')
            ins[bid]=a['quantity'];bom.append(dict(operation=sid,plant=plant,input_material=a['material'],input_zone=a['zone'],quantity=a['quantity'],output_material=mat))
        r.update(inputs=ins,output=buffer(plant,mat,zone,sid),reject_to=buffer(plant,reject_mat,reject_zone,sid) if reject_mat else '',x=0,z=0)
        p['stations'].append(r)
    for row in q['suppliers']:
        r=dict(row);r['buffer']=buffer(r.pop('plant'),r.pop('material'),r.pop('zone'),r['id']);p['suppliers'].append(r)
    for row in q['routes']:
        r=dict(row);mat=r.pop('material');r['source']=buffer(r.pop('source_plant'),mat,r.pop('source_zone'),r['id']);r['destination']=buffer(r.pop('destination_plant'),mat,r.pop('destination_zone'),r['id']);p['routes'].append(r)
    for row in q['demand']:
        r=dict(row);r['buffer']=buffer(r.pop('plant'),r.pop('material'),r.pop('zone'),r['id']);p['demand'].append(r)
    m=validate(p)
    # Qualitative reachability: initial inventory and suppliers are roots, all
    # recipe inputs are required. This is not a finite-capacity feasibility proof.
    reachable={r['id'] for r in p['buffers'] if r['initial']>0}|{r['buffer'] for r in p['suppliers']}
    while True:
        prev=len(reachable)
        for r in p['routes']:
            if r['source'] in reachable:reachable.add(r['destination'])
        for r in p['stations']:
            if set(r['inputs'])<=reachable and r['reject_pct']<100:reachable.add(r['output'])
            if set(r['inputs'])<=reachable and r['reject_to'] and r['reject_pct']>0:reachable.add(r['reject_to'])
        if len(reachable)==prev:break
    warnings=[]; sources=defaultdict(list)
    for r in p['stations']:sources[r['output']].append('make:'+r['id'])
    for r in p['routes']:sources[r['destination']].append('transfer:'+r['id'])
    for r in p['suppliers']:sources[r['buffer']].append('buy:'+r['id'])
    demands=[dict(customer=r['id'],buffer=r['buffer'],daily=r['daily'],reachable=r['buffer'] in reachable) for r in p['demand']]
    for row in demands:
        if not row['reachable']:warnings.append(f"{row['customer']}: no material path from initial inventory or supplier to demand")
    for row in lookup:
        if len(sources[row['buffer']])>1:warnings.append(f"{row['plant']}/{row['material']}/{row['zone']}: multiple replenishment sources; select explicitly for MRP")
    for r in p['stations']:
        if not set(r['inputs'])<=reachable:warnings.append(f"{r['id']}: at least one input has no reachable supply")
    report=dict(project=p,storage=lookup,bom=bom,demand_checks=demands,placements=[],connections=[],buildings=[],local_flows=[],warnings=warnings,limits='Explicit declared recipes and storage policies. Reachability ignores quantities, timing and finite capacity. No assumption about sourcing, cycle times, staffing, costs, routes or engineering safety. Review before applying; run simulation for actual modeled feasibility.')
    if options['layout']:
        if options.get('building') is not None:
            from .construction import coordinate
            draft=coordinate(p,options['clearance'],options['mesh'],options['motion'],options['building'])
        else:
            draft=propose(p,clearance=options['clearance'],mesh=options['mesh'],buffers=True,motion=options['motion'])
        report.update(project=draft['project'],placements=draft['placements'],connections=draft['connections'],buildings=draft.get('buildings',[]),local_flows=draft.get('local_flows',[]),warnings=warnings+draft['warnings'],limits=report['limits']+' '+draft['limits'])
    return report
