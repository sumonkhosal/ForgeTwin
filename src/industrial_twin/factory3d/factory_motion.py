"""Shared study-only robot/axis/factory motion timeline (ForgeTwin v0.45).

Compiles validated v0.44 station programs and optional v0.31 external-axis
studies to *absolute simulation seconds*. It does not calculate factory-wide
collision or produce controller-ready trajectories. Factory and station axes
remain explicitly mapped: station Z-up -> factory Y-up.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .unified_station import default_station, validate_station, evaluate, schedule_tasks, world_poses
from industrial_twin.robotics.external_axis import study as external_axis_study, demo_study

SCHEMA='forgetwin-factory-motion-v045-1'
MAX_SAMPLES=12000


def _id(x,field):
    if not isinstance(x,str) or not 1<=len(x)<=64 or any(ord(c)<33 or ord(c)>126 for c in x):
        raise ValueError('Invalid '+field)
    return x


def _xyz(value,field):
    if not isinstance(value,list) or len(value)!=3:raise ValueError(field+' must be a 3-vector')
    try: v=[float(x) if not isinstance(x,bool) else float('nan') for x in value]
    except (TypeError,ValueError):raise ValueError(field+' must contain numbers') from None
    if not all(math.isfinite(x) and abs(x)<=10 for x in v):raise ValueError(field+' coordinate outside ±10 m')
    return v


def _finite(value,field,minimum,maximum):
    if isinstance(value,bool):raise ValueError(field+' must be a number')
    try: num=float(value)
    except (ValueError,TypeError):raise ValueError(field+' must be a number') from None
    if not math.isfinite(num) or not minimum<=num<=maximum:raise ValueError(field+' outside range')
    return num


def demo():
    st=default_station()
    return {'station':st,'factory_origin_m':[-3.,0.,2.],
            'task_programs':{'task_a':'main_a'},'axis_studies':[],
            'note':'Synthetic example: one robot and a schedule event; add an external-axis demo for a separate coordinated study.'}


def _normalized_samples(trace, offset, origin):
    out=[];prev=-1.0
    for source in trace:
        t=_finite(source.get('t_s'), 'trajectory time',0,100000)
        if t<prev:raise ValueError('Non-monotonic source trajectory')
        prev=t
        points=source.get('link_points_world_m')
        if not isinstance(points,list) or not 2<=len(points)<=30:
            raise ValueError('Missing articulated link points')
        joints=source.get('joints_rad')
        if not isinstance(joints,list) or len(joints)!=6:raise ValueError('Trajectory requires six joint angles')
        qq=[_finite(j,'joint angle',-7,7) for j in joints]
        base=source.get('base_world_m')
        if base is not None:base=_xyz(base,'base_world_m')
        ext=source.get('external_axes_m')
        if ext is not None:
            if not isinstance(ext,list) or len(ext) not in (1,3):raise ValueError('External-axis sample length invalid')
            ext=[_finite(x,'external axis',-3,3) for x in ext]
        out.append({'t_s':round(offset+t,5),
                    'link_points_m':[_xyz(pt,'link point') for pt in points],
                    'tcp_m':_xyz(source['tcp_world_m'],'TCP'),
                    'joints_rad':qq,'external_axes_m':ext,'base_m':base,
                    'instruction_index':source.get('instruction_index',-1)})
    return out


def compile_factory_motion(request):
    if not isinstance(request,dict):raise ValueError('Expected factory motion request')
    st=validate_station(request.get('station'))
    origin=_xyz(request.get('factory_origin_m',[-3.,0.,2.]),'factory_origin_m')
    raw_map=request.get('task_programs',{})
    if not isinstance(raw_map,dict) or len(raw_map)>50:raise ValueError('task_programs must be an object')
    # Stations without an authored task schedule still need direct robot playback.
    # Make one explicit generated task per program; sequence programs of the same
    # robot, but permit separate robots to run simultaneously.
    generated={}
    if not st['tasks']:
        previous_by_robot={}
        for prog in st['programs']:
            taskid='fm_'+prog['id']
            st['tasks'].append({'id':taskid,'name':prog['name'],
                'robot_id':prog['robot_id'],'duration_s':1.,'resource':'',
                'depends_on':[previous_by_robot[prog['robot_id']]] if prog['robot_id'] in previous_by_robot else []})
            generated[taskid]=prog['id']
            previous_by_robot[prog['robot_id']]=taskid
    tasks={t['id']:t for t in st['tasks']}
    programs={p['id']:p for p in st['programs']}
    for taskid,programid in raw_map.items():
        if taskid not in tasks or programid not in programs:raise ValueError('Unknown task/program mapping')
        if tasks[taskid]['robot_id']!=programs[programid]['robot_id']:
            raise ValueError('Task and program robot mismatch')
    # If a robot has exactly one program, bind only its earliest task by default;
    # never replay that program for each unrelated task silently.
    task_map={**generated,**raw_map}
    for program in st['programs']:
        if any(pid==program['id'] for pid in task_map.values()):continue
        options=[t for t in st['tasks'] if t['robot_id']==program['robot_id'] and t['id'] not in task_map]
        if len([p for p in st['programs'] if p['robot_id']==program['robot_id']])==1 and options:
            task_map[options[0]['id']]=program['id']
    evaluations=evaluate(st,include_trajectory=True)
    reports={p['program_id']:p for p in evaluations['program_results']}
    schedule_station=copy.deepcopy(st)
    notices=[]
    for t in schedule_station['tasks']:
        pid=task_map.get(t['id']);report=reports.get(pid,{}).get('report') if pid else None
        if pid and report and report['program_complete'] and not reports[pid]['unsupported']:
            motion_s=report['summary']['reference_duration_s']
            if t['duration_s']<motion_s:
                notices.append(f"Task {t['id']} extended to cover {pid} modeled duration; original {t['duration_s']:.3f}s")
                t['duration_s']=motion_s
    schedule=schedule_tasks(schedule_station)
    scheduled={t['id']:t for t in schedule['tasks']}
    tracks=[]
    for tid,pid in task_map.items():
        task=scheduled[tid];entry=reports[pid];rep=entry['report']
        if rep is None or not rep['program_complete'] or entry['unsupported']:
            notices.append(f'{pid} incomplete/unsupported: no robot playback created for {tid}')
            continue
        trajectory=rep['trajectory']
        if len(trajectory)>MAX_SAMPLES:raise ValueError('Robot trajectory exceeds sample budget')
        tracks.append({'id':tid, 'name':entry['name'], 'kind':'robot',
                       'robot_id':entry['robot_id'],'program_id':pid,
                       'start_s':task['start_s'], 'end_s':round(task['start_s']+rep['summary']['reference_duration_s'],5),
                       'task_end_s':task['end_s'],
                       'review_status':entry['status'],
                       'events':rep['events'][:24],
                       'samples':_normalized_samples(trajectory,task['start_s'],origin)})
    # Optional v0.31 study: v0.31 computes joint+axis motion and moving-base
    # proxy clearance. It must not overlap an independently scheduled program
    # for the same robot. Display only; it does not relocate validated v0.44 programs.
    axis_inputs=request.get('axis_studies',[])
    if not isinstance(axis_inputs,list) or len(axis_inputs)>3:raise ValueError('At most three axis studies')
    for ix,entry in enumerate(axis_inputs):
        if not isinstance(entry,dict) or not isinstance(entry.get('study'),dict):raise ValueError('Axis study requires a study request')
        robot_id=_id(entry.get('robot_id'),'axis robot id')
        robot_node=next((n for n in st['nodes'] if n['type']=='robot' and n['id']==robot_id),None)
        if robot_node is None:raise ValueError('Unknown axis robot')
        if not isinstance(entry['study'].get('station'),dict) or entry['study']['station'].get('model')!=robot_node['model']:
            raise ValueError('Axis study kinematic model differs from linked robot')
        offset=_finite(entry.get('start_s',0),'axis start',0,36000)
        result=external_axis_study(entry['study'])
        if result['status']=='INCOMPLETE' or not result['trajectory']:
            notices.append(f'External-axis study {ix+1} incomplete; playback withheld')
            continue
        end=offset+result['duration_s']
        if any(t['robot_id']==robot_id and offset<t['end_s'] and end>t['start_s'] for t in tracks):
            raise ValueError('External-axis motion overlaps a standalone program for the same robot')
        if len(result['trajectory'])>MAX_SAMPLES:raise ValueError('Axis trajectory exceeds sample budget')
        if not isinstance(entry.get('name',f'Axis Study {ix+1}'),str) or not 1<=len(entry.get('name',f'Axis Study {ix+1}'))<=64 or any(ord(c)<32 for c in entry.get('name',f'Axis Study {ix+1}')):
            raise ValueError('Invalid axis study name')
        # Axis studies use a separate local frame. Place that frame at the
        # mapped station robot's translation; rotated mounting is not supported.
        mount=world_poses(st)[robot_id]
        if any(abs(v)>1e-7 for v in mount['rpy_deg']):
            raise ValueError('External-axis mounting rotation not supported; align study frame explicitly')
        aligned=_normalized_samples(result['trajectory'],offset,origin)
        for sample in aligned:
            delta=mount['translation_m']
            sample['tcp_m']=[x+d for x,d in zip(sample['tcp_m'],delta)]
            sample['link_points_m']=[[x+d for x,d in zip(pt,delta)] for pt in sample['link_points_m']]
            if sample['base_m'] is not None:
                sample['base_m']=[x+d for x,d in zip(sample['base_m'],delta)]
        tracks.append({'id':f'axis_{ix+1}', 'name':str(entry.get('name',f'Axis Study {ix+1}'))[:64],
                       'kind':'external_axis','robot_id':robot_id,'program_id':None,
                       'start_s':offset,'end_s':round(end,5),'task_end_s':round(end,5),
                       'review_status':'PROXY_CONTACT' if result['contact_samples'] else 'REVIEW_REQUIRED',
                       'events':result['events'][:24],
                       'samples':aligned})
    total=sum(len(t['samples']) for t in tracks)
    if total>MAX_SAMPLES:raise ValueError('Combined trajectory exceeds sample budget')
    end=round(max([schedule['makespan_s']]+[t['end_s'] for t in tracks]),5)
    if end>36000:raise ValueError('Factory timeline exceeds 10 hours')
    digest=hashlib.sha256(json.dumps({'station':st,'origin':origin,'task_programs':task_map,
                       'axis_studies':axis_inputs},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'schema_version':SCHEMA,'origin':'SIMULATED',
            'scene_proxies':evaluations['scene_proxies'],'station_sha256':evaluations['station_sha256'],
            'source_sha256':digest,'station_name':st['name'],'factory_origin_m':origin,
            'duration_s':end,'tracks':tracks,'tasks':schedule['tasks'],
            'warnings':notices+['Factory World uses independent generic equipment animations driven by this clock; process cycle timing and PLC events are not controller-synchronized.',
                         'No inter-robot or cross-machine collision verification.',
                         'Reference robot kinematics and sampled collision proxy only; no physical robot safety approval.'],
            'sample_count':total,'hardware_output':False,'machine_approved':False,
            'simultaneous_robot_collision_checked':False,
            'clock':'single absolute virtual seconds; all tracks sample at t_s, factory equipment uses same clock'}


def demo_with_axis():
    """Two distinct robot motion sources: study proxy, not a physical cell."""
    st=default_station()
    st['nodes'].append({'id':'robot_2','name':'Robot B - gantry study','type':'robot','parent':'cell',
                        'pose':{'translation_m':[1.8,0.,0.],'rpy_deg':[0.,0.,0.]},'model':'ur10e'})
    return {'station':st,'factory_origin_m':[-3.,0.,2.],
            'task_programs':{'task_a':'main_a'},
            'axis_studies':[{'robot_id':'robot_2','name':'XYZ Gantry study',
                             'start_s':3.,'study':demo_study('gantry_xyz')}],
            'note':'Independent robot-and-gantry study; no inter-robot collision checks or controller synchronization'}
