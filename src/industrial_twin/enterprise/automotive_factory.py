"""Fictional BMW-themed automotive assembly demonstration for ForgeTwin.

NOT BMW production information, OEM geometry, machine timing or safety evidence.
All machines, cycle assumptions, car bodies, welding effects and transfer motions
are procedural visual illustrations. Standard library only, no hardware endpoints.
"""
from __future__ import annotations
import copy
import json
import math
import os
import tempfile
import threading
from pathlib import Path

SCHEMA = 'forgetwin-automotive-example-v1'
# Vehicle flow uses a serpentine production layout in a 100 x 48 m virtual hall.
# Each stage position is local to the drawing; dimensions are fictional.
STATIONS = [
    ('BS-10','Body panel staging','body',-41,-10,92,1,'Panels and body-side fixture loading'),
    ('BS-20','Underbody welding','body',-31,-10,108,4,'Four robot arms perform simulated spot-weld poses'),
    ('BS-30','Side-wall joining','body',-21,-10,112,4,'Side-wall positioning and spot joining'),
    ('BS-40','Roof framing','body',-11,-10,98,3,'Roof jig and robot reach sequence'),
    ('BS-50','Body inspection','body',-1,-10,76,1,'Schematic robot inspection and dimensional checks'),
    ('PT-10','Paint preparation','paint',11,-10,115,0,'Enclosed pretreatment booth; no fluid simulation'),
    ('PT-20','Paint & cure','paint',25,-10,144,2,'Closed paint booth and curing-tunnel illustration'),
    ('GA-10','Body transfer','assembly',35,8,74,1,'Overhead carrier loads painted car body'),
    ('GA-20','Door installation','assembly',23,8,115,2,'Door handling and assembly fixtures'),
    ('GA-30','Interior installation','assembly',11,8,124,2,'Dashboard and interior assembly'),
    ('GA-40','Powertrain marriage','assembly',-1,8,138,2,'Underbody powertrain lift demonstration'),
    ('GA-50','Wheel & final assembly','assembly',-13,8,130,2,'Wheels, seats and final assembly proxies'),
    ('FT-10','End-of-line testing','testing',-27,8,105,0,'Rolling test and quality gate'),
]
# Total 24 robot instances, including paint robots; limited to illustrative proxy arms.
assert sum(s[6] for s in STATIONS) == 24
HALL = {'width_m': 100., 'depth_m': 48., 'height_m': 12.}
CONVEYOR_SEGMENTS = 14
FIXTURE_COUNT = 18
STATION_IDS = [r[0] for r in STATIONS]
CATEGORIES = {'body': 'Body shop', 'paint': 'Paint shop', 'assembly': 'General assembly', 'testing': 'Final test'}
DEFAULT = {
    'schema_version': SCHEMA,
    'plant_name': 'BMW-inspired Automotive Assembly · fictional demonstration',
    'line_speed_mps': 0.25,
    'availability_pct': 88.,
    'shift_hours': 8.,
    'vehicles_in_view': 9,
    'station_cycle_s': {r[0]: float(r[5]) for r in STATIONS},
    'robot_speed_pct': 80.,
    'paint_enabled': True,
}

def _number(v, name, lo, hi):
    if type(v) not in (float, int) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f'{name} must be finite between {lo} and {hi}')
    return float(v)


def validate(config):
    if not isinstance(config, dict) or set(config) != set(DEFAULT):
        raise ValueError('Invalid automotive configuration schema')
    if config.get('schema_version') != SCHEMA:
        raise ValueError('Unsupported automotive schema version')
    if type(config['plant_name']) is not str or not 1 <= len(config['plant_name']) <= 90:
        raise ValueError('Invalid example plant name')
    if type(config['paint_enabled']) is not bool:
        raise ValueError('paint_enabled must be boolean')
    if type(config['vehicles_in_view']) is not int or not 1 <= config['vehicles_in_view'] <= 20:
        raise ValueError('vehicles_in_view must be integer 1..20')
    for key, lo, hi in [('line_speed_mps',.02,1.5),('availability_pct',10,100),
                        ('shift_hours',1,24),('robot_speed_pct',10,100)]:
        _number(config[key],key,lo,hi)
    if not isinstance(config['station_cycle_s'],dict) or set(config['station_cycle_s']) != set(STATION_IDS):
        raise ValueError('Station-cycle map does not match installed workcells')
    for sid, sec in config['station_cycle_s'].items():
        _number(sec, f'cycle time {sid}', 15, 600)
    return copy.deepcopy(config)


