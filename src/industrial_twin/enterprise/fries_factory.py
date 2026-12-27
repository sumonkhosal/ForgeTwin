"""Synthetic frozen French-fries plant planning demonstrator.

All yields, capacities, staffing multipliers, temperature trajectories and logistics
are EXAMPLE ASSUMPTIONS, not calibrated process/food-safety/industrial-control models.
Uses only Python's standard library. No physical control or biometric capabilities.
"""
from __future__ import annotations
import copy
import json
import math
import os
import random
import tempfile
import threading
from pathlib import Path

STAGES = (
    ("receiving", "Potato intake", "material", 5000, 1, .000, "Incoming bulk potatoes, hopper and weighbridge"),
    ("destone", "Destoner", "wet", 4400, 0, .014, "Remove stones and soil"),
    ("wash", "Drum washer", "wet", 4350, 0, .018, "Water jets and rotating wash drum"),
    ("grade", "Size grader", "sorting", 3900, 1, None, "Divert undersized and oversized potatoes"),
    ("peeler", "Steam peeler", "thermal", 3800, 0, .095, "Steam-peel vessel with peel waste diversion"),
    ("trim", "Inspection & trim", "manual", 3200, 3, .035, "Workers remove defects and residual peel"),
    ("cutter", "Water-knife cutter", "cutting", 3100, 1, .070, "Parametric cut size and blade block"),
    ("rinse", "Starch rinse", "wet", 3000, 0, .012, "Remove free starch from cut strips"),
    ("blanch", "Blancher", "thermal", 2900, 1, .018, "Illustrative temperature-controlled hot-water treatment"),
    ("dryer", "Air dryer", "thermal", 2650, 0, .085, "Surface-moisture removal via heated airflow"),
    ("fryer", "Par-fryer", "thermal", 2500, 1, .075, "Illustrative hot-oil process with evaporation and oil uptake"),
    ("deoil", "De-oiling", "wet", 2450, 0, .012, "Remove surface oil"),
    ("freezer", "IQF freezer", "cold", 2400, 1, .012, "Illustrative cold-air tunnel, not thermal-fluid validation"),
    ("optical_sort", "Optical sorting", "sorting", 2300, 2, .022, "Reject dark/short or out-of-spec strips"),
    ("bagger", "Weigh & bag", "packaging", 2150, 1, .009, "Fill and seal 2.5 kg example bags"),
    ("casepack", "Carton packing", "packaging", 2100, 2, .003, "Case forming and packing"),
    ("palletizer", "Palletizing", "logistics", 2050, 1, .000, "Stack sealed cartons on virtual pallets"),
    ("coldstore", "Frozen warehouse", "cold", 3500, 1, .000, "Frozen storage, scan and dispatch"),
)
NAMES = {r[0]: r[1] for r in STAGES}
THERMAL = {
    "blanch": {"target": 82.0, "min": 60., "max": 100., "initial": 69., "tau_s": 240., "alarm_delta": 6.},
    "dryer": {"target": 76.0, "min": 35., "max": 130., "initial": 48., "tau_s": 340., "alarm_delta": 10.},
    "fryer": {"target": 173.0, "min": 120., "max": 210., "initial": 150., "tau_s": 420., "alarm_delta": 8.},
    "freezer": {"target": -32.0, "min": -50., "max": -14., "initial": -19., "tau_s": 500., "alarm_delta": 8.},
    "coldstore": {"target": -20., "min": -32., "max": -8., "initial": -14., "tau_s": 700., "alarm_delta": 5.},
}
HALL = {"width_m": 60, "depth_m": 32, "height_m": 8}
LAYOUT = {}
for i, row in enumerate(STAGES):
    if i < 9:
        x,z = -24 + i*6, -7.5
    else:
        x,z = 24 - (i-9)*6, 2.5
    LAYOUT[row[0]] = {"x": float(x), "z": float(z), "yaw": 0 if i < 9 else 180}

