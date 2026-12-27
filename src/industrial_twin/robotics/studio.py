"""ForgeTwin Robot Studio v0.28: offline UR-class 6D targets and program preview.

Educational DH kinematics, **not** verified OEM model data, collision screening,
controller interpolation, calibration, safety or production robot programming.
A MoveL is interpolated in Cartesian position + quaternion orientation using
numerical IK at each point. A MoveJ is interpolated in joint space.
No network / hardware output or real-controller postprocessor is present.
"""
from __future__ import annotations

import copy
import json
import math
import re
from contextlib import closing
import sqlite3
import threading
import uuid
from pathlib import Path

from .cobot_paths import ROBOT_MODELS, DEFAULT_START, LIMITS, _checkvec, _duration, frames

SCHEMA = 'forgetwin-robot-studio-preview-1'
VALID_TYPES = {'MoveJ', 'MoveL', 'Wait'}
IDENTITY = {'translation_m': [0., 0., 0.], 'rpy_deg': [0., 0., 0.]}


def _matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _ident():
    return [[float(i == j) for j in range(4)] for i in range(4)]


def _inv(a):
    r = _ident()
    for i in range(3):
        for j in range(3):
            r[i][j] = a[j][i]
        r[i][3] = -sum(a[j][i] * a[j][3] for j in range(3))
    return r


def _xyz_rpy(p, name):
    if not isinstance(p, dict):
        raise ValueError(f'{name} must be a frame/pose object')
    xyz = _checkvec(p.get('translation_m'), 3, f'{name}.translation_m', 5.)
    rpy = _checkvec(p.get('rpy_deg'), 3, f'{name}.rpy_deg', 3600.)
    return {'translation_m': xyz, 'rpy_deg': rpy}


def pose_matrix(p):
    p = _xyz_rpy(p, 'pose')
    x, y, z = p['translation_m']
    rx, ry, rz = [math.radians(v) for v in p['rpy_deg']]
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    return [[cz*cy, cz*sy*sx-sz*cx, cz*sy*cx+sz*sx, x],
            [sz*cy, sz*sy*sx+cz*cx, sz*sy*cx-cz*sx, y],
            [-sy,   cy*sx,          cy*cx,           z],
            [0., 0., 0., 1.]]


def matrix_pose(m):
    sy = max(-1., min(1., -m[2][0])); ry = math.asin(sy)
    if abs(math.cos(ry)) < 1e-8:
        rx = 0.; rz = math.atan2(-m[0][1], m[1][1])
    else:
        rx = math.atan2(m[2][1], m[2][2]); rz = math.atan2(m[1][0], m[0][0])
    return {'translation_m': [m[i][3] for i in range(3)], 'rpy_deg': [math.degrees(rx), math.degrees(ry), math.degrees(rz)]}


def _rotation_error(target, current):
    # Log map on SO(3), expressed in the base frame (spatial angular error).
    r = [[sum(target[i][k]*current[j][k] for k in range(3)) for j in range(3)] for i in range(3)]
    co = max(-1., min(1., (sum(r[i][i] for i in range(3)) - 1.) / 2.))
    angle = math.acos(co)
    v = [r[2][1]-r[1][2], r[0][2]-r[2][0], r[1][0]-r[0][1]]
    if angle < 1e-6:
        return [x*.5 for x in v]
    if math.pi-angle < 1e-5:
        axis = [math.sqrt(max(0., (r[i][i]+1)/2)) for i in range(3)]
        # establish off-diagonal signs, avoiding the indeterminate sin(pi).
        biggest = max(range(3), key=lambda i: axis[i])
        if axis[biggest] < 1e-10:
            return [math.pi, 0., 0.]
        for i in range(3):
            if i != biggest:
                axis[i] = (r[i][biggest] + r[biggest][i]) / (4*axis[biggest])
        norm = math.sqrt(sum(x*x for x in axis))
        return [angle*x/norm for x in axis]
    return [angle*x/(2*math.sin(angle)) for x in v]


def _error(desired, actual):
    return [desired[i][3]-actual[i][3] for i in range(3)] + _rotation_error(desired, actual)