def analyze(config=None, *, time_s=360., revision=1):
    config=validate(config if config is not None else DEFAULT)
    t=_number(time_s,'time_s',0,86400)
    # Process-time ceilings are capacity estimates, not discrete-event physical models.
    cycle={k: float(v) for k,v in config['station_cycle_s'].items()}
    if not config['paint_enabled']:
        # Full car assembly is not feasible when the example paint process is disabled.
        effective=0.
    else:
        effective=max(cycle.values())
    takt_s=effective if effective else None
    nominal_hr=3600./takt_s if takt_s else 0.
    output_hr=nominal_hr*config['availability_pct']/100.
    stages=[]
    cumulative=0.
    for sid,name,category,x,z,original,nrobots,details in STATIONS:
        duration=cycle[sid]
        stages.append({'id':sid,'name':name,'category':category,'category_label':CATEGORIES[category],
                       'x_m':x,'z_m':z,'nominal_s':original,'cycle_s':duration,'robots':nrobots,
                       'utilization_pct':round(100*duration/takt_s,1) if takt_s else 0.,
                       'offset_s':round(cumulative,3),'end_s':round(cumulative+duration,3),
                       'details':details})
        cumulative+=duration
    task_total=cumulative
    report={
        'schema_version':SCHEMA,'origin':'SIMULATED_FICTIONAL_BMW_THEMED_EXAMPLE',
        'revision':revision,'time_s':round(t,3),'config':config,'hall':copy.deepcopy(HALL),
        'stations':stages,
        'production':{'bottleneck_station_ids':[s['id'] for s in stages if takt_s and abs(s['cycle_s']-takt_s)<1e-6],
                      'nominal_takt_s':takt_s,'line_lead_time_s':round(task_total,2),
                      'nominal_vehicles_per_hour':round(nominal_hr,2),
                      'available_vehicles_per_hour':round(output_hr,2),
                      'shift_vehicles_estimate':round(output_hr*config['shift_hours'],1),
                      'robots':24,'conveyor_segments':CONVEYOR_SEGMENTS,'virtual_fixtures':FIXTURE_COUNT,
                      'cars_completed_model':max(0,int((t-task_total)/takt_s)+1) if takt_s and t>=task_total else 0},
        'warnings':['This is a fictional BMW-themed teaching model, not a digital twin of a BMW facility.',
                    'Robot motions and vehicle conveyors are procedural animations, not synchronized OEM motion.',
                    'Cycle time and throughput estimates use an idealized bottleneck model; no discrete event validation.',
                    'Workcell safety, welding, paint ventilation, vehicle assembly and robot clearances are unvalidated.']
    }
    if not config['paint_enabled']:
        report['warnings'].append('Paint shop disabled: example full-line throughput is zero.')
    if config['line_speed_mps']<.12:
        report['warnings'].append('Low conveyor speed: the simple takt estimate does not model transfer delays; verify bottlenecks separately.')
    return report


class AutomotiveWorkspace:
    def __init__(self, db_path):
        self.lock=threading.RLock()
        self.path=None if db_path==':memory:' else Path(str(db_path)+'.automotive-v049.json')
        self.revision=1
        self.config=copy.deepcopy(DEFAULT)
        if self.path and self.path.exists():
            record=json.loads(self.path.read_text('utf-8'))
            self.config=validate(record['config'])
            self.revision=int(record['revision'])

    def scene(self,time_s=360):
        with self.lock:
            return analyze(copy.deepcopy(self.config),time_s=time_s,revision=self.revision)

    def save(self,config,expected_revision):
        validated=validate(config)
        with self.lock:
            if type(expected_revision) is not int or expected_revision!=self.revision:
                raise ValueError('Automotive revision conflict: reload before saving')
            record={'schema_version':SCHEMA,'config':validated,'revision':self.revision+1}
            if self.path:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                fd,name=tempfile.mkstemp(prefix='.automotive-',suffix='.json',dir=self.path.parent)
                try:
                    with os.fdopen(fd,'w',encoding='utf-8') as file:
                        json.dump(record,file,indent=2,allow_nan=False)
                        file.flush();os.fsync(file.fileno())
                    os.replace(name,self.path)
                finally:
                    if os.path.exists(name):os.unlink(name)
            self.config=validated
            self.revision+=1
        return self.scene()

    def reset(self,expected_revision):
        return self.save(copy.deepcopy(DEFAULT),expected_revision)
