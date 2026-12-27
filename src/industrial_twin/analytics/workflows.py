"""Local KNIME-style explanatory workflow: normalize -> feature select -> SPC -> ridge model -> compare.
No claims of externally retrieved industry benchmarks or real-time industrial connections.
"""
from __future__ import annotations
import csv
import io
import math
import random
import statistics as st

BENCHMARK_DEFINITIONS=[
 {'metric':'oee_pct','definition':'Availability × Performance × Quality × 100','reference':'NIST AMS 300-11 / ISO 22400 conceptual definition','number':None,'source_type':'definition_only'},
 {'metric':'cycle_time_s','definition':'Elapsed observed cycle duration','reference':'Site-specific work measurement required','number':None,'source_type':'definition_only'},
 {'metric':'throughput_parts_h','definition':'Completed good parts / observed hours','reference':'Site-specific product & process required','number':None,'source_type':'definition_only'},
 {'metric':'oee_pct','definition':'Study average, 884 machines / 23 companies; cross-industry Swedish sample','reference':'Hedman, Subramaniyan & Almström (2016), Procedia CIRP, DOI 10.1016/j.procir.2016.11.023','number':65.0,'source_type':'PUBLISHED_STUDY_NOT_UNIVERSAL_BENCHMARK', 'url':'https://research.chalmers.se/en/publication/246913','population':'Mixed manufacturing, 23 companies, Sweden; not automatically comparable'},
]
DEMO_TARGETS={'oee_pct':75., 'cycle_time_s':42.,'throughput_parts_h':88.}

def sample_telemetry(n=240):
    if type(n) is not int or not 40<=n<=4000:raise ValueError('Sample size 40..4000')
    rng=random.Random(4135)
    result=[]
    for i in range(n):
        speed=0.52+0.085*math.sin(i/21)+rng.uniform(-.035,.035)
        temperature=42+3.6*math.sin(i/37)+rng.uniform(-.6,.6)
        current=3.6+1.1*(1-speed)+0.06*(temperature-42)+rng.uniform(-.2,.2)
        if i in (72,73,149,190):current+=1.75
        cycle=46.0-17.0*(speed-.5)+0.52*(temperature-42)+1.9*(current-3.7)+rng.uniform(-1.1,1.1)
        available=0.93+0.017*math.sin(i/25)
        perf=max(.05,min(1.,(43/cycle)))
        quality=.972+0.012*math.sin(i/12)
        result.append({'timestamp_s':i*30,'asset_id':'generic-cnc-01','belt_speed_mps':round(speed,4),'motor_current_a':round(current,4),'temperature_c':round(temperature,3),'cycle_time_s':round(cycle,3),'throughput_parts_h':round(3600/cycle,3),'oee_pct':round(100*available*perf*quality,2)})
    return result

def parse_csv_text(text):
    if not isinstance(text,str) or len(text)>210000:raise ValueError('CSV text missing or too large')
    reader=csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or len(reader.fieldnames)>40:raise ValueError('CSV must have 1..40 headers')
    if len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError('Duplicate CSV headers')
    out=[]
    for row in reader:
        if len(out)>=4000:raise ValueError('Maximum 4000 records')
        if None in row: raise ValueError('Ragged CSV row')
        clean={}
        for name,value in row.items():
            if not name or len(name)>75:raise ValueError('Invalid header')
            if value is None:continue
            try:
                num=float(value)
                clean[name]=num if math.isfinite(num) else None
            except (TypeError,ValueError):clean[name]=value[:80]
        out.append(clean)
    if len(out)<40:raise ValueError('ML demo needs at least 40 rows')
    return out

def _solve(A,b):
    n=len(b); M=[list(row)+[b[i]] for i,row in enumerate(A)]
    for c in range(n):
        p=max(range(c,n),key=lambda i:abs(M[i][c]))
        if abs(M[p][c])<1e-10:raise ValueError('Ill-conditioned model')
        M[c],M[p]=M[p],M[c]
        x=M[c][c]
        M[c]=[v/x for v in M[c]]
        for r in range(n):
            if r!=c:
                f=M[r][c]
                M[r]=[v-f*w for v,w in zip(M[r],M[c])]
    return [row[-1] for row in M]

