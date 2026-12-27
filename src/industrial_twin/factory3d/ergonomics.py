"""Synthetic ergonomic *screening* for modular factory design.

No anthropometry library or medical assessment is used. Approximate proportional
reach/elbow envelopes are intentionally conservative visual planning aids, NOT
ISO 14738, RULA, REBA, NIOSH lifting equation, or EU workplace certification.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import argparse,json,math
from pathlib import Path

@dataclass(frozen=True)
class Worker:
    worker_id: str
    height_m: float = 1.72
    posture: str = 'standing'
    station_id: str = 'assembly_station'

@dataclass(frozen=True)
class Task:
    task_id: str
    surface_height_m: float = 0.95
    horizontal_reach_m: float = 0.35
    load_kg: float = 1.0
    repetitions_per_minute: float = 1.0
    shift_duration_h: float = 8.0


def evaluate(worker:Worker,task:Task)->dict:
    if not worker.worker_id or not worker.station_id:raise ValueError('worker_id and station_id required')
    if worker.posture not in ('standing','seated','walking'):
        raise ValueError('posture must be standing, seated or walking')
    for name,x,low,high in [('worker.height_m',worker.height_m,1.25,2.20),('task.surface_height_m',task.surface_height_m,.4,1.8),('task.horizontal_reach_m',task.horizontal_reach_m,0,1.5),('task.load_kg',task.load_kg,0,60),('task.repetitions_per_minute',task.repetitions_per_minute,0,120),('task.shift_duration_h',task.shift_duration_h,0,24)]:
        if not math.isfinite(x) or not low<=x<=high:raise ValueError(f'{name} out of screening bounds')
    # Dimensionless ratios are synthetic planning defaults, not population quantiles.
    neutral_reach=worker.height_m*.23
    estimated_max_reach=worker.height_m*.36
    estimated_elbow=worker.height_m*.62 if worker.posture != 'seated' else .45+worker.height_m*.17
    vertical_delta=task.surface_height_m-estimated_elbow
    flags=[]
    if task.horizontal_reach_m>estimated_max_reach:flags.append({'code':'EXTENDED_REACH_OUTSIDE_MODEL','priority':'high','suggestion':'Move task closer or redesign access'})
    elif task.horizontal_reach_m>neutral_reach:flags.append({'code':'REACH_BEYOND_NEUTRAL','priority':'review','suggestion':'Locate frequently used items within neutral reach'})
    if abs(vertical_delta)>.20:flags.append({'code':'WORK_HEIGHT_DEVIATION_LARGE','priority':'high','suggestion':'Adjust table/platform elevation for this simulated worker'})
    elif abs(vertical_delta)>.10:flags.append({'code':'WORK_HEIGHT_DEVIATION','priority':'review','suggestion':'Review work surface height and elbow alignment'})
    if task.load_kg>10:flags.append({'code':'LOAD_REQUIRES_FORMAL_REVIEW','priority':'high','suggestion':'Use proper manual handling assessment; consider lifting assistance'})
    elif task.load_kg>5:flags.append({'code':'LOAD_CAUTION','priority':'review','suggestion':'Review lifting frequency, grip and handling geometry'})
    if task.repetitions_per_minute>12:flags.append({'code':'HIGH_REPETITION','priority':'review','suggestion':'Evaluate repetition, recovery and force with a qualified assessor'})
    if task.shift_duration_h>6 and worker.posture=='standing':flags.append({'code':'PROLONGED_STANDING','priority':'review','suggestion':'Consider sit-stand variation, breaks and task rotation'})
    classification='needs ergonomic review' if any(f['priority']=='high' for f in flags) else ('review recommended' if flags else 'no model flags')
    return {
        'worker':asdict(worker), 'task':asdict(task),
        'computed':{
            'elbow_height_estimate_m':round(estimated_elbow,3),
            'near_reach_model_m':round(neutral_reach,3),
            'max_reach_model_m':round(estimated_max_reach,3),
            'task_to_elbow_height_delta_m':round(vertical_delta,3),
        },
        'classification':classification,'flags':flags,
        'source':'SYNTHETIC / ILLUSTRATIVE','validated':False,
        'warning':'Planning aid only; not ISO 14738, REBA, RULA or manual handling certification.'
    }

def report(workstations:list[dict])->dict:
    results=[]
    for row in workstations:
        if not isinstance(row,dict) or 'worker' not in row or 'task' not in row:
            raise ValueError('Each entry needs worker and task definitions')
        results.append(evaluate(Worker(**row['worker']),Task(**row['task'])))
    return {'report_schema':'forgetwin-ergonomic-screening-v1','source':'SIMULATED', 'assessments':results,
            'flagged_workstations':sum(bool(r['flags']) for r in results),'people_count':len(results),
            'disclaimer':'Not a validated ergonomic risk assessment; get qualified workplace evaluation before design approvals.'}

def main()->None:
    ap=argparse.ArgumentParser(description='ForgeTwin illustrative workstation reach/height screening')
    ap.add_argument('--input',type=Path,help='JSON array of {worker:{},task:{}} entries')
    ap.add_argument('--output',type=Path,help='write a JSON report to this file')
    a=ap.parse_args()
    if a.input:
        data=json.loads(a.input.read_text(encoding='utf-8'))
        if isinstance(data,dict) and 'workstations' in data:data=data['workstations']
    else:
        data=[{'worker':asdict(Worker('demo-worker-01')),'task':asdict(Task('demo-packing'))}]
    result=report(data)
    txt=json.dumps(result,indent=2)
    if a.output:a.output.write_text(txt,encoding='utf-8')
    else:print(txt)
if __name__=='__main__':main()
