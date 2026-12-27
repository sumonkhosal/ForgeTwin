"""ForgeTwin visual analytics graphs. Allowlisted, deterministic, offline DAG runner.

No arbitrary user-code execution, network connectors, machine control or externally
sourced industrial performance benchmarks. All model results are research-only.
"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import statistics as stats
import threading
import uuid
from .workflows import sample_telemetry, parse_csv_text, _solve, BENCHMARK_DEFINITIONS
from .profiler import dataset_profile, transform_dataset, train_tree_or_forest, comparison

SCHEMA = "forgetwin-visual-ml-workflow-1"
NODE_TYPES = {
    "source": {"category": "Data", "output": "dataset", "accept": []},
    "profile": {"category":"Data", "output":"dataset", "accept":["dataset"]},
    "derive": {"category":"Prepare", "output":"dataset", "accept":["dataset"]},
    "rolling": {"category":"Prepare", "output":"dataset", "accept":["dataset"]},
    "filter": {"category": "Prepare", "output": "dataset", "accept": ["dataset"]},
    "features": {"category": "Prepare", "output": "dataset", "accept": ["dataset"]},
    "split": {"category": "Prepare", "output": "split", "accept": ["dataset"]},
    "impute": {"category": "Prepare", "output": "split", "accept": ["split"]},
    "scale": {"category": "Prepare", "output": "split", "accept": ["split"]},
    "ridge": {"category": "Model", "output": "prediction", "accept": ["split"]},
    "knn": {"category": "Model", "output": "prediction", "accept": ["split"]},
    "tree": {"category":"Model", "output":"prediction", "accept":["split"]},
    "forest": {"category":"Model", "output":"prediction", "accept":["split"]},
    "evaluate": {"category": "Validate", "output": "metrics", "accept": ["prediction"]},
    "spc": {"category": "Validate", "output": "metrics", "accept": ["split"]},
    "benchmark": {"category": "Report", "output": "report", "accept": ["metrics"]},
    "report": {"category": "Report", "output": "report", "accept": ["metrics", "report"]},
}


def example_graph():
    kinds = ["source", "filter", "features", "split", "impute", "scale", "ridge", "evaluate", "benchmark", "report"]
    return {
        "schema_version": SCHEMA,
        "name": "Cycle-time forecast · manufacturing reference",
        "description": "Synthetic telemetry; chronological test; no physical factory connection",
        "nodes": [{"id":f"n{i}","type":k,"x":54 + (i % 5) * 246,"y":70 + (i // 5) * 225,
                   "params": ({"target":"cycle_time_s", "features":["belt_speed_mps","motor_current_a","temperature_c"]} if k=="features" else
                              {"site_target":42.0, "metric":"mae", "context_note":"User-selected reference only"} if k=="benchmark" else
                              {"column":"motor_current_a","op":">=","value":0} if k=="filter" else
                              {"train_fraction":0.75} if k=="split" else
                              {"alpha":0.08} if k=="ridge" else {})} for i,k in enumerate(kinds)],
        "edges": [{"from":f"n{i}","to":f"n{i+1}"} for i in range(len(kinds)-1)],
    }


def _is_number(v):
    return type(v) in (int, float) and math.isfinite(v)


def _number(v, lo, hi, name):
    if not _is_number(v) or not lo <= v <= hi:
        raise ValueError(f"{name} must be a finite number in [{lo}, {hi}]")
    return float(v)


def validate_graph(graph):
    if not isinstance(graph, dict): raise ValueError("Workflow must be an object")
    if graph.get("schema_version") != SCHEMA: raise ValueError("Unsupported workflow schema")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes,list) or not 2 <= len(nodes) <= 48: raise ValueError("Use 2..48 workflow nodes")
    if not isinstance(edges,list) or not 1 <= len(edges) <= 64: raise ValueError("Use 1..64 workflow connections")
    found={}
    for n in nodes:
        if not isinstance(n,dict): raise ValueError("Invalid node")
        key=n.get("id")
        if not isinstance(key,str) or not 1 <= len(key) <= 48 or not all(c.isalnum() or c in "-_" for c in key):raise ValueError("Invalid node identifier")
        if key in found:raise ValueError("Duplicate node id")
        if n.get("type") not in NODE_TYPES:raise ValueError("Unsupported node type")
        params=n.get("params",{})
        if not isinstance(params,dict) or len(params)>20:raise ValueError("Invalid node parameters")
        for dim in ("x","y"):
            if dim in n: _number(n[dim], -20000, 20000, "Canvas " + dim)
        found[key]=n
    inputs={key:[] for key in found}
    outputs={key:[] for key in found}
    pairs=set()
    for edge in edges:
        if not isinstance(edge,dict):raise ValueError("Invalid connection")
        a,b=edge.get("from"),edge.get("to")
        if a not in found or b not in found or a==b:raise ValueError("Invalid connection endpoint")
        if (a,b) in pairs: raise ValueError("Duplicate connection")
        pairs.add((a,b))
        if NODE_TYPES[found[a]["type"]]["output"] not in NODE_TYPES[found[b]["type"]]["accept"]:
            raise ValueError(f"Incompatible nodes: {found[a]['type']} → {found[b]['type']}")
        inputs[b].append(a);outputs[a].append(b)
    for key,n in found.items():
        if n["type"]=="source":
            if inputs[key]: raise ValueError("Source has incoming connection")
        elif len(inputs[key])!=1:raise ValueError(f"Node {key} requires exactly one input connection")
    indeg={key:len(inputs[key]) for key in found}
    queue=sorted(key for key,d in indeg.items() if d==0)
    order=[]
    while queue:
        current=queue.pop(0);order.append(current)
        for target in sorted(outputs[current]):
            indeg[target]-=1
            if indeg[target]==0: queue.append(target)
        queue.sort()
    if len(order)!=len(found):raise ValueError("Workflow contains a cycle")
    if not any(found[key]["type"] in ("evaluate","spc","benchmark","report") for key in found):
        raise ValueError("Workflow requires an evaluation or report node")
    return found, inputs, order


def _rows(rows):
    if not isinstance(rows,list) or not 40 <= len(rows) <= 4000:raise ValueError("Expected 40..4000 records")
    if not all(isinstance(r,dict) and 1 <= len(r) <= 40 for r in rows):raise ValueError("Each record must have 1..40 columns")
    for row in rows:
        for k,v in row.items():
            if not isinstance(k,str) or not 1<=len(k)<=75:raise ValueError("Invalid column header")
            if v is not None and not (isinstance(v,str) and len(v)<=80) and not _is_number(v):
                raise ValueError("Invalid table value")
    return copy.deepcopy(rows)


def _dataset(value):
    if value["kind"] != "dataset":raise ValueError("Expected dataset")
    return value


def _split(value):
    if value["kind"] != "split":raise ValueError("Expected train/test split")
    return value


def _fit_row(row, features, mu=None, sd=None):
    vals=[float(row[f]) for f in features]
    if mu is None:return vals
    return [(v-m)/s for v,m,s in zip(vals,mu,sd)]


def _execute(kind, value, params, external_rows):
    if kind=="source":
        rows=_rows(external_rows) if external_rows is not None else sample_telemetry(240)
        return {"kind":"dataset","rows":rows,"origin":"IMPORTED_OR_USER_SELECTED" if external_rows is not None else "SIMULATED","features":None,"target":None}
    if kind in ("profile","derive","rolling"):
        return transform_dataset(kind,_dataset(value),params)
    if kind=="filter":
        d=_dataset(value);col=params.get("column","motor_current_a");op=params.get("op",">=")
        if not isinstance(col,str) or col not in d["rows"][0]:raise ValueError("Filter column unavailable")
        if op not in (">",">=","<","<=","==","!="):raise ValueError("Unsupported filter operation")
        val=_number(params.get("value",0),-1e12,1e12,"Filter value")
        funcs={">":lambda a:a>val,">=":lambda a:a>=val,"<":lambda a:a<val,"<=":lambda a:a<=val,"==":lambda a:a==val,"!=":lambda a:a!=val}
        rows=[r for r in d["rows"] if _is_number(r.get(col)) and funcs[op](r[col])]
        if len(rows)<40:raise ValueError("Filtering left fewer than 40 records")
        return {**d,"rows":rows}
    if kind=="features":
        d=_dataset(value);rows=d["rows"]
        target=params.get("target","cycle_time_s");features=params.get("features")
        if features is None:features=[k for k in ("belt_speed_mps","motor_current_a","temperature_c") if k in rows[0]]
        if not isinstance(target,str) or target not in rows[0]:raise ValueError("Target column missing")
        if not isinstance(features,list) or not 1<=len(features)<=12 or len(set(map(str,features)))!=len(features) or any(not isinstance(f,str) or f not in rows[0] or f==target or f=="timestamp_s" for f in features):
            raise ValueError("Select 1..12 distinct numeric predictors, excluding target and timestamp")
        # Training-only imputation is allowed; targets cannot be missing.
        if any(not _is_number(r.get(target)) for r in rows):raise ValueError("Target has missing or nonnumeric values")
        if any(r.get(f) is not None and not _is_number(r.get(f)) for r in rows for f in features):
            raise ValueError("Predictors must be numeric or missing")
        return {**d,"features":features,"target":target}
    if kind=="split":
        d=_dataset(value)
        if not d["features"]:raise ValueError("Add Feature Selection before Train/Test Split")
        frac=_number(params.get("train_fraction",0.75),0.5,0.9,"Training fraction")
        rows=d["rows"]
        # Chronological order is preserved. Detect obviously non-monotonic times.
        stamps=[r.get("timestamp_s") for r in rows]
        if all(_is_number(t) for t in stamps) and any(stamps[i]>stamps[i+1] for i in range(len(stamps)-1)):
            raise ValueError("Chronological split requires ascending timestamps")
        cut=int(len(rows)*frac)
        if cut<25 or len(rows)-cut<10:raise ValueError("Not enough records in training or test partition")
        return {"kind":"split", "train":copy.deepcopy(rows[:cut]), "test":copy.deepcopy(rows[cut:]),
                "features":d["features"],"target":d["target"],"origin":d["origin"],
                "imputed":False,"scaled":False,"stats":{}}
    if kind=="impute":
        s=_split(value);out=copy.deepcopy(s);features=s["features"]
        method=params.get("method","mean")
        if method not in ("mean","median"):raise ValueError("Imputation method must be mean or median")
        fill={}
        for f in features:
            vals=[float(r[f]) for r in s["train"] if _is_number(r.get(f))]
            if not vals:raise ValueError("No training data for predictor " + f)
            fill[f]=stats.fmean(vals) if method=="mean" else stats.median(vals)
        for row in out["train"]+out["test"]:
            for f in features:
                if row.get(f) is None:row[f]=fill[f]
        out["imputed"]=True;out["stats"]["impute_training_only"]={k:round(v,6) for k,v in fill.items()}
        return out
    if kind=="scale":
        s=_split(value);out=copy.deepcopy(s);features=s["features"]
        if any(not _is_number(row.get(f)) for row in s["train"]+s["test"] for f in features):raise ValueError("Missing feature values: add impute node first")
        means={f:stats.fmean(float(r[f]) for r in s["train"]) for f in features}
        scales={f:stats.pstdev(float(r[f]) for r in s["train"]) or 1.0 for f in features}
        for row in out["train"]+out["test"]:
            for f in features:row[f]=(row[f]-means[f])/scales[f]
        out["scaled"]=True
        out["stats"]["scaling_training_only"]={f:{"mean":round(means[f],6),"std":round(scales[f],6)} for f in features}
        return out
    if kind in ("tree","forest"):
        return train_tree_or_forest(kind,_split(value),params)
    if kind in ("ridge","knn"):
        s=_split(value);features=s["features"];target=s["target"]
        if any(not _is_number(r.get(f)) for r in s["train"]+s["test"] for f in features):raise ValueError("Nonfinite predictors: add impute node")
        x=[_fit_row(row,features) for row in s["train"]];xt=[_fit_row(row,features) for row in s["test"]]
        y=[float(row[target]) for row in s["train"]]
        if kind=="ridge":
            alpha=_number(params.get("alpha",0.08),0.000001,1000,"Ridge alpha")
            X=[[1.0]+v for v in x];cols=len(features)+1
            matrix=[[sum(r[i]*r[j] for r in X)+(alpha if i==j and i>0 else 0) for j in range(cols)] for i in range(cols)]
            rhs=[sum(r[i]*v for r,v in zip(X,y)) for i in range(cols)]
            coef=_solve(matrix,rhs)
            preds=[sum(a*b for a,b in zip(coef,[1.0]+row)) for row in xt]
            settings={"alpha":alpha,"coefficients":[round(v,8) for v in coef]}
        else:
            k=params.get("neighbors",5)
            if type(k) is not int or not 1<=k<=25:raise ValueError("KNN neighbors must be 1..25")
            preds=[]
            for row in xt:
                neighbors=sorted(((sum((a-b)**2 for a,b in zip(row,r)),idx) for idx,r in enumerate(x)),key=lambda z:z[0])[:k]
                preds.append(stats.fmean(y[i] for _,i in neighbors))
            settings={"neighbors":k,"distance":"euclidean"}
        return {"kind":"prediction", "model":kind,"settings":settings,"predictions":preds,
                "truth":[float(row[target]) for row in s["test"]], "target":target,"features":features,
                "train_count":len(s["train"]),"test_count":len(s["test"]),"origin":s["origin"],
                "preprocessing_stats":s["stats"]}
    if kind=="evaluate":
        if value["kind"]!="prediction":raise ValueError("Evaluation needs model predictions")
        pred=value["predictions"];truth=value["truth"]
        mae=stats.fmean(abs(a-b) for a,b in zip(pred,truth))
        rmse=math.sqrt(stats.fmean((a-b)**2 for a,b in zip(pred,truth)))
        mean=stats.fmean(truth);den=sum((x-mean)**2 for x in truth)
        r2=1-sum((a-b)**2 for a,b in zip(pred,truth))/den if den>1e-10 else None
        return {"kind":"metrics", "model":value["model"],"metrics":{"mae":round(mae,5),"rmse":round(rmse,5),"r2":round(r2,5) if r2 is not None else None},
                "target":value["target"],"features":value["features"],"train_count":value["train_count"],"test_count":value["test_count"],
                "origin":value["origin"], "preprocessing_stats":value["preprocessing_stats"],
                "preview":[{"actual":round(a,4),"predicted":round(b,4),"residual":round(a-b,4)} for a,b in zip(truth,pred)][:40],
                "model_settings":value.get("settings",{})}
    if kind=="spc":
        s=_split(value);target=s["target"]
        y=[r[target] for r in s["train"]];mu=stats.fmean(y);std=stats.pstdev(y)
        alerts=[{"index":i,"value":r[target]} for i,r in enumerate(s["test"]) if std>0 and abs(r[target]-mu)>3*std]
        return {"kind":"metrics","model":"training_baseline_spc","metrics":{"mean":round(mu,5),"std":round(std,5),"alert_count":len(alerts)},
                "target":target,"features":s["features"],"train_count":len(s["train"]),"test_count":len(s["test"]),
                "origin":s["origin"],"preview":alerts[:40]}
    if kind=="benchmark":
        if value["kind"]!="metrics":raise ValueError("Benchmark requires metrics")
        metric=params.get("metric","mae")
        if metric not in value["metrics"]:raise ValueError("Metric unavailable for benchmark")
        user_target=_number(params.get("site_target",42),-1e9,1e9,"Site-specific target")
        return {"kind":"report", "input":value,"site_comparison":{"metric":metric,"observed":value["metrics"][metric],"user_target":user_target,
                  "difference":round(value["metrics"][metric]-user_target,5),"reference_type":"USER_DEFINED_NOT_INDUSTRY_BENCHMARK"}}
    if kind=="report":
        if value["kind"] not in ("report","metrics"):raise ValueError("Report requires evaluated metrics")
        return {"kind":"report","input":value,"notes":["Demonstration analysis only. No live factory/PLC connection.",
                        "Test data and production data must be segregated by machine, product and shift.",
                        "No independently validated external industry benchmarks were fetched."]}
    raise ValueError("Unknown workflow node")


def run_graph(graph, *, rows=None, csv_text=None):
    if csv_text is not None:
        if rows is not None:raise ValueError("Provide only one external data source")
        rows=parse_csv_text(csv_text)
    nodes,inputs,order=validate_graph(graph)
    values={};outcomes=[]
    for key in order:
        n=nodes[key]
        try:
            val=_execute(n["type"],values[inputs[key][0]] if inputs[key] else None,n.get("params",{}),rows)
        except (ValueError,OverflowError,ZeroDivisionError) as e:
            raise ValueError(f"Node {key} ({n['type']}): {e}") from e
        values[key]=val
        if val["kind"]=="dataset":details={"rows":len(val["rows"]),"columns":list(val["rows"][0])[:20],
            "sample": [{k:v for k,v in list(r.items())[:9]} for r in val["rows"][:6]],
            "profile":val.get("profile") if n["type"]=="profile" else None}
        elif val["kind"]=="split":details={"train":len(val["train"]),"test":len(val["test"]),"features":val["features"],
            "train_preview":[{k:v for k,v in list(r.items())[:7]} for r in val["train"][:3]]}
        elif val["kind"]=="prediction":details={"model":val["model"],"train":val["train_count"],"test":val["test_count"]}
        elif val["kind"]=="metrics":details={"metrics":val["metrics"],"model":val["model"]}
        else:details={"report_ready":True,"site_comparison":val.get("site_comparison")}
        outcomes.append({"id":key,"type":n["type"],"status":"complete","details":details})
    results={key:values[key] for key in order if values[key]["kind"]=="metrics"}
    # Only expose metrics and bounded preview, never full rows or serialized models.
    return {"schema_version":"forgetwin-analytics-result-2","workflow_name":graph.get("name","Untitled")[:100],
            "execution":"OFFLINE_RESEARCH_ONLY","node_results":outcomes,"metrics":results,
            "reports":{key:values[key].get("site_comparison") for key in order if values[key]["kind"]=="report"},
            "benchmark_reference_metadata":BENCHMARK_DEFINITIONS,
            "model_comparison": comparison(results),
            "source_origin":"EXTERNAL_DATASET" if rows is not None else "SYNTHETIC_DEMO",
            "disclaimer":"Regression and screening only; no deployment to real equipment, no external benchmark feed."}


class WorkflowLibrary:
    """Atomic JSON workflow persistence, separate from simulation event history."""
    def __init__(self, db_path):
        self.path=Path(db_path).resolve().with_name("analytics_workflows_v014.json")
        self._lock=threading.RLock()

    def _load(self):
        if not self.path.exists():return {}
        data=json.loads(self.path.read_text("utf-8"))
        if not isinstance(data,dict):raise ValueError("Invalid workflow library")
        return data

    def list(self):
        with self._lock:
            return {"workflows":[{"id":k,"name":v["name"],"revision":v["revision"],"nodes":len(v["graph"]["nodes"])} for k,v in sorted(self._load().items())]}

    def get(self, workflow_id):
        if not isinstance(workflow_id,str) or not workflow_id.startswith("wf-") or len(workflow_id)>48:raise ValueError("Invalid workflow id")
        with self._lock:
            row=self._load().get(workflow_id)
            if row is None:raise ValueError("Workflow not found")
            return copy.deepcopy(row)

    def save(self, graph, workflow_id=None, expected_revision=None):
        validate_graph(graph)
        name=graph.get("name","")
        if not isinstance(name,str) or not 1<=len(name.strip())<=100:raise ValueError("Workflow name 1..100 characters")
        serialized=json.dumps(graph,ensure_ascii=False,allow_nan=False)
        if len(serialized)>100000:raise ValueError("Workflow too large")
        with self._lock:
            db=self._load()
            if workflow_id is None:
                if len(db)>=60:raise ValueError("Maximum 60 saved workflows")
                workflow_id="wf-"+uuid.uuid4().hex[:14];revision=1
            else:
                if workflow_id not in db:raise ValueError("Workflow id not found")
                if type(expected_revision) is not int or expected_revision!=db[workflow_id]["revision"]:raise ValueError("Workflow revision conflict")
                revision=expected_revision+1
            entry={"id":workflow_id,"name":name.strip(),"revision":revision,"graph":graph}
            db[workflow_id]=entry
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_name(self.path.name+".tmp")
            try:
                with temp.open("w",encoding="utf-8") as f:
                    json.dump(db,f,indent=2,ensure_ascii=False,allow_nan=False)
                    f.flush();os.fsync(f.fileno())
                os.replace(temp,self.path)
            finally:
                if temp.exists():temp.unlink()
            return {"id":workflow_id,"name":entry["name"],"revision":revision}

    def delete(self, workflow_id, expected_revision):
        with self._lock:
            db=self._load()
            if workflow_id not in db:raise ValueError("Workflow id not found")
            if type(expected_revision) is not int or db[workflow_id]["revision"]!=expected_revision:raise ValueError("Workflow revision conflict")
            del db[workflow_id]
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_name(self.path.name+".tmp")
            with temp.open("w",encoding="utf-8") as f:json.dump(db,f,indent=2)
            os.replace(temp,self.path)
            return {"deleted":workflow_id}
