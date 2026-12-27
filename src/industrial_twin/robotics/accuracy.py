"""Evidence-traceable joint studies. No controller interface, motion safety, or OEM geometry.

Joint offsets/axes/speeds below are transcribed from public ROS-Industrial Xacro
model descriptions linked in each profile. The manufacturer CAD is NOT bundled.
Coordinates are right-handed, metres, Z-up, and joint angles are degrees.
"""
from __future__ import annotations
import math
import xml.etree.ElementTree as ET
from .heavy_catalog import catalog

ABB = 'https://github.com/ros-industrial/abb/blob/noetic-devel/abb_irb6700_support/urdf/irb6700_235_265_macro.xacro'
YASKAWA = 'https://github.com/ros-industrial/motoman/blob/kinetic-devel/motoman_gp225_support/urdf/gp225_macro.xacro'

def joint(name, origin, axis, lower, upper, speed):
    return dict(name=name, origin_m=list(origin), axis=list(axis), min_deg=lower, max_deg=upper, max_deg_s=speed)

PROFILES = {
    'abb_irb6700': {
        'source': ABB, 'source_kind': 'ROS-Industrial, matched variant: irb6700_235_265',
        'reference_status': 'RESEARCH_GROUNDED_KINEMATIC_CHAIN_NOT_OEM_VALIDATED',
        'flange_offset_m': [0, 0, 0],
        'joints': [
            joint('J1', (0, 0, .78), (0, 0, 1), -170, 170, 100),
            joint('J2', (.32, 0, 0), (0, 1, 0), -65, 85, 90),
            joint('J3', (0, 0, 1.135), (0, 1, 0), -180, 70, 90),
            joint('J4', (0, 0, .2), (1, 0, 0), -300, 300, 170),
            joint('J5', (1.1825, 0, 0), (0, 1, 0), -130, 130, 120),
            joint('J6', (.2, 0, 0), (1, 0, 0), -360, 360, 190)
        ],
    },
    'yaskawa_gp225': {
        'source': YASKAWA, 'source_kind': 'ROS-Industrial, matched variant: gp225',
        'reference_status': 'RESEARCH_GROUNDED_KINEMATIC_CHAIN_NOT_OEM_VALIDATED',
        'flange_offset_m': [.25, 0, 0],
        'joints': [
            joint('S', (0, 0, .65), (0, 0, 1), -180, 180, 120),
            joint('L', (.325, 0, 0), (0, 1, 0), -60, 76, 97),
            joint('U', (0, 0, 1.15), (0, -1, 0), -86, 90, 115),
            joint('R', (1.225, 0, .3), (-1, 0, 0), -360, 360, 145),
            joint('B', (0, 0, 0), (0, -1, 0), -125, 125, 145),
            joint('T', (0, 0, 0), (-1, 0, 0), -360, 360, 220)
        ],
    },
}

OFFICIAL_LINKS = {
    'kuka_kr210': 'https://my.kuka.com/s/product/kr-210-r27002/01t58000005qcI1AAI?language=en_US',
    'abb_irb6700': 'https://www.abb.com/global/en/areas/robotics/downloads',
    'yaskawa_gp225': 'https://www.yaskawa.co.uk/robotics/robots/handling-assembly/productdetail/product/gp225_707',
    'fanuc_m410': 'https://www.fanuc.eu/eu-en/product/robot/m-410ic315',
    'kawasaki_bx200l': 'https://www.kawasakirobot.de/en1/products/robots/spot-welding/BX200L/index.html?language_id=3'
}

def sources():
    result=[]
    for m in catalog()['models']:
        k=m['id']; p=PROFILES.get(k)
        result.append({'id':k,'name':m['name'],'axes':m['axes'], 'payload_kg':m['payload_kg'],
                       'reach_m':m['reach_m'], 'profile_ready':p is not None,
                       'kinematics_status': p['reference_status'] if p else 'NOT_AVAILABLE_IN_THIS_BUILD',
                       'geometry_status':'ORIGINAL_SCHEMATIC_ONLY',
                       'documentation_url':OFFICIAL_LINKS.get(k,m['source_url']),
                       'kinematics_url':p['source'] if p else None,
                       'oem_cad_bundled':False})
    return {'schema':'forgetwin-robot-accuracy-v018', 'models':result,
            'note':'Research citations are not OEM approval; no controller commands and no OEM CAD redistribution.'}

def _identity():
    return [[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]]

