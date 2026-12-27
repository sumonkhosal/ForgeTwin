"""Versioned 3D factory workspace, virtual aisle planner and illustrative 6-axis cobot IK.

All devices and detections are synthetic. The module has no PLC, CCTV or live-video access.
The IK minimizes joint travel among planar elbow branches, not a certified robot path.
"""
from __future__ import annotations
import copy
import heapq
import json
import math
import os
from pathlib import Path
import tempfile
import threading

WIDTH, DEPTH = 24.0, 16.0
DEFAULT_ASSETS = [
    {"id":"cnc-01","type":"cnc","name":"CNC Machining Center","x":3.15,"z":-1.55,"yaw":0,"params":{"width":3.2,"depth":2.6,"height":2.65,"cycle_s":22,"door_open":0.12}},
    {"id":"conveyor-01","type":"conveyor","name":"Infeed Conveyor","x":-5.3,"z":-1.6,"yaw":0,"params":{"length":5.4,"width":1.1,"speed_mps":0.55,"direction":1,"roller_pitch":0.25}},
    {"id":"conveyor-02","type":"conveyor","name":"Outbound Conveyor","x":2.9,"z":3.4,"yaw":0,"params":{"length":4.9,"width":1.15,"speed_mps":0.38,"direction":1,"roller_pitch":0.25}},
    {"id":"cobot-01","type":"cobot","name":"6-Axis Collaborative Robot","x":-0.1,"z":-2.1,"yaw":0,"params":{"reach_m":1.75,"speed_pct":55,"payload_kg":5,"base_height":0.55}},
    {"id":"forklift-01","type":"forklift","name":"Electric Forklift FL-01","x":-8.5,"z":5.5,"yaw":0,"params":{"max_speed_mps":1.0,"fork_height_m":0.35,"load_kg":420}},
    {"id":"packager-01","type":"packager","name":"Carton Sealing & Packaging","x":8.0,"z":3.2,"yaw":0,"params":{"cycle_s":9,"carton_width":0.7,"seal_delay_s":2}},
    {"id":"rfid-01","type":"rfid","name":"RFID Portal / Reader","x":5.9,"z":5.3,"yaw":0,"params":{"range_m":2.1,"read_interval_s":1.0,"antenna_count":2}},
    {"id":"camera-01","type":"camera","name":"CCTV Zone Camera A","x":-10.0,"z":-6.6,"yaw":40,"params":{"height":4.2,"fov_deg":72,"range_m":12,"privacy_mode":True}},
    {"id":"camera-02","type":"camera","name":"CCTV Zone Camera B","x":10.5,"z":-6.6,"yaw":-30,"params":{"height":4.2,"fov_deg":72,"range_m":15,"privacy_mode":True}},
    {"id":"rack-01","type":"rack","name":"Warehouse Racking","x":-7.7,"z":-5.2,"yaw":0,"params":{"width":3.7,"depth":1.0,"height":3.1,"shelves":3}},
]
BOUNDS = {"conveyor":{"length":(1.5,10.0),"width":(0.5,2.4),"speed_mps":(0,2.5),"direction":(-1,1),"roller_pitch":(0.15,0.6)},
          "cnc":{"width":(2,6),"depth":(1.8,5),"height":(1.8,5),"cycle_s":(1,300),"door_open":(0,1)},
          "cobot_oem":{"base_height":(0,1.4),"speed_pct":(1,100)},
          "cobot":{"reach_m":(0.7,2.4),"speed_pct":(1,100),"payload_kg":(0,16),"base_height":(0.2,1.1)},
          "forklift":{"max_speed_mps":(0.1,2),"fork_height_m":(0,2.2),"load_kg":(0,1800)},
          "packager":{"cycle_s":(1,120),"carton_width":(0.3,1.4),"seal_delay_s":(0,30)},
          "rfid":{"range_m":(0.5,5),"read_interval_s":(0.1,30),"antenna_count":(1,4)},
          "camera":{"height":(2,8),"fov_deg":(30,130),"range_m":(2,20)},
          "rack":{"width":(1,8),"depth":(0.5,2.5),"height":(1,6),"shelves":(1,6)},
          "press_brake":{"width":(3,5),"depth":(1.7,3),"height":(2.0,3.2),"stroke_mm":(50,500)},
          "column_drill":{"spindle_rpm":(100,4500),"stroke_mm":(30,260),"table_height_m":(.4,1.4)},
          "robot_heavy":{"reach_m":(2.,5.0),"payload_kg":(70,1500),"cage_size_m":(4.0,12.0),"gate_state":(0,1)},
          "gantry":{"travel_x_m":(1,8.0),"travel_y_m":(1,4.5),"travel_z_m":(.5,2.8),"speed_mps":(.05,1.0)}}
