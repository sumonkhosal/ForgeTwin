"""ForgeTwin v0.36–0.44 integrated *study-grade* robotics station.

This module is deliberately offline. It never connects to a controller or
creates executable robot-code. Scene AABBs, model data and calibration are
unverified, so a clean report is never a safety approval.
"""
from __future__ import annotations
import copy
import hashlib
import json
import math
import re
from collections import defaultdict

from industrial_twin.robotics.studio import demo as robot_demo, pose_matrix, matrix_pose, _matmul
from industrial_twin.robotics.validation import validate_program
from industrial_twin.robotics.cobot_paths import ROBOT_MODELS

SCHEMA = 'forgetwin-unified-station-v044-1'
POSE0 = {'translation_m':[0.,0.,0.], 'rpy_deg':[0.,0.,0.]}
TYPES = {'robot','fixture','workpiece','table','tool','frame','rail','gantry','positioner','marker'}
PROCESS = {'inspection','machining','welding','polishing','pick_and_place'}
AUX_TYPES = {'SetSpeed','SetDO','SetTool','SetFrame','Comment'}
MOTION_TYPES = {'MoveJ','MoveL','Wait'}
DRAFT_TYPES = MOTION_TYPES | AUX_TYPES | {'MoveC','Call'}
CAPABILITIES = {
  'v036':'Shared hierarchy, 3D workcell editing, deterministic station JSON',
  'v037':'Robot model registry with declared joint-to-link mapping and source hashes',
  'v038':'Scene-derived fixture AABBs and legacy sampled robot-proxy collision reports',
  'v039':'Typed program editor; MoveJ/MoveL/Wait preview and metadata instructions',
  'v040':'Explicitly non-executable neutral program draft export',
  'v041':'Manufacturing-process templates and review warnings',
  'v042':'Rail/gantry/positioner objects and study coordinates (not synchronized control)',
  'v043':'Measured-point translation-only frame calibration with RMS residuals',
  'v044':'Dependency/resource-aware multi-robot task schedule (no inter-robot collision check)',
}


def _text(value, field, maxlen=70):
    if not isinstance(value,str) or not 1 <= len(value) <= maxlen or any(ord(c)<32 for c in value):
        raise ValueError(f'Invalid {field}')
    return value


def _num(value,field,low=-10.,high=10.):
    if isinstance(value,bool):raise ValueError(f'{field} must be numeric')
    try: x=float(value)
    except (TypeError,ValueError) as exc:raise ValueError(f'{field} must be numeric') from exc
    if not math.isfinite(x) or not low <= x <= high:raise ValueError(f'{field} outside permitted range')
    return x


def _vec(value, field, n=3, limit=10.):
    if not isinstance(value,(list,tuple)) or len(value)!=n:raise ValueError(f'{field} requires {n} numbers')
    return [_num(x,field,-limit,limit) for x in value]


def _pose(raw,field):
    if not isinstance(raw,dict):raise ValueError(f'{field} requires a pose object')
    return {'translation_m':_vec(raw.get('translation_m'),field+'.translation_m',limit=10),
            'rpy_deg':_vec(raw.get('rpy_deg'),field+'.rpy_deg',limit=3600)}


def _id(value, field):
    if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z][\w-]{0,39}',value):
        raise ValueError(f'Invalid {field}: use letters, digits, - or _')
    return value