EXAMPLE = {
    "raw_input_kg_h": 3200., "availability_pct": 88., "shift_hours": 8,
    "cut_mm": 10., "grade_min_mm": 46., "grade_max_mm": 102.,
    "conveyor_speed_mps": .55, "belt_width_m": 1.0, "bag_kg": 2.5,
    "forklift_count": 2, "forklift_speed_mps": .9, "autonomous_dispatch": True,
    "workers": {row[0]: row[4] for row in STAGES},
    "support_workers": {"quality": 2, "maintenance": 1, "sanitation": 2, "shift_lead": 1, "logistics": 1},
    "targets_c": {key: data["target"] for key, data in THERMAL.items()},
    "layout": copy.deepcopy(LAYOUT),
}


def _number(value, name: str, lower: float, upper: float):
    if type(value) not in (int,float) or not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"{name} must be finite in [{lower}, {upper}]")
    return float(value)


def validate(config):
    if not isinstance(config,dict) or set(config) != set(EXAMPLE):
        raise ValueError("Configuration keys must match schema forge-fries-v1")
    output = copy.deepcopy(config)
    for key, limits in {
        "raw_input_kg_h": (100,15000), "availability_pct": (20,100),
        "shift_hours": (1,24), "cut_mm": (6,20), "grade_min_mm": (25,85),
        "grade_max_mm": (50,155), "conveyor_speed_mps": (.05,2),
        "belt_width_m": (.4,2.5), "bag_kg": (.5,10),
        "forklift_speed_mps": (.1,2),
    }.items():
        output[key] = _number(config[key],key,*limits)
    if output["grade_min_mm"] >= output["grade_max_mm"]-5:
        raise ValueError("Grade minimum must be at least 5 mm less than maximum")
    if type(config["forklift_count"]) is not int or not 0 <= config["forklift_count"] <= 8:
        raise ValueError("forklift_count must be an integer 0..8")
    if type(config["autonomous_dispatch"]) is not bool:
        raise ValueError("autonomous_dispatch must be boolean")
    for collection, names, maximum in (("workers", NAMES, 12),("support_workers",EXAMPLE["support_workers"],20)):
        d = config[collection]
        if not isinstance(d,dict) or set(d)!=set(names):
            raise ValueError("Invalid staffing roles")
        for k,v in d.items():
            if type(v) is not int or not 0 <= v <= maximum:
                raise ValueError(f"{collection}.{k} must be integer 0..{maximum}")
    temps=config["targets_c"]
    if not isinstance(temps,dict) or set(temps)!=set(THERMAL):
        raise ValueError("Invalid temperature controller list")
    for k,v in temps.items():
        d=THERMAL[k];output["targets_c"][k]=_number(v,k,d['min'],d['max'])
    layout=config["layout"]
    if not isinstance(layout,dict) or set(layout)!=set(LAYOUT):
        raise ValueError("Invalid layout assets")
    for k,pose in layout.items():
        if not isinstance(pose,dict) or set(pose)!={"x","z","yaw"}:
            raise ValueError(f"Invalid pose for {k}")
        for coord, lo, hi in (("x",-27,27),("z",-13,13),("yaw",-360,360)):
            output["layout"][k][coord]=_number(pose[coord], f"{k}.{coord}",lo,hi)
    # Simple editable drawing-footprint test. Not a certified physical clearance check.
    for i,sid in enumerate(LAYOUT):
        p=output['layout'][sid]
        for other in list(LAYOUT)[i+1:]:
            q=output['layout'][other]
            if abs(p['x']-q['x']) < 4.4 and abs(p['z']-q['z']) < 3.1:
                raise ValueError(f'2D drawing footprints overlap: {sid} and {other}')
    return output