def _mul(a,b):
    return [[sum(a[i][k]*b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]

def _trans(xyz):
    t=_identity()
    for i in range(3):t[i][3]=xyz[i]
    return t

def _rotate(axis, angle):
    x,y,z=[float(a) for a in axis]
    norm=math.sqrt(x*x+y*y+z*z)
    if norm < 1e-10:raise ValueError('A joint axis must have nonzero length')
    x,y,z=x/norm,y/norm,z/norm
    c,s=math.cos(angle),math.sin(angle);d=1-c
    t=_identity()
    r=[[c+x*x*d,x*y*d-z*s,x*z*d+y*s],
       [y*x*d+z*s,c+y*y*d,y*z*d-x*s],
       [z*x*d-y*s,z*y*d+x*s,c+z*z*d]]
    for i in range(3):
        for j in range(3):t[i][j]=r[i][j]
    return t

def _rpy(rpy):
    # URDF extrinsic fixed-axis roll/pitch/yaw: Rz(yaw) * Ry(pitch) * Rx(roll)
    t=_identity()
    for axis, angle in (([0,0,1],rpy[2]),([0,1,0],rpy[1]),([1,0,0],rpy[0])):
        t=_mul(t,_rotate(axis,angle))
    return t

def pose(profile: dict, angles: list, *, base=(0,0,0), obstacles=None, tool_offset_m=None):
    js=profile['joints']
    if not isinstance(angles,list) or len(angles)!=len(js):raise ValueError('One joint angle required for each axis')
    if len(base)!=3 or any(not isinstance(a,(int,float)) or not math.isfinite(a) or abs(a)>500 for a in base):
        raise ValueError('Base coordinates must be three finite values, within +/-500 m')
    t=_trans(base); pts=[list(base)]; states=[]
    for i,(j,q) in enumerate(zip(js,angles)):
        if not isinstance(q,(int,float)) or not math.isfinite(q) or not j['min_deg'] <= q <= j['max_deg']:
            raise ValueError(f"Joint {j['name']}: angle outside documented range [{j['min_deg']}, {j['max_deg']}] deg")
        t=_mul(t,_trans(j['origin_m']))
        if j.get('origin_rpy_rad'):
            t=_mul(t,_rpy(j['origin_rpy_rad']))
        pos=[round(t[k][3],6) for k in range(3)]
        states.append({'name':j['name'],'angle_deg':q,'origin_m':pos, 'limits_deg':[j['min_deg'],j['max_deg']],
                       'speed_limit_deg_s':j['max_deg_s']})
        pts.append(pos)
        t=_mul(t,_rotate(j['axis'],math.radians(q)))
    tool=tool_offset_m if tool_offset_m is not None else profile.get('flange_offset_m',[0,0,0])
    if len(tool)!=3 or any(not isinstance(a,(int,float)) or not math.isfinite(a) or abs(a)>5 for a in tool):
        raise ValueError('Tool offset must be a finite 3D vector of at most 5 m')
    t=_mul(t,_trans(tool))
    tcp=[round(t[k][3],6) for k in range(3)];pts.append(tcp)
    hits=_coarse_hits(pts,obstacles or [])
    return {'base_m':list(base),'tcp_m':tcp,'points_m':pts,'joints':states,
            'collision_proxy':{'detected':bool(hits),'obstacles':hits,'confidence':'INDICATIVE_LINE_SEGMENTS_ONLY',
                                'warning':'Segments omit arm thickness, gripper, exact collision meshes and self-collision; absence of hits does not mean safe.'},
            'position_only':True,'no_hardware_use':True}

def _coarse_hits(pts, obstacles):
    if not isinstance(obstacles,list) or len(obstacles)>40:raise ValueError('0..40 obstacle boxes expected')
    result=[]
    for oi,o in enumerate(obstacles):
        if not isinstance(o,dict):raise ValueError('Obstacle should be an object')
        mid=o.get('center_m');size=o.get('size_m')
        if not isinstance(mid,list) or not isinstance(size,list) or len(mid)!=3 or len(size)!=3:
            raise ValueError('Obstacle needs center_m and size_m, each 3D vectors')
        if any(not isinstance(a,(int,float)) or not math.isfinite(a) for a in mid+size) or any(s<=0 for s in size):
            raise ValueError('Obstacle parameters must be finite, positive sizes')
        if any(s>100 for s in size) or any(abs(c)>500 for c in mid):raise ValueError('Obstacle beyond allowed dimensions')
        lo=[c-s/2 for c,s in zip(mid,size)];hi=[c+s/2 for c,s in zip(mid,size)]
        for a,b in zip(pts[:-1],pts[1:]):
            low,high=0.,1.
            for i in range(3):
                d=b[i]-a[i]
                if abs(d)<1e-12:
                    if a[i]<lo[i] or a[i]>hi[i]:low=2;break
                else:
                    u,v=(lo[i]-a[i])/d,(hi[i]-a[i])/d
                    low=max(low,min(u,v));high=min(high,max(u,v))
            if low<=high:
                result.append(oi);break
    return result

def estimate_joint_lower_bound(profile, start, end):
    # joint-speed-only lower bound, not time-optimal industrial trajectory
    pose(profile,start);pose(profile,end)
    times=[abs(b-a)/j['max_deg_s'] for j,a,b in zip(profile['joints'],start,end)]
    return {'parallel_axis_min_time_s':round(max(times),6),'individual_axis_min_time_s':[round(x,6) for x in times],
            'note':'Velocity-only mathematical lower bound: acceleration, jerk, payload, controller interpolation, braking and safety not modeled'}

def profile_data(model_id):
    if model_id not in PROFILES:raise ValueError('No documented joint profile available for this model')
    p=PROFILES[model_id]
    return {'id':model_id,'source_url':p['source'],'source_kind':p['source_kind'],
            'reference_status':p['reference_status'],'joints':p['joints'],
            'flange_offset_m':p['flange_offset_m'],'note':'ROS-Industrial joint study; independent OEM verification required; no OEM meshes bundled.'}

def compute(request):
    model_id=request.get('model_id')
    if model_id not in PROFILES:raise ValueError('A supported documented joint model is required')
    p=PROFILES[model_id]
    angles=request.get('joint_angles_deg')
    out=pose(p,angles,base=request.get('base_m',[0,0,0]),obstacles=request.get('obstacles',[]),
             tool_offset_m=request.get('tool_offset_m'))
    out.update({'model_id':model_id,'source_url':p['source'],'study_accuracy':'SOURCE_BACKED_JOINT_ORIGINS_NOT_OEM_VALIDATED'})
    if 'start_angles_deg' in request:out['motion_bound']=estimate_joint_lower_bound(p,request['start_angles_deg'],angles)
    return out

def inspect_urdf(xml_text):
    """Inspect untrusted, user-supplied resolved URDF; no xacro execution or asset fetching."""
    if not isinstance(xml_text,str) or len(xml_text)>250_000:raise ValueError('URDF text must be <=250000 characters')
    if '<!DOCTYPE' in xml_text.upper() or '<!ENTITY' in xml_text.upper() or '<xacro:' in xml_text.lower():
        raise ValueError('No DTD, entities or xacro macros; expand xacro locally before import')
    try:root=ET.fromstring(xml_text)
    except ET.ParseError:raise ValueError('Invalid URDF XML') from None
    if root.tag!='robot':raise ValueError('Expected root <robot> element')
    all_joints=root.findall('joint')
    if len(all_joints)>60:raise ValueError('URDF joint count exceeds 60')
    movable=[];issues=[]
    for j in all_joints:
        if j.get('type') not in ('revolute','continuous','prismatic'):continue
        lim=j.find('limit'); axis=j.find('axis');origin=j.find('origin')
        if lim is None or lim.get('velocity') is None:
            issues.append('Missing velocity limit: '+str(j.get('name')));continue
        jt=j.get('type'); name=j.get('name') or '?'
        if jt=='continuous':issues.append('Continuous joint has no fixed angular stops: '+name)
        if jt=='prismatic':issues.append('Prismatic joint not supported by angle-only inspector: '+name)
        xyz=[float(x) for x in (origin.get('xyz','0 0 0') if origin is not None else '0 0 0').split()]
        ax=[float(x) for x in (axis.get('xyz','1 0 0') if axis is not None else '1 0 0').split()]
        if len(xyz)!=3 or len(ax)!=3 or not all(math.isfinite(x) for x in xyz+ax):raise ValueError('Invalid joint geometry')
        try:lo=float(lim.get('lower','-3.14159265359'));hi=float(lim.get('upper','3.14159265359'));v=float(lim.get('velocity'))
        except (TypeError,ValueError):raise ValueError('Invalid numeric joint limit') from None
        if not all(map(math.isfinite,[lo,hi,v])) or lo>hi or v<=0:raise ValueError('Invalid joint limits or speed')
        parent=j.find('parent'); child=j.find('child')
        movable.append({'name':name,'type':jt,'origin_m':xyz,'axis':ax,'limits_rad':[lo,hi],
                        'speed_rad_s':v,'parent':parent.get('link') if parent is not None else None,
                        'child':child.get('link') if child is not None else None})
    return {'robot_name':root.get('name'),'movable_joints':movable,'issues':issues,
            'visual_mesh_references':len(root.findall('.//visual/geometry/mesh')),
            'collision_mesh_references':len(root.findall('.//collision/geometry/mesh')),
            'source':'USER_SUPPLIED_UNVERIFIED',
            'note':'Inspection only, not calibrated FK; do not assume joint order forms a serial chain or reuse rights for meshes.'}