def default_station():
    first=robot_demo('ur10e')
    return {'schema_version':SCHEMA,'name':'ForgeTwin • Advanced Robot Cell',
      'nodes':[
       {'id':'cell','name':'World / Cell 01','type':'frame','parent':None,'pose':copy.deepcopy(POSE0)},
       {'id':'robot_1','name':'Robot A · UR10e reference','type':'robot','parent':'cell','pose':copy.deepcopy(POSE0),'model':'ur10e'},
       {'id':'fixture_1','name':'Fixture block','type':'fixture','parent':'cell','pose':{'translation_m':[1.55,1.3,.16],'rpy_deg':[0.,0.,0.]},'size_m':[.35,.45,.32]},
       {'id':'table_1','name':'Worktable','type':'table','parent':'cell','pose':{'translation_m':[1.3,1.0,-.18],'rpy_deg':[0.,0.,0.]},'size_m':[1.5,.9,.25]},
       {'id':'work_1','name':'Workpiece frame','type':'frame','parent':'cell','pose':{'translation_m':[0.,0.,0.],'rpy_deg':[0.,0.,0.]}},
       {'id':'rail_1','name':'X rail demonstrator','type':'rail','parent':'cell','pose':{'translation_m':[0.,0.,-.27],'rpy_deg':[0.,0.,0.]},'size_m':[2.0,.3,.15]},
       {'id':'tool_1','name':'Tool / TCP','type':'tool','parent':'robot_1','pose':copy.deepcopy(POSE0)}],
      'programs':[{'id':'main_a','name':'MainProgram A','robot_id':'robot_1','steps':copy.deepcopy(first['instructions']),
                   'start_joints_rad':copy.deepcopy(first['start_joints_rad']),
                   'work_frame_id':'work_1','tool_id':'tool_1',
                   'process':'inspection','process_parameters':{'stand_off_m':.12}}],
      'tasks':[{'id':'task_a','name':'Inspect region','robot_id':'robot_1','duration_s':12.,'resource':'workpiece','depends_on':[]}],
      'model_registry':[], 'calibrations':[], 'authoritative_machine_data':False,
      'hardware_enabled':False}