def potato_grade(min_mm, max_mm):
    """Synthetic deterministic size samples; cubic size weight approximates tuber mass."""
    rng=random.Random(2609)
    bins={"small":0.,"accepted":0.,"large":0.}
    for _ in range(2400):
        d=max(25.,min(145.,rng.gauss(77.,19.)))
        mass=(d/77.)**3
        key="small" if d<min_mm else "large" if d>max_mm else "accepted"
        bins[key]+=mass
    total=sum(bins.values())
    return {k:round(v/total,5) for k,v in bins.items()}


def effective_capacity(stage, capacity, needed, count, config):
    if needed==0:
        labor_factor=1.0
    elif count == 0:
        labor_factor=0.0 if stage in ('trim','optical_sort','bagger','casepack','palletizer') else .36
    elif count < needed:
        labor_factor=.40+.60*count/needed
    else:
        labor_factor=min(1.12,1+.035*(count-needed))
    # Conveyors are a simplified flow-rate proxy, not a real density/slip model.
    belt_ratio=min(1.25,config['conveyor_speed_mps']/.55)*min(1.25,config['belt_width_m']/1.0)
    if stage in ('receiving','wash','grade','cutter','rinse','optical_sort','bagger','casepack'):
        capacity *= belt_ratio
    if stage=='cutter':
        capacity *= max(.75,min(1.13,10./config['cut_mm']))
    if stage in ('casepack','palletizer','coldstore') and config['forklift_count']==0:
        capacity*=.30
    return round(capacity * labor_factor, 3)