def workflow(data=None, target='cycle_time_s', features=None, targets=None):
    rows=sample_telemetry() if data is None else data
    if not isinstance(rows,list) or not 40<=len(rows)<=4000 or any(not isinstance(r,dict) for r in rows):raise ValueError('Need 40..4000 measurement records')
    if type(target) is not str or len(target)>75:raise ValueError('Invalid target')
    numeric=[]
    for name in rows[0]:
        if all(type(r.get(name)) in (int,float) and math.isfinite(r[name]) for r in rows):numeric.append(name)
    if target not in numeric: raise ValueError('Target must be present and numeric in every row')
    auto=[s for s in ['belt_speed_mps','motor_current_a','temperature_c'] if s in numeric and s!=target]
    if not auto: auto=[n for n in numeric if n not in (target,'timestamp_s')][:3]
    if features is None: features=auto
    if not isinstance(features,list) or not 1<=len(features)<=6 or len(set(features))!=len(features) or any(x not in numeric or x==target for x in features):raise ValueError('Choose 1..6 valid numeric predictor columns')
    # respect ordered source records; chronological holdout when timestamps exist and sorted
    clean=[r for r in rows if all(type(r.get(f)) in (int,float) and math.isfinite(r[f]) for f in features+[target])]
    cutoff=int(.75*len(clean));train,test=clean[:cutoff],clean[cutoff:]
    if len(train)<30 or len(test)<10:raise ValueError('Insufficient training/test rows')
    means=[st.fmean(r[f] for r in train) for f in features]
    scales=[st.pstdev([r[f] for r in train]) or 1. for f in features]
    def transform(row):return [1.]+[(row[f]-m)/s for f,m,s in zip(features,means,scales)]
    X=[transform(r) for r in train];y=[r[target] for r in train]
    cols=len(features)+1
    # Ridge normal equations regularize predictors, not intercept
    matrix=[[sum(a[i]*a[j] for a in X)+(0.08 if i==j and i>0 else 0) for j in range(cols)] for i in range(cols)]
    response=[sum(a[i]*v for a,v in zip(X,y)) for i in range(cols)]
    coeff=_solve(matrix,response)
    predictions=[sum(c*v for c,v in zip(coeff,transform(r))) for r in test]
    truth=[r[target] for r in test]
    mae=st.fmean(abs(a-b) for a,b in zip(predictions,truth))
    avg=st.fmean(truth); sst=sum((v-avg)**2 for v in truth)
    r2=1-sum((a-b)**2 for a,b in zip(predictions,truth))/sst if sst>1e-8 else None
    # simple SPC baseline established solely on training partition
    mu=st.fmean(y);sigma=st.pstdev(y)
    alerts=[{'record_index':i+cutoff,'value':r[target],'rule':'outside ±3σ training baseline'} for i,r in enumerate(test) if sigma>0 and abs(r[target]-mu)>3*sigma]
    if targets is None:targets={}
    if not isinstance(targets,dict) or len(targets)>10:raise ValueError('Invalid targets')
    comparisons=[]
    for key,reference in targets.items():
        if key not in numeric or type(reference) not in (int,float) or not math.isfinite(reference):raise ValueError('Invalid user benchmark')
        measured=st.fmean(r[key] for r in rows)
        comparisons.append({'metric':key,'observed':round(measured,3),'site_target':float(reference),'difference':round(measured-reference,3),'reference_type':'USER_SUPPLIED_TARGET_NOT_INDUSTRY_AVERAGE'})
    preview=[{'index':cutoff+i,'actual':round(t,3),'prediction':round(p,3)} for i,(t,p) in enumerate(zip(truth,predictions))][:60]
    return {'schema_version':'forgetwin-analytics-1','origin':'SIMULATED' if data is None else 'IMPORTED','row_count':len(rows),'numeric_columns':numeric,'workflow_nodes':[{'id':'source','name':'Synthetic telemetry / CSV','status':'complete'},{'id':'clean','name':'Schema and finite-value validation','status':'complete'},{'id':'features','name':'Numeric feature selection','status':'complete'},{'id':'split','name':'Chronological 75/25 holdout','status':'complete'},{'id':'ml','name':'Ridge regression (local)','status':'complete'},{'id':'spc','name':'Statistical process control','status':'complete'},{'id':'benchmark','name':'User-defined target comparison','status':'complete'}], 'model':{'type':'ridge_linear','target':target,'features':features,'trained_rows':len(train),'test_rows':len(test),'test_mae':round(mae,4),'test_r2':round(r2,4) if r2 is not None else None,'standardized_coefficients':dict(zip(['intercept']+features,[round(c,6) for c in coeff]))},'spc':{'baseline_mean':round(mu,4),'baseline_std':round(sigma,4),'three_sigma_alerts':alerts[:100]},'predictions':preview,'benchmarks':comparisons,'benchmark_definitions':BENCHMARK_DEFINITIONS,'notes':['All demo values are fictional. No claimed automatic externally sourced industry benchmark.','Chronological holdout is necessary but not sufficient for validated prediction; separate real assets, shifts and time periods for deployment.','No real PLC, OPC UA, MQTT or KNIME software connection is implemented.']}
