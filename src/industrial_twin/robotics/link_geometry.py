"""v0.34 link-local articulated geometry proxies for offline study only.

Source GLB meshes are not distributed. A link mesh must be authored in its matching
DH *post-joint* coordinate frame before its bounding spheres can be transformed.
Spheres are deliberately enclosing and may produce false-positive contacts. No
continuous collision checks or real-robot safety decisions are supported.
"""
from __future__ import annotations
import hashlib
import json
import math
from .cobot_paths import ROBOT_MODELS, ALPHA, LIMITS, _checkvec
from .studio import _matmul, pose_matrix, IDENTITY

SCHEMA = 'forgetwin-link-geometry-v034-1'
MAX_SPHERES_PER_LINK = 4


def _real(value, name, lo, hi):
    if isinstance(value, bool): raise ValueError(name+' must be a number')
    try: x=float(value)
    except (TypeError, ValueError) as exc: raise ValueError(name+' must be a number') from exc
    if not math.isfinite(x) or not lo <= x <= hi: raise ValueError(name+' outside allowed bounds')
    return x


def validate_envelopes(raw):
    """Return canonical optional per-link envelopes; do NOT imply OEM accuracy."""
    if raw is None: return None
    if not isinstance(raw,dict): raise ValueError('link_geometry must be an object')
    if raw.get('schema') != SCHEMA: raise ValueError('Unknown link_geometry schema')
    model=raw.get('model')
    if model not in ROBOT_MODELS:raise ValueError('Link geometry must name a supported six-axis robot model')
    kind = raw.get('kind')
    if kind != 'USER_SUPPLIED_BOUNDING_SPHERES':
        raise ValueError('Only explicit user-supplied bounded link geometry supported')
    if raw.get('frame_convention') != 'POST_JOINT_DH_FRAME_M_Z_UP':
        raise ValueError('Every source link must be aligned to the post-joint DH frame, metres, Z-up')
    if raw.get('license_acknowledged') is not True or raw.get('alignment_reviewed') is not True:
        raise ValueError('Source geometry requires rights acknowledgment and joint-frame alignment review')
    links=raw.get('links')
    if not isinstance(links,list) or len(links)!=6:
        raise ValueError('Exactly six separate link geometries required')
    normalized=[]
    for i,link in enumerate(links):
        if not isinstance(link,dict) or link.get('index')!=i+1:
            raise ValueError(f'Link {i+1}: index/order mismatch')
        digest=link.get('sha256')
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError(f'Link {i+1}: exact SHA-256 required')
        name=link.get('filename')
        if not isinstance(name,str) or not 1<=len(name)<=100 or any(ord(c)<32 for c in name) or '/' in name or chr(92) in name or not name.lower().endswith('.glb'):
            raise ValueError(f'Link {i+1}: invalid local GLB filename')
        spheres=link.get('spheres')
        if not isinstance(spheres,list) or not 1<=len(spheres)<=MAX_SPHERES_PER_LINK:
            raise ValueError(f'Link {i+1}: expected 1–4 conservative spheres')
        normalized_spheres=[]
        for j,sphere in enumerate(spheres):
            if not isinstance(sphere,dict):raise ValueError('Sphere must be object')
            center=_checkvec(sphere.get('center_m'),3,f'Link {i+1} sphere {j+1} center',2.)
            radius=_real(sphere.get('radius_m'),f'Link {i+1} sphere {j+1} radius',.001,.75)
            normalized_spheres.append({'center_m':center,'radius_m':radius})
        triangles=link.get('preview_triangles_local_m', [])
        if not isinstance(triangles,list) or len(triangles)>24:
            raise ValueError('Maximum 24 lightweight display triangles per link')
        visual=[]
        for k,triangle in enumerate(triangles):
            if not isinstance(triangle,list) or len(triangle)!=3:
                raise ValueError('Display triangle must contain three vertices')
            visual.append([_checkvec(v,3,f'Link {i+1} preview triangle {k+1}',2.) for v in triangle])
        normalized.append({'index':i+1,'filename':name,'sha256':digest,'spheres':normalized_spheres,
                           'preview_triangles_local_m':visual})
    return {'schema':SCHEMA,'kind':kind,'model':model,'frame_convention':'POST_JOINT_DH_FRAME_M_Z_UP',
            'license_acknowledged':True,'alignment_reviewed':True,
            'links':normalized,'geometry_verified_against_real_robot':False}


