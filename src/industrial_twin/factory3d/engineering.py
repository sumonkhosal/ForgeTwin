"""ForgeTwin 0.6 engineering demonstration: discrete lots, virtual PID, staffing,
route validation and CAD metadata. None of these models are validated plant models.
No physical controller interface, vision identification, or safety functions.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from collections import defaultdict
from heapq import heappush, heappop
from math import ceil, exp, isfinite
import copy, json, math
from typing import Any
from industrial_twin.enterprise.fries_factory import STAGES, EXAMPLE, analyze, validate

SCHEMA_VERSION = 'forgetwin-engineering-v2'

# Hypothetical equipment; no manufacturer-specific claim and no vendor assets.
EQUIPMENT = {
    'washer': {'label':'Industrial drum washer','type':'WET_PROCESS','dimensions_m':[4.0,2.4,2.9], 'axes':['drum_rotation'], 'parameters':{'feed_kg_h':[500,6500],'drum_rpm':[3,35],'spray_l_min':[40,800]}, 'geometry':'washer.glb'},
    'grader': {'label':'Roller size grader','type':'SORTER','dimensions_m':[5.0,2.4,2.1],'axes':['roller_rotation'],'parameters':{'min_diameter_mm':[25,85],'max_diameter_mm':[50,155]},'geometry':'grader.glb'},
    'cutter': {'label':'Water knife cutter','type':'CUTTING','dimensions_m':[3.4,2.3,2.7],'axes':['knife_index'],'parameters':{'strip_mm':[6,20],'feed_kg_h':[300,5000]},'geometry':'cutter.glb'},
    'blancher': {'label':'Industrial blancher','type':'THERMAL','dimensions_m':[6.0,2.7,3.1],'axes':['belt_drive'],'parameters':{'target_c':[60,100],'residence_s':[50,480]},'geometry':'blancher.glb'},
    'fryer': {'label':'Continuous par-fryer','type':'THERMAL','dimensions_m':[7.0,2.8,3.1],'axes':['belt_drive'],'parameters':{'target_c':[120,210],'residence_s':[15,240]},'geometry':'fryer.glb'},
    'freezer': {'label':'IQF freezing tunnel','type':'COLD','dimensions_m':[8.0,3.0,3.8],'axes':['freezer_belt'],'parameters':{'target_c':[-50,-14],'residence_s':[300,1800]},'geometry':'freezer.glb'},
    'bagger': {'label':'Vertical bagger and weigher','type':'PACKING','dimensions_m':[3.0,2.7,3.8],'axes':['fill_gate','film_feed'],'parameters':{'bag_kg':[0.5,10],'bags_per_min':[6,100]},'geometry':'bagger.glb'},
    'palletizer': {'label':'Robotic palletizer','type':'ROBOTICS','dimensions_m':[4.0,4.0,4.5],'axes':['joint_1','joint_2','joint_3','joint_4','joint_5','joint_6'],'parameters':{'cartons_per_min':[1,40]},'geometry':'palletizer.glb'},
    'cobot': {'label':'Generic 6-axis collaborative arm','type':'ROBOTICS','dimensions_m':[1.0,1.0,1.4],'axes':[f'joint_{i}' for i in range(1,7)],'parameters':{'joint_speed_scale':[0.05,1]},'geometry':'cobot.glb'},
    'forklift': {'label':'Generic automated pallet transport','type':'VEHICLE','dimensions_m':[3.0,1.4,2.5],'axes':['steer','drive','lift'],'parameters':{'speed_mps':[0.1,2.0],'lift_m':[0.0,2.0]},'geometry':'forklift.glb'},
    'cnc': {'label':'3-axis enclosed machining center','type':'MACHINE_TOOL','dimensions_m':[3.5,2.9,3.1],'axes':['X','Y','Z','tool_change'],'parameters':{'spindle_rpm':[0,18000],'feed_mm_min':[1,6000],'tool_index':[0,12]},'geometry':'cnc.glb'},
}
# Vendor cobots can be imported from approved URDF/GLB packages later.
COBOT_PROFILES = {
    'generic_small':{'reach_m':0.75,'payload_kg':3.0,'joint_count':6,'model':'generic demonstrator; not a manufacturer robot'},
    'generic_medium':{'reach_m':1.2,'payload_kg':10.0,'joint_count':6,'model':'generic demonstrator; not a manufacturer robot'},
    'generic_large':{'reach_m':1.5,'payload_kg':16.0,'joint_count':6,'model':'generic demonstrator; not a manufacturer robot'},
}

@dataclass
class PIDController:
    kp:float=1.2
    ki:float=0.04
    kd:float=0.05
    minimum:float=0.0
    maximum:float=100.0
    integral:float=0.0
    previous_error:float|None=None
    def step(self,target:float,measured:float,dt_s:float)->float:
        if not all(isfinite(float(v)) for v in [target,measured,dt_s]) or dt_s<=0:
            raise ValueError('Invalid PID observation or time step')
        err=target-measured
        derivative=0 if self.previous_error is None else (err-self.previous_error)/dt_s
        proposed=self.integral+err*dt_s
        raw=self.kp*err+self.ki*proposed+self.kd*derivative
        # Conditional integration anti-windup
        if self.minimum<raw<self.maximum or (raw>=self.maximum and err<0) or (raw<=self.minimum and err>0):
            self.integral=proposed
        self.previous_error=err
        return max(self.minimum,min(self.maximum,self.kp*err+self.ki*self.integral+self.kd*derivative))


def thermal_pid_demo(target_c:float, initial_c:float, seconds:int=240,
                    ambient_c:float=20., load:float=0.15, cooling:bool=False):
    """Normalized thermal controller illustration; not a calibrated heat model.
    Heater can heat; cooling can cool. Returns trace and a visible setpoint error.
    """
    if seconds<1 or seconds>7200 or not all(isfinite(v) for v in [target_c,initial_c,ambient_c,load]):
        raise ValueError('Invalid thermal input')
    if not 0<=load<=1: raise ValueError('load must lie in [0, 1]')
    ctrl=PIDController(kp=2.0,ki=.025,kd=.04)
    measured=float(initial_c)
    history=[]
    for sec in range(seconds+1):
        error=(target_c-measured)*(-1 if cooling else 1)
        power=ctrl.step(max(0.,error),0.,1.)  # positive demand only
        environment=(ambient_c-measured)*.012
        heater=(-1 if cooling else 1)*power*.10
        process=-load*.07 if not cooling else load*.05
        measured+=environment+heater+process
        if sec%max(1,seconds//120)==0 or sec==seconds:
            history.append({'t_s':sec,'actual_c':round(measured,3),'target_c':target_c,'actuator_pct':round(power,2)})
    return {'origin':'SIMULATED','validated_thermal_model':False,'samples':history,
            'final_error_c':round(target_c-measured,3),
            'note':'Demonstrator PID and single lumped thermal state only; not food safety or a heat-transfer solver'}


def staffing_model(config:dict, demand_scale:float=1.0,shift_hours:float=8.,
                   break_minutes:int=45, walking_fraction:float=.09):
    """Deterministic staffing planning using disclosed synthetic task-rate assumptions.
    Every task is considered independently; shared duties require a real time study.
    """
    c=validate(config)
    if not .25<=demand_scale<=2 or not 1<=shift_hours<=12 or not 0<=break_minutes<=120 or not 0<=walking_fraction<=.5:
        raise ValueError('Invalid staffing assumptions')
    net=max(.01,(shift_hours*60-break_minutes)/(shift_hours*60)*(1-walking_fraction))
    stages=[]
    for sid,_,_,_,staff,_,_ in STAGES:
        if staff==0: continue
        # Workload from initial scenario staffing, not measured work content
        demand=staff*demand_scale
        required=ceil(demand/net-1e-12)
        allocated=c['workers'][sid]
        stages.append({'id':sid,'nominal_workers':staff,'required_workers':required,
                       'assigned_workers':allocated,'shortfall':max(0,required-allocated),
                       'utilization_pct':round(100*demand/max(1,allocated*net),1)})
    support=sum(c['support_workers'].values())
    result={'origin':'SIMULATED','method':'simplified deterministic staff-hours',
            'workers_required_on_process':sum(s['required_workers'] for s in stages),
            'workers_assigned_on_process':sum(c['workers'].values()),
            'support_workers_assigned':support,'total_required_including_assigned_support':sum(s['required_workers'] for s in stages)+support,
            'coverage_fraction':round(net,4),'stages':stages,
            'assumptions':{'demand_scale':demand_scale,'shift_hours':shift_hours,'break_minutes':break_minutes,'walking_fraction':walking_fraction},
            'warning':'Illustrative only; no validated task-time study, worker fatigue model or legal staffing assessment'}
    return result


def discrete_shift(config:dict,hours:float=1.0,batch_kg:float=100.,max_events:int=10000):
    """Batch-based deterministic discrete-event process with station serial resources.

    Does not simulate thermodynamic flows or deadlock. Tracks provenance of each lot,
    mass removed by station and illustrative oil addition. Capital/packing not included.
    """
    c=validate(config)
    if not .1<=hours<=12 or not 1<=batch_kg<=500 or not 10<=max_events<=100000:
        raise ValueError('Invalid discrete shift parameters')
    horizon=hours*3600
    stats=analyze(c)['stages']; ids=[r['id'] for r in stats]
    caps={r['id']:r['capacity_kg_h'] for r in stats}
    loss={r['id']:max(0,(r['processed_kg_h']-r['output_kg_h']+r['oil_added_kg_h'])/max(1,r['processed_kg_h'])) for r in stats}
    # The static mass-flow report's grade fraction is also used here; disclose approximation.
    oil={'fryer':.026}
    available_at={sid:0. for sid in ids}
    queue=[]; events=[]; created=[]; finished=[]; removed=0.; added=0.; latest={}; latest={}
    requested_batches=int(horizon*c['raw_input_kg_h']/3600/batch_kg)
    n_batches=min(500,requested_batches)
    for i in range(n_batches):
        t=i*batch_kg/c['raw_input_kg_h']*3600
        lot={'id':f'PT-{i+1:04d}','mass_kg':batch_kg,'history':[]}
        created.append(lot['id'])
        heappush(queue,(t,0,i,lot))
    while queue and len(events)<max_events:
        arrival,stage_index,index,lot=heappop(queue)
        if arrival>horizon:break
        sid=ids[stage_index]; cap=caps[sid]
        if cap<=0:continue
        start=max(arrival,available_at[sid]); duration=lot['mass_kg']/cap*3600
        end=start+duration
        if end>horizon:continue
        available_at[sid]=end
        before=lot['mass_kg']; waste=before*loss[sid]; oil_mass=before*oil.get(sid,0.)
        after=max(0.,before-waste+oil_mass)
        removed+=waste;added+=oil_mass
        lot['mass_kg']=after;latest[lot['id']]=after;lot['history'].append([sid,round(start,2),round(end,2),round(after,3)])
        events.append({'event_id':f'E-{len(events)+1:06d}','lot_id':lot['id'],'station':sid,'t_start_s':round(start,3),
                       't_end_s':round(end,3),'input_kg':round(before,4),'output_kg':round(after,4),
                       'waste_kg':round(waste,4),'added_oil_kg':round(oil_mass,4)})
        if stage_index+1<len(ids):
            heappush(queue,(end,stage_index+1,index,lot))
        else:finished.append({'lot_id':lot['id'],'mass_kg':round(after,4),'finished_at_s':round(end,3)})
    # The inventory balance is based on material at its *latest* stage, including lots not yet complete.
    # Preserve full precision in the ledger; rounded event fields are display only.

    active_mass=sum(latest.get(i,batch_kg) for i in created)
    input_mass=n_batches*batch_kg
    residual=round(input_mass+added-removed-active_mass,5)
    return {'schema_version':SCHEMA_VERSION,'origin':'SIMULATED','validation_status':'illustrative, uncalibrated',
            'hours':hours,'batch_kg':batch_kg,'input_kg':round(input_mass,4),
            'finished_kg':round(sum(f['mass_kg'] for f in finished),4),
            'wip_and_unstarted_kg':round(active_mass-sum(f['mass_kg'] for f in finished),4),
            'removed_kg':round(removed,4),'added_oil_kg':round(added,4),
            'mass_balance_residual_kg':residual,'events':events,'completed_lots':finished,
            'truncated':(requested_batches>n_batches) or (bool(queue) and len(events)>=max_events),
            'unmodeled_arrivals_kg':round((requested_batches-n_batches)*batch_kg,4),
            'note':'Serial lumped resource capacities; batch transport instant; no real machine calibration or food processing safety limits'}


def equipment_catalog():
    return {'schema_version':SCHEMA_VERSION,'origin':'ORIGINAL_GENERIC_ASSETS',
            'units':'SI_m_kg_s_C','equipment':copy.deepcopy(EQUIPMENT),
            'cobot_profiles':copy.deepcopy(COBOT_PROFILES),
            'cad_policy':'Only internally generated placeholder meshes are shipped; vendor GLB/STEP require rights review. STEP->GLB via separate FreeCAD/Blender pipeline.'}


def engineering_report(config:dict):
    c=validate(config)
    return {'schema_version':SCHEMA_VERSION,'origin':'SIMULATED',
            'mass_flow':analyze(c),'staffing':staffing_model(c),
            'discrete_hour':discrete_shift(c,hours=1.,batch_kg=100.,max_events=10000),
            'thermal':{k:thermal_pid_demo(v,20 if v>20 else 0,seconds=360,cooling=v<20) for k,v in c['targets_c'].items()},
            'equipment':equipment_catalog(),
            'limitations':['Original vendor CAD missing','No verified collision-safe cobot trajectories',
                'No certified AGV navigation','No real hardware or safety PLC connectivity',
                'Uncalibrated food process, temperature and staffing outputs']}