def validate_station(raw):
    """Canonicalize the entire user-authored station without filesystem access."""
    if not isinstance(raw,dict):raise ValueError('Expected station object')
    name=_text(raw.get('name','Workcell'), 'station name',100)
    nodes=raw.get('nodes')
    if not isinstance(nodes,list) or not 1<=len(nodes)<=80:raise ValueError('Provide 1–80 scene nodes')
    result=[]; ids=set()
    for i,obj in enumerate(nodes):
        if not isinstance(obj,dict):raise ValueError('Scene nodes must be objects')
        key=_id(obj.get('id'),'node id')
        if key in ids:raise ValueError('Duplicate scene node id')
        ids.add(key)
        typ=obj.get('type')
        if typ not in TYPES:raise ValueError('Unsupported node type')
        parent=obj.get('parent')
        if parent is not None:parent=_id(parent,'parent id')
        node={'id':key,'name':_text(obj.get('name',key),'node name'), 'type':typ,
              'parent':parent,'pose':_pose(obj.get('pose',POSE0),'node pose')}
        if typ in {'fixture','workpiece','table','rail','gantry','positioner'}:
            size=_vec(obj.get('size_m',[.25,.25,.25]),'size_m',limit=10)
            if min(size)<=0 or max(size)>5:raise ValueError('Node dimensions must be positive and at most 5 m')
            node['size_m']=size
        if typ=='robot':
            model=obj.get('model','ur10e')
            if model not in ROBOT_MODELS:raise ValueError('Robot needs a supported reference kinematic model')
            node['model']=model
            if obj.get('source_manifest_id') is not None:node['source_manifest_id']=_id(obj['source_manifest_id'],'model manifest id')
        result.append(node)
    lookup={n['id']:n for n in result}
    for n in result:
        seen={n['id']};p=n['parent']
        while p is not None:
            if p not in lookup:raise ValueError(f"Missing parent {p}")
            if p in seen:raise ValueError('Cyclic scene hierarchy')
            seen.add(p);p=lookup[p]['parent']
    robot_ids={n['id'] for n in result if n['type']=='robot'}
    programs=raw.get('programs',[])
    if not isinstance(programs,list) or len(programs)>12:raise ValueError('At most 12 programs')
    seen_prog=set();program_out=[]
    for p in programs:
        if not isinstance(p,dict):raise ValueError('Invalid program')
        key=_id(p.get('id'),'program id')
        if key in seen_prog:raise ValueError('Duplicate program id')
        seen_prog.add(key)
        robot=_id(p.get('robot_id'),'program robot')
        if robot not in robot_ids:raise ValueError('Program references nonexistent robot')
        steps=p.get('steps',[])
        if not isinstance(steps,list) or not 1<=len(steps)<=32:raise ValueError('Program needs 1–32 steps')
        normalized=[]
        for step in steps:
            if not isinstance(step,dict) or step.get('type') not in DRAFT_TYPES:raise ValueError('Unrecognized program instruction')
            st=copy.deepcopy(step)
            st['type']=_text(st['type'],'step type');st['name']=_text(st.get('name',st['type']),'step name')
            if st['type']=='MoveJ' and 'target_joints_rad' in st:st['target_joints_rad']=_vec(st['target_joints_rad'],'target joints',6,7)
            if st['type'] in {'MoveL','MoveC'} or (st['type']=='MoveJ' and 'target_pose' in st):st['target_pose']=_pose(st.get('target_pose'),'target pose')
            if st['type']=='Wait':st['seconds']=_num(st.get('seconds',1.),'dwell',0,45)
            if st['type']=='SetSpeed':st['percent']=_num(st.get('percent',100),'speed percentage',5,200)
            if st['type'] in {'SetDO','SetTool','SetFrame','Call','Comment'}:
                st['value']=_text(str(st.get('value','UNSET')),'instruction value',100)
            normalized.append(st)
        process=p.get('process','inspection')
        if process not in PROCESS:raise ValueError('Unsupported process template')
        program_out.append({'id':key,'name':_text(p.get('name',key),'program name'),'robot_id':robot,
          'steps':normalized,'process':process,
          'process_parameters':dict(p.get('process_parameters',{})) if isinstance(p.get('process_parameters',{}),dict) else {},
          'start_joints_rad':_vec(p.get('start_joints_rad',robot_demo(lookup[robot]['model'])['start_joints_rad']),'start joints',6,7),
          'work_frame_id':p.get('work_frame_id'), 'tool_id':p.get('tool_id')})
        for ref in ('work_frame_id','tool_id'):
            target=program_out[-1][ref]
            if target is not None and target not in lookup:raise ValueError(f'{ref} references missing scene object')
    tasks=raw.get('tasks',[])
    if not isinstance(tasks,list) or len(tasks)>50:raise ValueError('At most 50 scheduled tasks')
    seen_tasks=set();task_out=[]
    for t in tasks:
        if not isinstance(t,dict):raise ValueError('Tasks must be objects')
        tid=_id(t.get('id'),'task id');robot=_id(t.get('robot_id'),'task robot')
        if tid in seen_tasks or robot not in robot_ids:raise ValueError('Duplicate task or missing robot')
        seen_tasks.add(tid)
        deps=t.get('depends_on',[])
        if not isinstance(deps,list) or len(deps)>30:raise ValueError('Invalid task dependencies')
        resource=t.get('resource','')
        if resource:resource=_id(resource,'resource')
        task_out.append({'id':tid,'name':_text(t.get('name',tid),'task name'),'robot_id':robot,
            'duration_s':_num(t.get('duration_s'), 'task duration',0.01,3600.),
            'resource':resource,'depends_on':[_id(x,'dependency') for x in deps]})
    for task in task_out:
        if task['id'] in task['depends_on'] or any(d not in seen_tasks for d in task['depends_on']):
            raise ValueError('Task dependencies invalid')
    manifests=raw.get('model_registry',[])
    if not isinstance(manifests,list) or len(manifests)>25:raise ValueError('At most 25 model manifests')
    reg=[]; mid=set()
    for m in manifests:
        if not isinstance(m,dict):raise ValueError('Model manifest must be object')
        ident=_id(m.get('id'),'manifest id')
        if ident in mid:raise ValueError('Duplicate model manifest')
        mid.add(ident)
        sha=m.get('sha256','')
        if not isinstance(sha,str) or not re.fullmatch('[a-fA-F0-9]{64}',sha):raise ValueError('Model manifest requires SHA256')
        links=m.get('links',[])
        if not isinstance(links,list) or len(links)!=6:raise ValueError('Robot model manifest requires six link declarations')
        record={'id':ident,'name':_text(m.get('name',ident),'model name'),'sha256':sha.lower(),
                'links':[_text(x,'link mapping') for x in links],
                'reviewed':m.get('reviewed') is True,'oem_calibrated':False}
        if m.get('envelope_profile') is not None:
            from industrial_twin.robotics.link_geometry import validate_envelopes
            if not record['reviewed']:raise ValueError('Envelope profile requires manual model review')
            record['envelope_profile']=validate_envelopes(m['envelope_profile'])
        reg.append(record)
    if any(n.get('source_manifest_id') and n['source_manifest_id'] not in mid for n in result):
        raise ValueError('Robot model manifest reference missing')
    calibrations=raw.get('calibrations',[])
    if not isinstance(calibrations,list) or len(calibrations)>12:raise ValueError('Too many calibration records')
    return {'schema_version':SCHEMA,'name':name,'nodes':result,'programs':program_out,'tasks':task_out,
            'model_registry':reg,'calibrations':copy.deepcopy(calibrations),
            'hardware_enabled':False,'authoritative_machine_data':False}