def _solve_linear(a, b):
    n = len(b); m = [list(a[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(m[row][col]))
        if abs(m[pivot][col]) < 1e-13:
            return None
        m[col], m[pivot] = m[pivot], m[col]
        inv = 1. / m[col][col]
        for k in range(col, n+1): m[col][k] *= inv
        for row in range(n):
            if row == col: continue
            scale = m[row][col]
            for k in range(col, n+1): m[row][k] -= scale*m[col][k]
    return [m[i][n] for i in range(n)]


def _dh_jacobian(joints, model):
    # Revolute axes are the local Z axis of the preceding DH transform.
    a, d = ROBOT_MODELS[model]
    alpha = (math.pi/2, 0., 0., math.pi/2, -math.pi/2, 0.)
    t = _ident(); origins=[]; axes=[]
    for q, ai, di, al in zip(joints, a, d, alpha):
        origins.append([t[i][3] for i in range(3)]);
        axes.append([t[i][2] for i in range(3)])
        c, s, ca, sa = math.cos(q), math.sin(q), math.cos(al), math.sin(al)
        h = [[c,-s*ca,s*sa,ai*c], [s,c*ca,-c*sa,ai*s], [0.,sa,ca,di], [0.,0.,0.,1.]]
        t = _matmul(t,h)
    p = [t[i][3] for i in range(3)]
    j = [[0.]*6 for _ in range(6)]
    for k, (o, z) in enumerate(zip(origins, axes)):
        v = [p[i]-o[i] for i in range(3)]
        cross = [z[1]*v[2]-z[2]*v[1], z[2]*v[0]-z[0]*v[2], z[0]*v[1]-z[1]*v[0]]
        for i in range(3):j[i][k] = cross[i];j[i+3][k] = z[i]
    return j


def _error_score(e):
    return math.sqrt(sum(x*x for x in e[:3]) + .25**2*sum(x*x for x in e[3:]))


def inverse_pose(target_flange, seed, model='ur10e', iterations=145):
    if model not in ROBOT_MODELS: raise ValueError('Unsupported UR-class robot')
    q = _checkvec(seed, 6, 'seed', 7.)
    if any(not lo <= v <= hi for v, (lo, hi) in zip(q, LIMITS)):
        raise ValueError('Joint seed outside demonstrator limits')
    for iteration in range(iterations):
        current = frames(q, model)['transform']
        e = _error(target_flange, current)
        pos = math.sqrt(sum(x*x for x in e[:3])); ang = math.sqrt(sum(x*x for x in e[3:]))
        if pos <= .0015 and ang <= math.radians(.6):
            return {'reachable': True, 'joints_rad': q, 'position_error_mm': round(pos*1000, 4), 'orientation_error_deg': round(math.degrees(ang), 4), 'iterations': iteration}
        jac = _dh_jacobian(q, model)
        # Damped least squares: J^T (J J^T + lambda² I)^-1 e.
        weights = [1., 1., 1., .25, .25, .25]
        j = [[jac[i][k]*weights[i] for k in range(6)] for i in range(6)]
        err = [e[i]*weights[i] for i in range(6)]
        damping = .03
        jjt = [[sum(j[i][k]*j[h][k] for k in range(6)) + (damping*damping if i == h else 0.) for h in range(6)] for i in range(6)]
        v = _solve_linear(jjt, err)
        if v is None:break
        dq = [sum(j[i][k]*v[i] for i in range(6)) for k in range(6)]
        maxdelta = max(abs(x) for x in dq)
        if maxdelta < 1e-10:break
        dq = [x*min(1., .26/maxdelta) for x in dq]
        old_score = _error_score(e); found = False
        for scale in (1., .5, .25, .125, .0625):
            cand = [min(LIMITS[i][1], max(LIMITS[i][0], q[i]+dq[i]*scale)) for i in range(6)]
            score = _error_score(_error(target_flange, frames(cand,model)['transform']))
            if score < old_score - 1e-11:
                q = cand;found = True;break
        if not found: break
    e = _error(target_flange,frames(q,model)['transform'])
    pos=math.sqrt(sum(x*x for x in e[:3]));ang=math.sqrt(sum(x*x for x in e[3:]))
    return {'reachable': False, 'joints_rad': q, 'position_error_mm': round(pos*1000,4), 'orientation_error_deg': round(math.degrees(ang),4), 'iterations': iterations}


def _quat(m):
    # Rotation matrix -> normalized quaternion [w,x,y,z].
    tr = m[0][0]+m[1][1]+m[2][2]
    if tr > 0:
        s=math.sqrt(tr+1.)*2; q=[.25*s,(m[2][1]-m[1][2])/s,(m[0][2]-m[2][0])/s,(m[1][0]-m[0][1])/s]
    else:
        i=max(range(3),key=lambda k:m[k][k]);j=(i+1)%3;k=(i+2)%3
        s=math.sqrt(max(0.,1.+m[i][i]-m[j][j]-m[k][k]))*2
        if s < 1e-10:raise ValueError('Invalid rotation')
        q=[(m[k][j]-m[j][k])/s,0.,0.,0.];q[i+1]=s/4;q[j+1]=(m[j][i]+m[i][j])/s;q[k+1]=(m[k][i]+m[i][k])/s
    norm=math.sqrt(sum(x*x for x in q));return [x/norm for x in q]


def _quat_slerp(a,b,t):
    dot=sum(x*y for x,y in zip(a,b))
    if dot<0:b=[-x for x in b];dot=-dot
    if dot>.9995:
        q=[(1.-t)*x+t*y for x,y in zip(a,b)]
        norm=math.sqrt(sum(v*v for v in q));return [v/norm for v in q]
    angle=math.acos(max(-1., min(1.,dot)));s=math.sin(angle)
    return [(math.sin((1.-t)*angle)*x+math.sin(t*angle)*y)/s for x,y in zip(a,b)]


def _rotation_quat(q):
    w,x,y,z=q
    return [[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
            [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
            [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]


def _interpolate_pose(a,b,t):
    out=_ident();rot=_rotation_quat(_quat_slerp(_quat(a),_quat(b),t))
    for i in range(3):
        out[i][3]=(1.-t)*a[i][3]+t*b[i][3]
        for j in range(3):out[i][j]=rot[i][j]
    return out


def _distance_rotation(a,b):
    v=_rotation_error(a,b)
    return math.sqrt(sum(x*x for x in v))


def _number(x, name, lo, hi):
    if isinstance(x,bool):raise ValueError(f'{name} must be a number')
    try:v=float(x)
    except (ValueError,TypeError) as e:raise ValueError(f'{name} must be numeric') from e
    if not math.isfinite(v) or not lo<=v<=hi:raise ValueError(f'{name} outside [{lo}, {hi}]')
    return v


def validate_station(data):
    if not isinstance(data,dict):raise ValueError('Station must be an object')
    model=data.get('model','ur10e')
    if model not in ROBOT_MODELS:raise ValueError('Only UR5e, UR10e and UR16e demonstrator models are supported')
    start=_checkvec(data.get('start_joints_rad', DEFAULT_START),6,'start_joints_rad',7.)
    if any(not lo<=v<=hi for v,(lo,hi) in zip(start,LIMITS)):raise ValueError('Start exceeds demonstrator joint limits')
    frameset={key:_xyz_rpy(data.get(key,IDENTITY),key) for key in ('base_frame','work_frame','tool_frame')}
    instructions=data.get('instructions')
    if not isinstance(instructions,list) or not 1<=len(instructions)<=16:raise ValueError('Expected 1–16 program instructions')
    out=[]
    for i, instruction in enumerate(instructions):
        if not isinstance(instruction,dict):raise ValueError(f'Instruction {i+1} must be an object')
        typ=instruction.get('type')
        if typ not in VALID_TYPES:raise ValueError(f'Instruction {i+1}: supported: MoveJ, MoveL, Wait')
        name=instruction.get('name',f'{typ} {i+1}')
        if not isinstance(name,str) or not 1<=len(name)<=65 or any(ord(c)<32 for c in name):raise ValueError('Invalid instruction name')
        item={'type':typ,'name':name}
        if typ=='Wait':item['seconds']=_number(instruction.get('seconds',1.),'Wait seconds',0.,45.)
        elif typ=='MoveJ':
            if 'target_joints_rad' in instruction:
                j=_checkvec(instruction['target_joints_rad'],6,'target_joints_rad',7.)
                if any(not lo<=v<=hi for v,(lo,hi) in zip(j,LIMITS)):raise ValueError('Target joint exceeds demonstrator limits')
                item['target_joints_rad']=j
            else:item['target_pose']=_xyz_rpy(instruction.get('target_pose'),'MoveJ.target_pose')
            item['speed_rad_s']=_number(instruction.get('speed_rad_s',.8),'speed_rad_s',.05,2.)
        else:
            item['target_pose']=_xyz_rpy(instruction.get('target_pose'),'MoveL.target_pose')
            item['speed_m_s']=_number(instruction.get('speed_m_s',.12),'speed_m_s',.005,.5)
        out.append(item)
    extra = {}
    if 'collision_scene' in data:
        from .safety import validate_scene
        extra['collision_scene'] = validate_scene(data['collision_scene'])
    return {'schema_version':SCHEMA,'model':model,'start_joints_rad':start,**frameset,'instructions':out,
            'acceleration_rad_s2':_number(data.get('acceleration_rad_s2',1.5),'acceleration_rad_s2',.1,5.),**extra}


def _fk_world(q,model,base,tool):
    flange=frames(q,model)
    t=_matmul(_matmul(base,flange['transform']),tool)
    pts=[]
    for p in flange['link_points_m']:
        pts.append([sum(base[i][k]*p[k] for k in range(3))+base[i][3] for i in range(3)])
    return t,pts


def _tracepoint(q,t,index,kind,station,base,tool):
    pose,pts=_fk_world(q,station['model'],base,tool)
    return {'t_s':round(t,5),'instruction_index':index,'motion_type':kind,
            'joints_rad':[round(x,7) for x in q],
            'tcp_world_m':[round(pose[i][3],6) for i in range(3)],
            'tcp_pose_world':matrix_pose(pose),'link_points_world_m':[[round(v,6) for v in p] for p in pts]}


def _try_ik(flange_target, seed, model):
    starts=[seed]
    # Small, deterministic alternate branches. Do not claim exhaustive IK.
    for shift in ((.4,-.3,.35,0,0,0),(-.4,.3,-.35,0,0,0),
                  (0,0,0,.35,-.3,.3),(0,0,0,-.35,.3,-.3)):
        starts.append([min(LIMITS[i][1], max(LIMITS[i][0],seed[i]+shift[i])) for i in range(6)])
    attempts=[inverse_pose(flange_target, start, model=model) for start in starts]
    possible=[a for a in attempts if a['reachable']]
    if not possible:return min(attempts,key=lambda a:a['position_error_mm']+.5*a['orientation_error_deg'])
    return min(possible,key=lambda a:sum((x-y)**2 for x,y in zip(a['joints_rad'],seed)))


def preview(data):
    st=validate_station(data)
    base=pose_matrix(st['base_frame']); work=pose_matrix(st['work_frame']); tool=pose_matrix(st['tool_frame'])
    q=list(st['start_joints_rad']);model=st['model'];t=0.
    trajectory=[_tracepoint(q,t,-1,'Start',st,base,tool)]
    operations=[];errors=[]
    for ix,command in enumerate(st['instructions']):
        typ=command['type']; start_time=t; start_q=q[:]
        if typ=='Wait':
            t+=command['seconds']
            trajectory.append(_tracepoint(q,t,ix,typ,st,base,tool))
            operations.append({'index':ix,'name':command['name'],'type':typ,'status':'PREVIEWED','start_s':round(start_time,4),'end_s':round(t,4),'duration_s':round(t-start_time,4),'samples':1})
            continue
        target_world=None
        if 'target_pose' in command:target_world=_matmul(work,pose_matrix(command['target_pose']))
        target_joints=command.get('target_joints_rad')
        if typ=='MoveJ':
            if target_joints is None:
                flange=_matmul(_matmul(_inv(base),target_world),_inv(tool))
                solved=_try_ik(flange,q,model)
                if not solved['reachable']:
                    errors.append({'index':ix,'name':command['name'],'reason':'6D IK failed to reach target pose','ik':solved});break
                target_joints=solved['joints_rad']
            steps=max(2,int(math.ceil(max(abs(b-a) for a,b in zip(q,target_joints))/.08)))
            duration=max(_duration(b-a,command['speed_rad_s'],st['acceleration_rad_s2']) for a,b in zip(q,target_joints))
            for j in range(1,steps+1):
                f=j/steps;qj=[a+(b-a)*f for a,b in zip(q,target_joints)]
                trajectory.append(_tracepoint(qj,t+duration*f,ix,typ,st,base,tool))
            q=list(target_joints);t+=duration
        else:
            start_world,_=_fk_world(q,model,base,tool)
            length=math.dist([start_world[i][3] for i in range(3)],[target_world[i][3] for i in range(3)])
            angle=_distance_rotation(target_world,start_world)
            steps=max(2,min(75,int(math.ceil(max(length/.025,angle/math.radians(7))))))
            prev=q[:];points=[];failure=None
            for j in range(1,steps+1):
                frac=j/steps;tcp=_interpolate_pose(start_world,target_world,frac)
                flange=_matmul(_matmul(_inv(base),tcp),_inv(tool))
                ans=_try_ik(flange,prev,model)
                if not ans['reachable']:
                    failure={'index':ix,'name':command['name'],'sample':j,'reason':'MoveL 6D IK could not follow interpolated Cartesian pose','ik':ans};break
                nextq=ans['joints_rad']
                if max(abs(a-b) for a,b in zip(prev,nextq))>.55:
                    failure={'index':ix,'name':command['name'],'sample':j,'reason':'MoveL IK branch discontinuity > 0.55 rad'};break
                points.append(nextq);prev=nextq
            if failure:
                errors.append(failure);break  # Do not commit a partially solved MoveL
            nominal=max(.08,length/command['speed_m_s'],angle/math.radians(32))
            # Lower bound using sampled joint motion speed and acceleration assumptions.
            for a,b in zip([q]+points[:-1],points):
                nominal=max(nominal,max(_duration(y-x,1.0,st['acceleration_rad_s2']) for x,y in zip(a,b)))
            for j,nextq in enumerate(points,1):trajectory.append(_tracepoint(nextq,t+nominal*j/steps,ix,typ,st,base,tool))
            q=points[-1];t+=nominal
        operations.append({'index':ix,'name':command['name'],'type':typ,'status':'PREVIEWED','start_s':round(start_time,4),'end_s':round(t,4),'duration_s':round(t-start_time,4),'samples':len(trajectory)-1-sum(x['samples'] for x in operations)})
    # Partial result is explicit, not described as a completed robot program.
    return {'schema_version':SCHEMA,'origin':'SIMULATED','hardware_output':False,'controller_validated':False,
            'status':'PREVIEWED' if not errors else 'INCOMPLETE','model':model,'frames':{k:st[k] for k in ('base_frame','work_frame','tool_frame')},
            'operations':operations,'errors':errors,'duration_s':round(t,4),'samples':len(trajectory),
            'trajectory':trajectory,'assumptions':[
                'UR-class public DH geometry only; OEM CAD not articulated or calibrated',
                '6D damped least-squares IK; not exhaustive, singularity handling limited',
                'MoveJ time is a simplified joint acceleration bound; MoveL duration is heuristic',
                'No environment collision check, robot self-collision, payload, torque or process-force limits',
                'No machine-ready postprocessor, robot connection, controller I/O or safety certification']}


def demo(model='ur10e'):
    if model not in ROBOT_MODELS:raise ValueError('Unsupported UR-class model')
    q0=list(DEFAULT_START)
    qa=[.52,-1.35,1.57,-.43,1.48,.28]
    qb=[.56,-1.31,1.54,-.45,1.52,.32]
    # Convert FK matrices to 6D target poses; these are reachable by construction.
    a=matrix_pose(frames(qa,model)['transform']);b=matrix_pose(frames(qb,model)['transform'])
    return validate_station({'model':model,'start_joints_rad':q0,'base_frame':IDENTITY,'work_frame':IDENTITY,'tool_frame':IDENTITY,
             'instructions':[{'type':'MoveJ','name':'Approach · joint','target_joints_rad':qa,'speed_rad_s':.9},
                             {'type':'MoveL','name':'Process · linear 6D','target_pose':b,'speed_m_s':.08},
                             {'type':'Wait','name':'Process dwell','seconds':.6},
                             {'type':'MoveJ','name':'Return · joint','target_joints_rad':q0,'speed_rad_s':.9}]})


class StationLibrary:
    """Local SQLite persistence, same .sqlite3 file as other ForgeTwin workspaces."""
    def __init__(self, db_path):
        self.db_path=str(db_path);self.lock=threading.RLock()
        Path(self.db_path).parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.db_path,timeout=15.)) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS robot_studio_stations (id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL)')

    @staticmethod
    def _id(value):
        if not isinstance(value,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,48}',value):raise ValueError('Invalid station ID')
        return value

    def save(self, request):
        if not isinstance(request,dict):raise ValueError('Expected station request')
        name=request.get('name')
        if not isinstance(name,str) or not 1<=len(name.strip())<=90 or any(ord(c)<32 for c in name):raise ValueError('Invalid station name')
        station=validate_station(request.get('station'))
        key=self._id(request.get('id') or ('station-'+uuid.uuid4().hex[:12]))
        expected=request.get('expected_revision')
        with self.lock, closing(sqlite3.connect(self.db_path,timeout=15.)) as con, con:
            old=con.execute('SELECT revision FROM robot_studio_stations WHERE id=?',(key,)).fetchone()
            if old:
                if type(expected) is not int or expected != old[0]:raise ValueError('Station revision conflict; reload before saving')
                revision=old[0]+1
            else:
                if expected is not None and expected != 0:raise ValueError('New station requires expected_revision=0 or omitted')
                revision=1
            con.execute('INSERT OR REPLACE INTO robot_studio_stations (id,name,revision,payload) VALUES (?,?,?,?)',
                        (key,name.strip(),revision,json.dumps(station,sort_keys=True,allow_nan=False)))
        return {'id':key,'name':name.strip(),'revision':revision,'station':station}

    def get(self,key):
        key=self._id(key)
        with self.lock, closing(sqlite3.connect(self.db_path,timeout=15.)) as con:
            row=con.execute('SELECT name,revision,payload FROM robot_studio_stations WHERE id=?',(key,)).fetchone()
        if row is None:raise ValueError('Station not found')
        return {'id':key,'name':row[0],'revision':row[1],'station':json.loads(row[2])}

    def list(self):
        with self.lock, closing(sqlite3.connect(self.db_path,timeout=15.)) as con:
            rows=con.execute('SELECT id,name,revision FROM robot_studio_stations ORDER BY name,id LIMIT 100').fetchall()
        return {'schema_version':SCHEMA,'stations':[{'id':r[0],'name':r[1],'revision':r[2]} for r in rows]}

    def delete(self,request):
        if not isinstance(request,dict):raise ValueError('Invalid delete request')
        key=self._id(request.get('id'));rev=request.get('expected_revision')
        if type(rev) is not int or rev<1:raise ValueError('Expected revision required for deletion')
        with self.lock, closing(sqlite3.connect(self.db_path,timeout=15.)) as con, con:
            cur=con.execute('DELETE FROM robot_studio_stations WHERE id=? AND revision=?',(key,rev))
            if cur.rowcount!=1:raise ValueError('Station revision conflict or missing station')
        return {'deleted':True,'id':key}


def solve_target(data):
    """Resolve a single TCP target in the chosen work frame into a candidate joint pose."""
    if not isinstance(data,dict):raise ValueError('Expected JSON object')
    model=data.get('model','ur10e')
    if model not in ROBOT_MODELS:raise ValueError('Unsupported robot model')
    seed=_checkvec(data.get('seed_joints_rad',DEFAULT_START),6,'seed_joints_rad',7.)
    if any(not lo<=v<=hi for v,(lo,hi) in zip(seed,LIMITS)):raise ValueError('Seed outside demonstrator joint limits')
    base=pose_matrix(data.get('base_frame',IDENTITY));work=pose_matrix(data.get('work_frame',IDENTITY));tool=pose_matrix(data.get('tool_frame',IDENTITY))
    target=pose_matrix(data.get('target_pose'))
    wanted_world=_matmul(work,target)
    flange=_matmul(_matmul(_inv(base),wanted_world),_inv(tool))
    ans=_try_ik(flange,seed,model)
    achieved,_=_fk_world(ans['joints_rad'],model,base,tool)
    return {'origin':'SIMULATED','hardware_output':False,'model':model,**ans,
            'requested_tcp_world':matrix_pose(wanted_world),'achieved_tcp_world':matrix_pose(achieved),
            'warning':'IK is a numerical kinematic study, not OEM or collision-validated'}