FOOTPRINT = {"conveyor":(4,1),"cnc":(3.2,2.6),"cobot":(0.65,0.65),"cobot_oem":(1.2,1.2),"forklift":(1.3,2.5),"packager":(2.2,1.8),"rfid":(0.5,0.5),"camera":(0.4,0.4),"rack":(3.7,1),"gantry":(8.65,5.0),"press_brake":(4.0,2.1),"column_drill":(.85,1.1),"robot_heavy":(6.5,6.5)}
NODE_MAP = {"dock":(-9.5,5.5),"packout":(9.5,5.8),"storage":(-9.5,-3.0),"service":(0,-6.0),"infeed":(-9.5,0.0),"charging":(-10.0,7.0)}
MAX_ASSETS = 64

def _finite(value, name, lo, hi):
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} must be finite in [{lo}, {hi}]")
    return float(value)

def validate_asset(asset, width=WIDTH, depth=DEPTH):
    if not isinstance(asset, dict):
        raise ValueError("Asset must be an object")
    if type(asset.get('id')) is not str or not (1 <= len(asset['id']) <= 64) or not all(c.isascii() and (c.isalnum() or c in '-_') for c in asset['id']):
        raise ValueError("Invalid asset ID")
    typ = asset.get('type')
    if typ not in BOUNDS:
        raise ValueError("Unsupported equipment type")
    if type(asset.get('name')) is not str or not (1 <= len(asset['name']) <= 90):
        raise ValueError("Invalid asset name")
    x = _finite(asset.get('x'), 'x', -width/2+0.35, width/2-0.35)
    z = _finite(asset.get('z'), 'z', -depth/2+0.35, depth/2-0.35)
    _finite(asset.get('yaw'), 'yaw', -360, 360)
    params = asset.get('params')
    if not isinstance(params, dict):
        raise ValueError("Asset parameters must be an object")
    for key, bounds in BOUNDS[typ].items():
        if key not in params:
            raise ValueError('Missing parameter: '+key)
        _finite(params[key], key, *bounds)
    if typ == 'conveyor' and int(params['direction']) not in (-1, 1):
        raise ValueError('Belt direction must be -1 or 1')
    if typ == 'robot_heavy' and params['gate_state'] not in (0,1):
        raise ValueError('Virtual access gate state must be 0 or 1')
    if typ == 'robot_heavy' and params.get('robot_model_id'):
        from industrial_twin.robotics.heavy_catalog import model
        spec=model(params['robot_model_id'])
        if params['reach_m']!=spec['reach_m'] or params['payload_kg']!=spec['payload_kg']:
            raise ValueError('Catalog payload and reach are read-only')
        if params['cage_size_m'] < spec['reach_m']*2+.5:
            raise ValueError('Visual cell smaller than schematic reach diameter')
    if typ == 'cobot_oem':
        from industrial_twin.robotics.oem_models import MODELS
        if params.get('oem_model_id') not in MODELS:
            raise ValueError('Unknown original cobot catalog ID')
    if typ == 'camera' and params.get('privacy_mode') is not True:
        raise ValueError('Privacy mode cannot be disabled in the pilot')
    w,d = footprint(asset)
    half_x = (abs(math.cos(math.radians(asset['yaw'])))*w + abs(math.sin(math.radians(asset['yaw'])))*d)/2
    half_z = (abs(math.sin(math.radians(asset['yaw'])))*w + abs(math.cos(math.radians(asset['yaw'])))*d)/2
    if abs(x)+half_x > width/2 - 0.15 or abs(z)+half_z > depth/2 - 0.15:
        raise ValueError(f"Equipment {asset['id']} exceeds hall boundary")
    return copy.deepcopy(asset)

def footprint(asset):
    p=asset['params'];t=asset['type']
    if t=='conveyor': return (p['length'],p['width'])
    if t in ('cnc','rack','press_brake'):return (p['width'],p['depth'])
    if t=='robot_heavy':return (p['cage_size_m'],p['cage_size_m'])
    return FOOTPRINT[t]

