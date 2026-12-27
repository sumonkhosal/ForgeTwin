"""Bounded user-authored articulated visual assemblies; not hardware control or collision qualification."""
import math
import re


def validate_assemblies(p):
    from .project import num
    register = p.get('assembly_links', {})
    if not isinstance(register, dict) or len(register)>250:
        raise ValueError('Invalid assembly register')
    total=0
    for pid, rows in register.items():
        assets={a['id']:a for a in p.get('geometry',{}).get(pid,{}).get('assets',[])}
        if not isinstance(rows,list) or not rows or len(rows)>100:
            raise ValueError('Assembly requires 1–100 links per hall')
        total+=len(rows)
        if total>1000: raise ValueError('Assembly link budget exceeded')
        byid={};handover_assets=set()
        for r in rows:
            if not isinstance(r,dict): raise ValueError('Invalid assembly link')
            base={'id','asset','parent','type','origin','offset','size','joint','axis','limits','keys'}
            if set(r)-{'source','frame_rpy','axis_vector','frame_only','visible_phase','handover','color'}!=base|({'mesh'} if r.get('type')=='custom_mesh' else set()): raise ValueError('Invalid assembly link fields')
            key=r['id']; aid=r['asset']
            if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',key) or key in byid: raise ValueError('Invalid or duplicate assembly link ID')
            if not isinstance(aid,str) or aid not in assets or assets[aid]['type'] in ('wall','fence','column','roof_panel','aisle_marker'): raise ValueError('Assembly requires existing equipment')
            if not isinstance(r['parent'],str) or r['type'] not in ('box','custom_mesh') or r['joint'] not in ('fixed','revolute','prismatic') or r['axis'] not in ('x','y','z'): raise ValueError('Invalid assembly parent/type/joint/axis')
            for k,bounds in [('origin',(-30,30)),('offset',(-30,30)),('size',(.01,30))]:
                v=r[k]
                if not isinstance(v,list) or len(v)!=3 or not all(num(x,*bounds) for x in v): raise ValueError('Invalid assembly vector '+k)
            if 'frame_rpy' in r and (not isinstance(r['frame_rpy'],list) or len(r['frame_rpy'])!=3 or not all(num(x,-360,360) for x in r['frame_rpy'])):raise ValueError('Invalid fixed frame roll/pitch/yaw')
            if 'axis_vector' in r:
                v=r['axis_vector']
                if not isinstance(v,list) or len(v)!=3 or not all(num(x,-1,1) for x in v) or abs(sum(x*x for x in v)-1)>1e-6:raise ValueError('Joint axis vector must be a unit vector')
            if 'frame_only' in r and (type(r['frame_only']) is not bool or (r['frame_only'] and r['type']!='box')):raise ValueError('Invalid frame-only flag')
            if 'visible_phase' in r:
                phase=r['visible_phase']
                if not isinstance(phase,list) or len(phase)!=2 or not all(num(x,0,1) for x in phase) or phase[0]>=phase[1]:raise ValueError('Invalid workpiece visibility phase')
            if 'color' in r and (not isinstance(r['color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',r['color'])):raise ValueError('Link color must be #RRGGBB')
            if 'handover' in r:
                if type(r['handover']) is not bool:raise ValueError('Invalid handover flag')
                if r['handover']:
                    if aid in handover_assets or r.get('visible_phase',[0,0])[-1]!=1:raise ValueError('Handover requires one workpiece link or frame per equipment, visible through job end')
                    handover_assets.add(aid)
            bound={'fixed':0,'revolute':720,'prismatic':30}[r['joint']]
            lim=r['limits']; keys=r['keys']
            if not isinstance(lim,list) or len(lim)!=2 or not all(num(x,-bound,bound) for x in lim) or lim[0]>lim[1]:raise ValueError('Invalid joint limits')
            if not isinstance(keys,list) or not 2<=len(keys)<=251 or any(not isinstance(k,list) or len(k)!=2 or not num(k[0],0,1) or not num(k[1],*lim) for k in keys) or keys[0][0]!=0 or keys[-1][0]!=1 or any(a[0]>=b[0] for a,b in zip(keys,keys[1:])):raise ValueError('Keyframes must strictly increase from 0 to 1 and stay inside joint limits')
            if 'source' in r:
                src=r['source']
                if r['joint']!='revolute' or not isinstance(src,dict) or set(src)!={'sha256','filename','model','placement','joint','sign','offset_deg','duration_s','samples'}:raise ValueError('Invalid visual trajectory source')
                if not isinstance(src['sha256'],str) or not re.fullmatch(r'[0-9a-f]{64}',src['sha256']) or not isinstance(src['filename'],str) or not 1<=len(src['filename'])<=200 or not isinstance(src['model'],str) or not 1<=len(src['model'])<=80 or not num(src['placement'],0,99,True) or not num(src['joint'],1,6,True) or type(src['sign']) is not int or src['sign'] not in (-1,1) or not num(src['offset_deg'],-360,360) or not num(src['duration_s'],.0001,604800) or not num(src['samples'],1,250,True):raise ValueError('Invalid visual trajectory source values')
            if r['type']=='custom_mesh':
                m=r['mesh']
                if not isinstance(m,dict) or set(m)!={'vertices','triangles'}:raise ValueError('Invalid assembly mesh')
                vs,ts=m['vertices'],m['triangles']
                if not isinstance(vs,list) or not 3<=len(vs)<=3000 or not isinstance(ts,list) or not 1<=len(ts)<=2000 or any(not isinstance(v,list) or len(v)!=3 or not all(num(x,0,1) for x in v) for v in vs) or any(not isinstance(t,list) or len(t)!=3 or any(type(i) is not int or not 0<=i<len(vs) for i in t) or len(set(t))!=3 for t in ts):raise ValueError('Invalid assembly mesh geometry')
            byid[key]=r
        for r in rows:
            visited={r['id']}; parent=r['parent']
            while parent:
                if parent in visited or parent not in byid or byid[parent]['asset']!=r['asset']:raise ValueError('Assembly parent missing, cyclic or on another machine')
                if r.get('handover') and byid[parent].get('visible_phase',[0,1])[-1]!=1:raise ValueError('Handover ancestor must remain visible through job end')
                visited.add(parent);parent=byid[parent]['parent']
    return register


def joint_value(r,progress):
    t=0 if progress is None else max(0,min(1,progress))
    keys=r['keys']
    for (a,x),(b,y) in zip(keys,keys[1:]):
        if t<=b:return x+(y-x)*(t-a)/(b-a)
    return keys[-1][1]


def rotate(v,axis,deg):
    x,y,z=v;c,s=math.cos(math.radians(deg)),math.sin(math.radians(deg))
    return {'x':(x,c*y-s*z,s*y+c*z),'y':(c*x+s*z,y,-s*x+c*z),'z':(c*x-s*y,s*x+c*y,z)}[axis]


def axis_rotate(v, axis, deg):
    """Rodrigues rotation about a unit axis in the joint-local frame."""
    x,y,z=v; a,b,c=axis; d=math.radians(deg); co,si=math.cos(d),math.sin(d)
    dot=x*a+y*b+z*c
    cross=(b*z-c*y,c*x-a*z,a*y-b*x)
    return tuple(q*co+k*si+u*dot*(1-co) for q,k,u in zip(v,cross,axis))


def transform_point(rows, link, point, progress, values=None):
    """Link-local to equipment coordinates: T(origin) Rz(yaw) Ry(pitch) Rx(roll) J(q)."""
    byid={r['id']:r for r in rows};v=tuple(point)
    while link:
        r=byid[link];q=values[link] if values is not None and link in values else joint_value(r,progress)
        axis=r.get('axis_vector',tuple(float(c==r['axis']) for c in 'xyz'))
        if r['joint']=='revolute':v=axis_rotate(v,axis,q)
        elif r['joint']=='prismatic':v=tuple(a+q*b for a,b in zip(v,axis))
        for a,deg in zip('xyz',r.get('frame_rpy',(0,0,0))):v=rotate(v,a,deg)
        v=tuple(a+b for a,b in zip(v,r['origin']));link=r['parent']
    return v


def import_joint_study(report, filename, placement, joint, sign=1, offset=0):
    """Map actual recorded legacy-study samples to one visual revolute joint.

    No DH/frame equivalence or controller-time interpolation is inferred.
    """
    from .project import num
    from .release import import_timing,digest
    if not isinstance(report,dict) or report.get('schema_version')!='forgetwin-cam-robot-study-evidence-v032':raise ValueError('Select a ForgeTwin robot manufacturing study export')
    if not num(placement,0,99,True) or not num(joint,1,6,True) or type(sign) is not int or sign not in (-1,1) or not num(offset,-360,360):raise ValueError('Select placement and joint 1–6, sign ±1 and offset within ±360 degrees')
    timing=import_timing(report,filename,placement)
    req=report.get('request');res=report['result'];pl=res['placements'][placement]
    if not isinstance(req,dict) or not isinstance(req.get('robot'),dict):raise ValueError('Missing source robot configuration')
    robot=req['robot'];model=robot.get('model');start=robot.get('start_joints_rad');samples=pl.get('trajectory')
    if not isinstance(model,str) or not model or len(model)>80 or model!=res.get('model') or not isinstance(start,list) or len(start)!=6 or not all(num(x,-7,7) for x in start):raise ValueError('Missing or inconsistent source model/start joints')
    if not isinstance(samples,list) or not 1<=len(samples)<=250 or len(samples)!=pl['ik_targets_solved']:raise ValueError('Expected 1–250 complete source joint samples')
    def value(x):return sign*math.degrees(x)+offset
    points=[(0.,value(start[joint-1]))]
    for i,s in enumerate(samples):
        if not isinstance(s,dict) or s.get('sample_index')!=i+1 or not num(s.get('time_s'),0,604800) or not isinstance(s.get('joint_rad'),list) or len(s['joint_rad'])!=6 or not all(num(x,-7,7) for x in s['joint_rad']):raise ValueError('Invalid source trajectory sample')
        t=s['time_s'];q=value(s['joint_rad'][joint-1]);prev,old=points[-1]
        if t<prev:raise ValueError('Source time is not chronological')
        if t==prev:
            if abs(q-old)>0.001:raise ValueError('Conflicting values at identical source timestamp')
            points[-1]=(t,q)
        else:points.append((t,q))
    duration=points[-1][0]
    if duration<=0 or abs(duration-timing['seconds'])>.006:raise ValueError('Source final timestamp disagrees with cycle estimate')
    keys=[[t/duration,q] for t,q in points]
    if any(not num(q,-720,720) for _,q in keys):raise ValueError('Mapped joints exceed visual angle bounds')
    source={'sha256':digest(report),'filename':filename,'model':model,'placement':placement,'joint':joint,'sign':sign,'offset_deg':offset,'duration_s':duration,'samples':len(samples)}
    return {'keys':keys,'source':source,'limits':[min(q for _,q in keys),max(q for _,q in keys)],'notice':'Imported sample angles only. User maps the axis and pivot; sample time is normalized to job duration, not controller time; dwell and Cartesian path are not reconstructed.'}
