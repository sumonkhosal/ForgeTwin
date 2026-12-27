"""Phase 1–5 analytics enhancements: profiling, causal features, tree ensembles.
Offline/allowlisted, deterministic, training-only model fitting. No executable plugins.
"""
from __future__ import annotations
import math
import random
import statistics
import copy


def _numeric(v):return type(v) in (int,float) and math.isfinite(v)


def dataset_profile(rows):
    if not isinstance(rows,list) or not rows or not isinstance(rows[0],dict):raise ValueError('Expected nonempty table rows')
    if len(rows)>4000:raise ValueError('Too many rows for profiling')
    columns=[]
    names=list(rows[0])[:40]
    for name in names:
        values=[r.get(name) for r in rows]
        nums=[float(v) for v in values if _numeric(v)]
        missing=sum(v is None or v=='' for v in values)
        numeric=bool(nums) and len(nums)+missing==len(values)
        d={'name':name,'type':'numeric' if numeric else 'text/mixed', 'count':len(values),'missing':missing,
           'missing_pct':round(missing/len(values)*100,2),'unique_count':len(set(str(v) for v in values))}
        if nums and numeric:
            d.update({'mean':round(statistics.fmean(nums),5),'median':round(statistics.median(nums),5),
                      'min':round(min(nums),5),'max':round(max(nums),5),'std':round(statistics.pstdev(nums),5)})
        columns.append(d)
    timestamp=[r.get('timestamp_s') for r in rows]
    time_sorted=(all(_numeric(t) for t in timestamp) and all(timestamp[i]<=timestamp[i+1] for i in range(len(timestamp)-1)))
    duplicates=len(rows)-len(set(tuple((str(r.get(k)) for k in names)) for r in rows))
    return {'row_count':len(rows),'column_count':len(columns),'columns':columns,'duplicates':duplicates,
       'time_sorted':time_sorted,'sample':[{k:r.get(k) for k in names[:10]} for r in rows[:8]],
       'warnings':(['Unsorted or missing timestamp_s; chronological validation must be confirmed.'] if not time_sorted else [])+
                  (['Duplicate rows detected; check physical event identity before training.'] if duplicates else []),
       'origin':'USER_DATA' if rows else 'UNKNOWN'}


def transform_dataset(kind,d,params):
    if d['kind']!='dataset':raise ValueError('Expected dataset before transform')
    out=copy.deepcopy(d);rows=out['rows']
    if kind=='profile':
        out['profile']=dataset_profile(rows)
        return out
    source=params.get('column','motor_current_a')
    if not isinstance(source,str) or source not in rows[0] or len(source)>75:raise ValueError('Source numeric column unavailable')
    name=params.get('new_column','engineered_feature')
    if not isinstance(name,str) or not (1<=len(name)<=50) or not name.replace('_','').isalnum():raise ValueError('Invalid derived feature name')
    if name in rows[0]:raise ValueError('Derived feature would overwrite an existing column')
    if len(rows[0])>=40:raise ValueError('Maximum 40 columns')
    if kind=='derive':
        op=params.get('operation','difference')
        if op not in ('difference','ratio','sum','product','square'):raise ValueError('Unsupported feature operation')
        second=params.get('second_column','belt_speed_mps')
        if op in ('difference','ratio','sum','product') and (not isinstance(second,str) or second not in rows[0]):
            raise ValueError('Second numeric column unavailable')
        for row in rows:
            a=row.get(source);b=row.get(second)
            if a is None or (op!='square' and b is None):v=None
            elif not _numeric(a) or (op!='square' and not _numeric(b)):raise ValueError('Derivation requires numeric inputs')
            elif op=='difference':v=a-b
            elif op=='ratio':v=a/b if abs(b)>1e-12 else None
            elif op=='sum':v=a+b
            elif op=='product':v=a*b
            else:v=a*a
            if v is not None and (not math.isfinite(v) or abs(v)>1e12):raise ValueError('Derived value out of bounds')
            row[name]=v
    else:
        window=params.get('window',5)
        if type(window) is not int or not 2<=window<=60:raise ValueError('Rolling window must be 2..60 samples')
        # Uses only preceding records, never current/future measurement: avoids target leakage.
        for i,row in enumerate(rows):
            prior=[r.get(source) for r in rows[max(0,i-window):i]]
            if any(v is not None and not _numeric(v) for v in prior):raise ValueError('Rolling source must be numeric')
            vals=[v for v in prior if _numeric(v)]
            row[name]=round(statistics.fmean(vals),8) if vals else None
    return out