def world_poses(st):
    lookup={n['id']:n for n in st['nodes']};cache={}
    def calc(node_id):
        if node_id not in cache:
            node=lookup[node_id];relative=pose_matrix(node['pose'])
            cache[node_id]=relative if node['parent'] is None else _matmul(calc(node['parent']),relative)
        return cache[node_id]
    return {k:matrix_pose(calc(k)) for k in lookup}


def _aabb(node, world_pose):
    # Rotate all eight box vertices into world coordinates, then conservatively
    # enclose them in a world-aligned AABB. The result is a broad-phase proxy.
    m=pose_matrix(world_pose);size=node['size_m']
    corners=[]
    for x in (-.5,.5):
        for y in (-.5,.5):
            for z in (-.5,.5):
                v=[x*size[0],y*size[1],z*size[2]]
                corners.append([sum(m[i][j]*v[j] for j in range(3))+m[i][3] for i in range(3)])
    return {'name':node['name'],'min_m':[min(v[i] for v in corners) for i in range(3)],
            'max_m':[max(v[i] for v in corners) for i in range(3)]}


def scene_boxes(st, world):
    # Only explicitly declared fixed obstacles. The rail is NOT a static fixture.
    return [_aabb(n,world[n['id']]) for n in st['nodes']
            if n['type'] in ('fixture','table','workpiece')][:16]