def articulation(joints,model='ur10e',base_frame=None,tool_frame=None,link_geometry=None,include_visual=False):
    if model not in ROBOT_MODELS: raise ValueError('Only UR-class DH demonstrators supported')
    joints=_checkvec(joints,6,'joints',7.)
    if any(not lo<=v<=hi for v,(lo,hi) in zip(joints,LIMITS)):
        raise ValueError('Robot joint outside demonstrator limits')
    profile=validate_envelopes(link_geometry)
    if profile and profile['model']!=model:raise ValueError('Link geometry belongs to a different robot model')
    t=pose_matrix(base_frame or IDENTITY)
    a,d=ROBOT_MODELS[model]
    frames=[];world_spheres=[];visual_triangles=[]
    for i,(q,ai,di,al) in enumerate(zip(joints,a,d,ALPHA)):
        c,s,ca,sa=math.cos(q),math.sin(q),math.cos(al),math.sin(al)
        h=[[c,-s*ca,s*sa,ai*c],[s,c*ca,-c*sa,ai*s],[0.,sa,ca,di],[0.,0.,0.,1.]]
        t=_matmul(t,h)
        frames.append([[round(v,9) for v in row] for row in t])
        if profile:
            for sphere in profile['links'][i]['spheres']:
                pos=sphere['center_m']
                center=[t[k][3]+sum(t[k][j]*pos[j] for j in range(3)) for k in range(3)]
                world_spheres.append({'link':i+1,'center_m':[round(x,7) for x in center],
                                      'radius_m':sphere['radius_m']})
            if include_visual:
                for triangle in profile['links'][i]['preview_triangles_local_m']:
                    pts=[[round(t[k][3]+sum(t[k][j]*v[j] for j in range(3)),6) for k in range(3)] for v in triangle]
                    visual_triangles.append({'link':i+1,'vertices_world_m':pts})
    tcp=_matmul(t,pose_matrix(tool_frame or IDENTITY))
    return {'schema':SCHEMA,'model':model,'joint_frames_world':frames,
            'tcp_world':[[round(v,9) for v in row] for row in tcp],
            'spheres_world':world_spheres,'preview_triangles_world':visual_triangles,'source_geometry_present':bool(profile),
            'geometry_safety_certified':False,'controller_data_calibrated':False,
            'warning':'Link-local source geometry has not been authenticated or calibrated; bounding spheres can be conservative and sampled checks can miss motion collisions.'}


def compare_pose(request):
    from .safety import check_configuration,validate_scene
    if not isinstance(request,dict):raise ValueError('Expected pose study object')
    model=request.get('model','ur10e')
    joints=request.get('joints_rad')
    base=request.get('base_frame',IDENTITY);tool=request.get('tool_frame',IDENTITY)
    scene=validate_scene(request.get('collision_scene'))
    art=articulation(joints,model,base,tool,scene.get('link_geometry'),include_visual=True)
    actual=check_configuration(joints,model,base,tool,scene)
    baseline_scene={**scene,'link_geometry':None}
    legacy=check_configuration(joints,model,base,tool,baseline_scene)
    return {'schema':SCHEMA,'articulation':art,'profile_clearance':actual,
            'uniform_capsule_reference':legacy,'simulation_only':True,'approval':False,
            'geometry_source_hashes':[x['sha256'] for x in scene['link_geometry']['links']] if scene.get('link_geometry') else [],
            'warning':'Results are proxy-vs-proxy comparisons, not clearance evidence for a physical robot.'}