def _tree_fit(x,y,depth,min_leaf,randomizer=None,features=None):
    n=len(x);count=len(x[0]);used=list(range(count)) if features is None else features
    def build(ids,remaining):
        mean=statistics.fmean(y[i] for i in ids)
        if remaining<=0 or len(ids)<2*min_leaf:return {'v':mean,'n':len(ids)}
        parent_sse=sum((y[i]-mean)**2 for i in ids)
        best=None
        allowed=used
        if randomizer is not None:
            allowed=sorted(randomizer.sample(used,max(1,int(math.sqrt(len(used))))))
        for j in allowed:
            vs=sorted(set(x[i][j] for i in ids))
            if len(vs)<2:continue
            positions=[min(len(vs)-2,max(0,int((len(vs)-1)*k/11))) for k in range(1,11)]
            for k in sorted(set(positions)):
                cut=(vs[k]+vs[k+1])/2
                lo=[i for i in ids if x[i][j]<=cut];hi=[i for i in ids if x[i][j]>cut]
                if len(lo)<min_leaf or len(hi)<min_leaf:continue
                lmean=statistics.fmean(y[i] for i in lo);hmean=statistics.fmean(y[i] for i in hi)
                sse=sum((y[i]-lmean)**2 for i in lo)+sum((y[i]-hmean)**2 for i in hi)
                gain=parent_sse-sse
                if gain>1e-9 and (best is None or gain>best[0]+1e-10):best=(gain,j,cut,lo,hi)
        if best is None:return {'v':mean,'n':len(ids)}
        gain,j,cut,lo,hi=best
        return {'f':j,'cut':cut,'gain':round(gain,7),'n':len(ids),'left':build(lo,remaining-1),'right':build(hi,remaining-1)}
    return build(list(range(n)),depth)


def _tree_predict(tree,row):
    while 'f' in tree:tree=tree['left'] if row[tree['f']]<=tree['cut'] else tree['right']
    return tree['v']


def train_tree_or_forest(kind,s,params):
    if s['kind']!='split':raise ValueError('Expected train/test split before ML')
    features=s['features'];target=s['target']
    if any(not _numeric(r.get(f)) for r in s['train']+s['test'] for f in features):
        raise ValueError('Add Missing Values node before training')
    depth=params.get('max_depth',4);leaf=params.get('min_leaf',5)
    if type(depth)is not int or not 1<=depth<=9:raise ValueError('Tree depth must be 1..9')
    if type(leaf)is not int or not 2<=leaf<=50:raise ValueError('Min leaf must be 2..50')
    ntrees=1 if kind=='tree' else params.get('trees',9)
    if type(ntrees)is not int or not 3<=ntrees<=25 and kind=='forest':raise ValueError('Forest must use 3..25 trees')
    seed=params.get('seed',17)
    if type(seed)is not int or not 0<=seed<=999999:raise ValueError('Seed must be integer 0..999999')
    x=[[float(r[f]) for f in features] for r in s['train']];xt=[[float(r[f]) for f in features] for r in s['test']]
    y=[float(r[target]) for r in s['train']];rng=random.Random(seed)
    available_rows=len(x)
    if available_rows>1200:
        selected=[round(j*(available_rows-1)/1199) for j in range(1200)]
        x=[x[j] for j in selected];y=[y[j] for j in selected]
    trees=[]
    for _ in range(ntrees):
        if kind=='forest':
            sampled=[rng.randrange(len(x)) for z in range(len(x))]
            model=_tree_fit([x[z] for z in sampled],[y[z] for z in sampled],depth,leaf,rng)
        else:model=_tree_fit(x,y,depth,leaf)
        trees.append(model)
    pred=[statistics.fmean(_tree_predict(t,row) for t in trees) for row in xt]
    return {'kind':'prediction','model':kind,'settings':{'max_depth':depth,'min_leaf':leaf,'trees':ntrees,'seed':seed,'training_rows_used':len(x),'training_rows_available':available_rows},
            'predictions':pred,'truth':[float(r[target]) for r in s['test']],
            'target':target,'features':features,'train_count':len(s['train']),'test_count':len(s['test']),
            'origin':s['origin'],'preprocessing_stats':s['stats']}


def comparison(metrics):
    eligible=[(k,v) for k,v in metrics.items() if 'mae' in v.get('metrics',{})]
    ranked=sorted(eligible,key=lambda z:(z[1]['metrics']['mae'],z[0]))
    return {'ranked': [{'node_id':k,'model':v['model'],'mae':v['metrics']['mae'],
        'rmse':v['metrics'].get('rmse'),'r2':v['metrics'].get('r2'), 'test_count':v.get('test_count')} for k,v in ranked],
        'best_by_mae':ranked[0][0] if ranked else None,'selection_note':'Retrospective holdout comparison only. Select final model using independent future data; no live deployment.'}