def _compile_program(prog, st, world):
    lookup={n['id']:n for n in st['nodes']};rob=lookup[prog['robot_id']]
    base=world[rob['id']]
    work=world[prog['work_frame_id']] if prog['work_frame_id'] else POSE0
    tool=lookup[prog['tool_id']]['pose'] if prog['tool_id'] else POSE0
    motion=[];mapping=[];advisories=[];speed=1.;blockers=[]
    for i,step in enumerate(prog['steps']):
        kind=step['type']
        if kind=='SetSpeed':
            speed=step['percent']/100.;advisories.append({'step':i,'code':'SPEED_OVERRIDE','detail':f'{step["percent"]}% applied to later modeled motions'})
        elif kind in MOTION_TYPES:
            cmd={k:copy.deepcopy(v) for k,v in step.items() if k in
                 ('name','type','target_pose','target_joints_rad','speed_m_s','speed_rad_s','seconds')}
            if kind=='MoveJ':cmd['speed_rad_s']=max(.05,min(2.,_num(cmd.get('speed_rad_s',.8),'joint speed',.01,2.)*speed))
            if kind=='MoveL':cmd['speed_m_s']=max(.005,min(.5,_num(cmd.get('speed_m_s',.12),'linear speed',.001,.5)*speed))
            motion.append(cmd);mapping.append(i)
        elif kind in ('MoveC','Call','SetFrame','SetTool'):
            blockers.append({'step':i,'code':'UNSIMULATED_INSTRUCTION','detail':f'{kind} semantics not supported in v0.44 motion engine'})
        else:
            advisories.append({'step':i,'code':'METADATA_ONLY','detail':f'{kind} recorded, no device I/O or robot-control execution'})
    if not motion: return None,mapping,advisories,blockers+[{'code':'NO_MOTION','detail':'No executable study-grade motion steps'}]
    profile=None
    if rob.get('source_manifest_id'):
        selected=next((x for x in st['model_registry'] if x['id']==rob['source_manifest_id']),None)
        if selected and selected.get('envelope_profile'):
            if selected['envelope_profile']['model']!=rob['model']:
                blockers.append({'code':'LINK_MODEL_MISMATCH', 'detail':'Imported source envelope model differs from robot reference kinematics'})
            else:
                profile=selected['envelope_profile']
    source={'model':rob['model'],'start_joints_rad':prog['start_joints_rad'],
        'base_frame':base,'work_frame':work,'tool_frame':tool,'instructions':motion,
        'collision_scene':{'obstacles':scene_boxes(st,world), 'floor_z_m':None,
                           'safety_margin_m':.01,'self_collision':True, 'link_geometry':profile}}
    return source,mapping,advisories,blockers