def analyze(config, time_s=3600):
    c=validate(config)
    t=_number(time_s,'time_s',0,86400)
    gr=potato_grade(c['grade_min_mm'],c['grade_max_mm'])
    available=c['raw_input_kg_h']
    report=[]; losses={}; queues={}
    for sid,label,category,capacity,needed,loss,details in STAGES:
        cap=effective_capacity(sid,capacity,needed,c['workers'][sid],c)
        throughput=min(cap,available)
        queued=max(0., available-throughput)
        loss_fraction=1-gr['accepted'] if sid=='grade' else loss
        out=throughput*(1-loss_fraction)
        # Oil uptake on fryer contributes to finished product mass; water evaporates.
        oil_gain=throughput*.026 if sid=='fryer' else 0.
        out+=oil_gain
        report.append({"id":sid,"name":label,"category":category,"capacity_kg_h":round(cap,1),
            "input_kg_h":round(available,1),"processed_kg_h":round(throughput,1),
            "output_kg_h":round(out,1),"rejected_or_evaporated_kg_h":round(throughput-out+oil_gain,1),
            "oil_added_kg_h":round(oil_gain,1),"queued_kg_h":round(queued,1),
            "utilization_pct":round(100*throughput/cap,1) if cap else 0,
            "workers":c['workers'][sid],"minimum_workers":needed,"details":details,
            "temperature_c":round(thermal_temperature(sid,c['targets_c'][sid],t),1) if sid in THERMAL else None,
            "target_c":c['targets_c'].get(sid)})
        losses[sid]=throughput-out+oil_gain
        queues[sid]=queued
        available=out
    output_kg_h=available
    total_staff=sum(c['workers'].values())+sum(c['support_workers'].values())
    labor_floor=sum(stage[4] for stage in STAGES) + sum(EXAMPLE['support_workers'].values())
    productive_hours=c['shift_hours']*c['availability_pct']/100.
    shift_kg=output_kg_h*productive_hours
    bag_count=shift_kg/c['bag_kg']
    carton_count=bag_count/8  # Illustrative packout assumption: eight bags per case.
    pallet_count=carton_count/40  # Illustrative packout assumption: 40 cartons per pallet.
    fleet_cap=c['forklift_count']*7.5*productive_hours  # Example mission ceiling per hour.
    warnings=[]
    if total_staff<labor_floor:warnings.append('Below configured example baseline staffing; assess workload and required supervision.')
    if fleet_cap < pallet_count:warnings.append('Pallet demand exceeds the illustrative forklift dispatch capacity.')
    if c['cut_mm'] < 8:warnings.append('Thin-strip cutter capacity is illustrative; actual tooling and yield require validation.')
    if gr['accepted'] < .65:warnings.append('Selected grade limits reject a high fraction of synthetic potato sizes.')
    if t < 1200:warnings.append('Thermal controller values are startup transients, not steady-state conditions.')
    for r in report:
        if r['temperature_c'] is not None and abs(r['temperature_c']-r['target_c']) > THERMAL[r['id']]['alarm_delta']:
            warnings.append(f"Synthetic temperature deviation at {r['name']}.")
    # Synthetic cross-check example: virtual sensors may disagree by an injected missed RFID read.
    expected_pallets=math.ceil(pallet_count)
    missed_tags=1 if expected_pallets >= 10 else 0
    anchors=[(-25.,14.),(0.,14.),(25.,14.)]
    vehicle_position=(-18.,10.5)
    laser_ranges=[round(math.hypot(vehicle_position[0]-x,vehicle_position[1]-z),2) for x,z in anchors]
    sensor_audit={"origin":"SIMULATED","camera_count_pallets":expected_pallets,
        "rfid_read_pallets":expected_pallets-missed_tags,"missing_virtual_rfid_reads":missed_tags,
        "carton_photoeye_count":math.floor(carton_count),
        "laser_reflector_anchors_m":[list(x) for x in anchors],
        "example_vehicle_true_pose_m":list(vehicle_position),"synthetic_laser_ranges_m":laser_ranges,
        "range_model":"exact geometric example, not estimated localization",
        "note":"One missed RFID tag is intentionally simulated when there are >=10 pallets. This is not independent sensor validation."}
    queues_total=sum(queues.values())
    bottlenecks=sorted(report,key=lambda r: (-r['utilization_pct'],r['capacity_kg_h']))[:4]
    return {"schema_version":"forge-fries-v1","origin":"SIMULATED","validated_food_process":False,
        "time_s":t,"config":c,"grading":gr,"stages":report,
        "summary":{"raw_kg_h":round(c['raw_input_kg_h'],1),"finished_kg_h":round(output_kg_h,1),
            "raw_to_finished_pct":round(output_kg_h/c['raw_input_kg_h']*100,1),
            "finished_kg_per_shift":round(shift_kg,0),"bags_per_shift":math.floor(bag_count),
            "cartons_per_shift":math.floor(carton_count),"pallets_per_shift":round(pallet_count,1),
            "assigned_workers":total_staff,"reference_staff":labor_floor,
            "staffing_shortfall":sum(max(0,st[4]-c['workers'][st[0]]) for st in STAGES),
            "suggested_relief_fte_per_shift":math.ceil(total_staff*.15),
            "queued_mass_kg_h":round(queues_total,1),
            "forklift_missions_available_shift":round(fleet_cap,1),
            "forklift_missions_required_shift":round(pallet_count,1),
            "bottleneck_assets":[r['id'] for r in bottlenecks]},
        "warnings":warnings,"sensor_audit":sensor_audit,
        "assumptions":["Steady-state average mass-flow approximation; no validated transient CFD or heat transfer",
            "Nominal capacities, loss factors, potato distribution, shift uptime and labor coefficients are invented pilot inputs",
            "Oil uptake is a positive mass input; removed mass includes wet waste and evaporation",
            "Forklift productivity uses example missions/hour, not collision-validated autonomy",
            "Temperature controllers are first-order visual examples, not HACCP setpoint recommendations",
            "Staffing totals are scenario planning values; work-rest schedules and legal requirements are not certified"]}


def thermal_temperature(stage, target, time_s):
    data=THERMAL[stage]
    # Closed-loop first-order approach with deterministic load disturbance; no physically accurate heat transfer.
    t=float(time_s)
    ramp=target+(data['initial']-target)*math.exp(-t/data['tau_s'])
    disturbance=.6*math.sin(t/360.+len(stage))*(1-math.exp(-t/1000.))
    return ramp+disturbance