class WorldWorkspace:
    def __init__(self, db_path):
        self.lock = threading.RLock()
        self.path = None if db_path == ':memory:' else Path(str(db_path)+'.world3d.json')
        self.revision = 1
        self.assets = copy.deepcopy(DEFAULT_ASSETS)
        if self.path and self.path.exists():
            loaded=json.loads(self.path.read_text('utf-8'))
            self._validated_assets(loaded.get('assets'))
            self.assets = copy.deepcopy(loaded['assets'])
            self.revision=int(loaded['revision'])

    @staticmethod
    def _validated_assets(assets):
        if not isinstance(assets, list) or len(assets) > MAX_ASSETS or not assets:
            raise ValueError('Workspace must contain 1..64 assets')
        ids=set()
        for asset in assets:
            validate_asset(asset)
            if asset['id'] in ids:
                raise ValueError('Duplicate asset ID')
            ids.add(asset['id'])

    def scene(self):
        with self.lock:
            return {'schema_version':'forge-3d-world-1','revision':self.revision,
                'hall':{'width_m':WIDTH,'depth_m':DEPTH},'assets':copy.deepcopy(self.assets),
                'destinations':copy.deepcopy(NODE_MAP),'data_origin':'SIMULATED',
                'capabilities':{'geometry':'procedural_3d_webgl','motion':'kinematic_demonstration',
                   'facial_recognition':False,'rfid':'synthetic','plc_outputs':False},
                'warnings':['Synthetic 3D facility, not real vendor CAD or validated dynamics',
                            'CCTV preview uses a virtual camera. No biometric identification or real camera feed.']}

    def save(self, assets, expected_revision):
        self._validated_assets(assets)
        with self.lock:
            if type(expected_revision) is not int or expected_revision != self.revision:
                raise ValueError('Workspace revision conflict: reload before saving')
            document={'schema_version':'forge-3d-world-1','revision':self.revision+1,'assets':copy.deepcopy(assets)}
            if self.path:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                fd,tmp = tempfile.mkstemp(dir=self.path.parent, prefix='.forgetwin-world-',suffix='.json')
                try:
                    with os.fdopen(fd,'w',encoding='utf-8') as file:
                        json.dump(document,file,indent=2,allow_nan=False)
                        file.flush();os.fsync(file.fileno())
                    os.replace(tmp,self.path)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
            self.assets=copy.deepcopy(assets); self.revision+=1
        return self.scene()

    def reset(self, expected_revision):
        return self.save(copy.deepcopy(DEFAULT_ASSETS), expected_revision)

def astar_route(assets, start, end, *, clearance=.55, grid=.5):
    """Illustrative 2D A* aisle routing with inflated axis-aligned static footprints."""
    if start not in NODE_MAP or end not in NODE_MAP:
        raise ValueError('Unknown aisle destination')
    lo_x=-int(WIDTH/grid/2); hi_x=int(WIDTH/grid/2)
    lo_z=-int(DEPTH/grid/2); hi_z=int(DEPTH/grid/2)
    def cell(point):return (round(point[0]/grid),round(point[1]/grid))
    src,dst=cell(NODE_MAP[start]),cell(NODE_MAP[end])
    if start==end:
        return {'from':start,'to':end,'waypoints':[list(NODE_MAP[start])], 'distance_m':0.0,'clearance_m':clearance,'validated_for_real_vehicle':False}
    occupied=set()
    for asset in assets:
        if asset['type'] in ('camera','rfid','forklift'):
            continue
        w,d=footprint(asset)
        yaw=math.radians(asset['yaw'])
        xhalf = (abs(math.cos(yaw))*w + abs(math.sin(yaw))*d)/2+clearance
        zhalf = (abs(math.sin(yaw))*w + abs(math.cos(yaw))*d)/2+clearance
        for ix in range(max(lo_x,math.floor((asset['x']-xhalf)/grid)),min(hi_x,math.ceil((asset['x']+xhalf)/grid))+1):
            for iz in range(max(lo_z,math.floor((asset['z']-zhalf)/grid)),min(hi_z,math.ceil((asset['z']+zhalf)/grid))+1):
                occupied.add((ix,iz))
    if src in occupied or dst in occupied:
        raise ValueError('Start or destination blocked by equipment clearance')
    pq=[(abs(src[0]-dst[0])+abs(src[1]-dst[1]),0,src)]
    score={src:0}; parent={}; seen=set()
    while pq:
        _,cost,current=heapq.heappop(pq)
        if current in seen:continue
        seen.add(current)
        if current==dst:break
        for dx,dz in ((1,0),(-1,0),(0,1),(0,-1)):
            nxt=(current[0]+dx,current[1]+dz)
            if not (lo_x+1<=nxt[0]<hi_x and lo_z+1<=nxt[1]<hi_z) or nxt in occupied:
                continue
            ncost=cost+1
            if ncost<score.get(nxt,1e30):
                score[nxt]=ncost;parent[nxt]=current
                heapq.heappush(pq,(ncost+abs(nxt[0]-dst[0])+abs(nxt[1]-dst[1]),ncost,nxt))
    if dst not in parent:raise ValueError('No accessible aisle route')
    path=[dst]
    while path[-1]!=src:path.append(parent[path[-1]])
    path.reverse()
    # keep turns, endpoints; compressed path segments remain on the checked grid
    selected=[path[0]]
    direction=None
    for i in range(1,len(path)):
        delta=(path[i][0]-path[i-1][0], path[i][1]-path[i-1][1])
        if direction is not None and delta!=direction:selected.append(path[i-1])
        direction=delta
    selected.append(path[-1])
    pts=[[round(ix*grid,2),round(iz*grid,2)] for ix,iz in selected]
    return {'from':start,'to':end,'waypoints':pts,'distance_m':round(score[dst]*grid,2),
        'clearance_m':clearance,'validated_for_real_vehicle':False,'planning':'grid_A_star_static_AABB'}