def evaluate(raw, *, include_trajectory=True):
    st=validate_station(raw);world=world_poses(st)
    programs=[]
    for prog in st['programs']:
        source,mapping,advisories,blockers=_compile_program(prog,st,world)
        if source:
            rep=validate_program({'station':source})
            if not include_trajectory:rep.pop('trajectory',None)
            for entry in rep['events']:
                idx=entry.get('instruction_index')
                if isinstance(idx,int) and idx>=0 and idx<len(mapping):entry['source_step_index']=mapping[idx]
        else:rep=None
        programs.append({'program_id':prog['id'],'name':prog['name'],'robot_id':prog['robot_id'],
             'report':rep,'compiled_step_indices':mapping,'advisories':advisories,'unsupported':blockers,
             'status':'REQUIRES_REVIEW' if not blockers and rep and rep['status']=='REVIEW_REQUIRED' else
                      'INCOMPLETE' if blockers or not rep else rep['status']})
    digest=hashlib.sha256(json.dumps(st,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'schema_version':SCHEMA,'station_sha256':digest,'origin':'SIMULATED','station':st,
        'world_poses':world,'scene_proxies':scene_boxes(st,world),'program_results':programs,
        'capabilities':CAPABILITIES,'hardware_output':False,'machine_approved':False,
        'limitations':['Reference DH kinematics are not manufacturer-calibrated',
          'Scene obstacles use enclosing AABBs, not exact mesh collision',
          'Sampled collision checks can miss contact between samples',
          'No collision check between two moving robots',
          'Source GLB profiles are bounding geometry, not manufacturer-certified meshes',
          'Only MoveJ, MoveL and Wait have reference motion semantics',
          'No validated controller postprocessors or hardware access',
          'No physical validation or safety approval']}


def calibrate_translation(raw):
    """Translation-only least-squares registration from >=3 measured point pairs."""
    if not isinstance(raw,dict) or not isinstance(raw.get('pairs'),list):raise ValueError('Calibration needs pairs')
    pairs=raw['pairs']
    if not 3<=len(pairs)<=40:raise ValueError('Provide 3–40 calibration point pairs')
    nominal=[];observed=[]
    for i,p in enumerate(pairs):
        if not isinstance(p,dict):raise ValueError('Invalid calibration pair')
        nominal.append(_vec(p.get('nominal_m'),f'pair[{i}].nominal_m',limit=10))
        observed.append(_vec(p.get('observed_m'),f'pair[{i}].observed_m',limit=10))
    delta=[sum(observed[k][i]-nominal[k][i] for k in range(len(pairs)))/len(pairs) for i in range(3)]
    residual=[math.dist([nominal[k][i]+delta[i] for i in range(3)], observed[k]) for k in range(len(pairs))]
    rms=math.sqrt(sum(x*x for x in residual)/len(pairs));maxerr=max(residual)
    return {'method':'TRANSLATION_ONLY_LEAST_SQUARES','rotation_estimated':False,
            'translation_m':[round(v,8) for v in delta], 'rms_mm':round(1000*rms,5),
            'max_residual_mm':round(1000*maxerr,5),'samples':len(pairs),
            'status':'REVIEW_REQUIRED','verified_machine_calibration':False,
            'notice':'Translation-only fit does not estimate rotational misalignment, TCP or robot accuracy.'}


def schedule_tasks(raw):
    st=validate_station(raw); tasks={t['id']:t for t in st['tasks']}
    pending=set(tasks);finished={};robot_free=defaultdict(float);resource_free=defaultdict(float);timeline=[]
    while pending:
        possible=[tasks[k] for k in pending if all(d in finished for d in tasks[k]['depends_on'])]
        if not possible:raise ValueError('Task dependency graph contains a cycle')
        candidate=[]
        for task in possible:
            prev=max([finished[x] for x in task['depends_on']],default=0.)
            start=max(prev,robot_free[task['robot_id']],resource_free[task['resource']] if task['resource'] else 0.)
            candidate.append((start,task['id'],task))
        start,_,t=min(candidate,key=lambda r:(r[0],r[1]))
        end=start+t['duration_s'];finished[t['id']]=end;pending.remove(t['id'])
        robot_free[t['robot_id']]=end
        if t['resource']:resource_free[t['resource']]=end
        timeline.append({**t,'start_s':round(start,4),'end_s':round(end,4)})
    return {'schema_version':'forgetwin-multirobot-schedule-v044-1',
            'tasks':timeline,'makespan_s':round(max(finished.values(),default=0.),4),
            'robot_count':sum(n['type']=='robot' for n in st['nodes']),
            'simultaneous_motion_collisions_checked':False,'resources_coordinated':True,
            'notice':'Resource/dependency schedule only. No dynamic multi-robot collision verification or PLC synchronization.'}


def draft_export(raw):
    st=validate_station(raw)
    lines=['# FORGETWIN STUDY-ONLY NEUTRAL ROBOT PSEUDOCODE', '# NOT executable. NOT manufacturer syntax. NOT for robot control.']
    for prog in st['programs']:
        lines.append(f'PROGRAM {prog["id"]} ON {prog["robot_id"]}')
        for step in prog['steps']:
            cmd=step['type']
            if cmd in MOTION_TYPES:
                value=step.get('target_joints_rad',step.get('target_pose',step.get('seconds')))
                lines.append(f'  {cmd.upper()} {json.dumps(value,ensure_ascii=True)}  # REVIEW')
            else:lines.append(f'  # {cmd}: review required / unimplemented runtime semantics')
        lines.append('END_PROGRAM')
    return {'format':'FORGETWIN_NEUTRAL_REVIEW_ONLY','machine_executable':False,
            'controller_postprocessor':'NONE','text':'\n'.join(lines)+'\n',
            'station_sha256':hashlib.sha256(json.dumps(st,sort_keys=True,separators=(',',':')).encode()).hexdigest()}


def process_catalog():
    return {'processes':[
        {'id':'inspection','label':'Noncontact inspection','review':'sensor stand-off, exposure, surface coverage'},
        {'id':'machining','label':'Robot machining study','review':'forces, spindle, stiffness, chip removal, holder clearance'},
        {'id':'welding','label':'Welding study','review':'torch angles, arc safety, heat input and weave'},
        {'id':'polishing','label':'Surface finishing study','review':'contact forces and tool wear'},
        {'id':'pick_and_place','label':'Handling study','review':'grip stability, payload and dropped objects'}],
        'hardware_output':False}