def compare_scenarios(config):
    c=validate(config)
    scenarios={
        "Current setup":c,
        "More intake":{**copy.deepcopy(c),"raw_input_kg_h":min(15000,c['raw_input_kg_h']*1.25)},
        "Faster conveyors":{**copy.deepcopy(c),"conveyor_speed_mps":min(2,c['conveyor_speed_mps']*1.25)},
        "Extra trim workers":{**copy.deepcopy(c),"workers":{**c['workers'],"trim":min(12,c['workers']['trim']+2)}},
        "Additional packaging":{**copy.deepcopy(c),"workers":{**c['workers'],"casepack":min(12,c['workers']['casepack']+2),"bagger":min(12,c['workers']['bagger']+1)}},
    }
    return [{"name":name,"summary":analyze(case,3600)['summary']} for name,case in scenarios.items()]


def staffing_study(config, budget=5):
    c=validate(config)
    if type(budget) is not int or not 0<=budget<=30:raise ValueError('staff budget must be integer 0..30')
    initial=analyze(c)['summary']['finished_kg_h']
    choices=[]
    for i in range(budget):
        now=analyze(c)['summary']['finished_kg_h']
        possibilities=[]
        for sid in NAMES:
            if c['workers'][sid] >= 12:continue
            cp=copy.deepcopy(c);cp['workers'][sid]+=1
            candidate=analyze(cp)['summary']['finished_kg_h']
            possibilities.append((candidate-now,sid,candidate))
        if not possibilities:break
        gain,sid,throughput=sorted(possibilities,key=lambda x:(-x[0],x[1]))[0]
        if gain<=.0001:break
        c['workers'][sid]+=1
        choices.append({"station_id":sid,"name":NAMES[sid],"increment_kg_h":round(gain,1),"new_station_workers":c['workers'][sid]})
    final=analyze(c)['summary']['finished_kg_h']
    return {"origin":"SIMULATED","method":"greedy_one_worker_marginal_gain; not globally optimal",
        "initial_kg_h":initial,"result_kg_h":final,"added_workers":len(choices),"actions":choices,
        "recommended_workers":c['workers'],"warnings":["Do not use this as a legal workforce minimum or personnel safety assessment."]}


class FriesWorkspace:
    def __init__(self, db_path):
        self.lock=threading.RLock()
        self.path=None if db_path==':memory:' else Path(str(db_path)+'.fries.json')
        self.revision=1
        self.config=copy.deepcopy(EXAMPLE)
        if self.path and self.path.exists():
            doc=json.loads(self.path.read_text('utf-8'))
            self.config=validate(doc['config'])
            self.revision=int(doc['revision'])

    def scene(self, t=3600):
        with self.lock:
            out=analyze(self.config,t)
            out['revision']=self.revision
            out['hall']=copy.deepcopy(HALL)
            out['work_zones']=[{"id":s[0],"position":self.config['layout'][s[0]],"workers":self.config['workers'][s[0]]} for s in STAGES]
            out['equipment_source']='PROCEDURAL_GENERIC'
            out['biometric_recognition']=False
            out['physical_control_enabled']=False
            return out

    def save(self, config, expected_revision):
        candidate=validate(config)
        with self.lock:
            if type(expected_revision) is not int or expected_revision!=self.revision:
                raise ValueError('Fries factory revision conflict; reload before saving')
            newrev=self.revision+1
            if self.path:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix='.forgetwin-fries-',suffix='.json')
                try:
                    with os.fdopen(fd,'w',encoding='utf-8') as f:
                        json.dump({'schema_version':'forge-fries-v1','revision':newrev,'config':candidate},f,indent=2,allow_nan=False)
                        f.flush();os.fsync(f.fileno())
                    os.replace(tmp,self.path)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
            self.revision=newrev
            self.config=candidate
            return self.scene()

    def reset(self, expected_revision):
        return self.save(copy.deepcopy(EXAMPLE),expected_revision)