ARM={'base_y':0.55,'upper_m':0.95,'forearm_m':0.8,'wrist_m':0.32}
LIMITS_DEG=[(-180,180),(-155,155),(-150,150),(-180,180),(-175,175),(-180,180)]

def fk_arm(q_deg):
    if len(q_deg)!=6:raise ValueError('Expected six joint angles')
    a,b,c=[math.radians(float(q)) for q in q_deg[:3]]
    wrist_pitch=math.radians(float(q_deg[4]))
    r=(ARM['upper_m']*math.cos(b)+ARM['forearm_m']*math.cos(b+c)+ARM['wrist_m']*math.cos(b+c+wrist_pitch))
    y=ARM['base_y']+ARM['upper_m']*math.sin(b)+ARM['forearm_m']*math.sin(b+c)+ARM['wrist_m']*math.sin(b+c+wrist_pitch)
    return [round(r*math.cos(a),5),round(y,5),round(-r*math.sin(a),5)]

def solve_arm(target, current=None):
    """Analytic position IK with two elbow branches and deterministic joint-motion ranking.

    Wrist joints are illustrative. No orientation, collision, dynamics, vendor limits or safety proof.
    """
    if not isinstance(target,(list,tuple)) or len(target)!=3:
        raise ValueError('Target must be [x,y,z] in robot-base local metres')
    x,y,z=[_finite(v,'target',-3,3) for v in target]
    if current is None:current=[0,25,-50,0,25,0]
    if not isinstance(current,list) or len(current)!=6:
        raise ValueError('current must contain six joint angles')
    for i,v in enumerate(current):
        _finite(v, f'joint {i+1}',*LIMITS_DEG[i])
    a=math.atan2(-z,x)
    radius=math.hypot(x,z)-ARM['wrist_m']
    dy=y-ARM['base_y']
    l1,l2=ARM['upper_m'],ARM['forearm_m']
    d=(radius*radius+dy*dy-l1*l1-l2*l2)/(2*l1*l2)
    if not -1<=d<=1:
        return {'reachable':False,'target_m':list(target),'reason':'Outside simplified robot position workspace','candidates':[]}
    candidates=[]
    for sign in (-1,1):
        c=sign*math.acos(max(-1,min(1,d)))
        b=math.atan2(dy,radius)-math.atan2(l2*math.sin(c),l1+l2*math.cos(c))
        q=[math.degrees(a),math.degrees(b),math.degrees(c),0.,-math.degrees(b+c),0.]
        if any(qi < mn-1e-6 or qi>mx+1e-6 for qi,(mn,mx) in zip(q,LIMITS_DEG)):
            continue
        pose=fk_arm(q)
        err=math.dist(pose,[x,y,z])
        # weighted joint travel: explicitly heuristic, not a dynamic optimum
        score=sum((abs(qi-float(prev))/180)*(1 if i<3 else .35) for i,(qi,prev) in enumerate(zip(q,current)))
        candidates.append({'joints_deg':[round(a,3) for a in q],'tcp_m':pose,
                           'position_error_m':round(err,6),'travel_score':round(score,5),
                           'elbow':'up' if sign<0 else 'down'})
    candidates.sort(key=lambda it:it['travel_score'])
    return {'reachable':bool(candidates),'target_m':[x,y,z], 'selected': candidates[0] if candidates else None,
            'candidates':candidates,
            'method':'2-branch analytic position-only IK; joint-travel heuristic',
            'limitations':'Illustrative generic 6-axis configuration; wrist pose/orientation, obstacles, collision, joint torque and real manufacturer kinematics are not solved.'}
