"""ForgeTwin position-only robot path planner (simulator-only, not a robot controller).

UR10e-class DH sourced from Universal Robots official public kinematics tables.
Self-collision, payload dynamics, calibrated workcell geometry and real controller
limits ARE NOT validated here. Geometric screening uses approximate capsules/AABBs.
Zero third-party runtime dependencies.
"""
from __future__ import annotations
import math
from typing import Sequence

ROBOT_MODELS={
 'ur5e': ((0.,-.425,-.3922,0.,0.,0.),(.1625,0.,0.,.1333,.0997,.0996)),
 'ur10e':((0.,-.6127,-.57155,0.,0.,0.),(.1807,0.,0.,.17415,.11985,.11655)),
 'ur16e':((0.,-.4784,-.36,0.,0.,0.),(.1807,0.,0.,.17415,.11985,.11655)),
}
ALPHA=(math.pi/2,0.,0.,math.pi/2,-math.pi/2,0.)
# Conservative demonstrator limits (NOT UR published controller/operation limits).
LIMITS=tuple((-2*math.pi,2*math.pi) for _ in range(6))
TOOL_OFFSET=(0.,0.,0.)
DEFAULT_START=(.35,-1.45,1.65,-.45,1.45,.15)
DEFAULT_FINISH=(.65,-1.1,1.5,-.35,1.55,.5)

def _checkvec(v,n,tag,limit=20):
    if not isinstance(v,(list,tuple)) or len(v)!=n:raise ValueError(f'{tag} must be {n} numbers')
    try:q=[float(x) for x in v]
    except (TypeError,ValueError) as e: raise ValueError(f'{tag} must contain numbers') from e
    if any(not math.isfinite(x) or abs(x)>limit for x in q):raise ValueError(f'{tag} includes invalid or out-of-range values')
    return q

def _mul(A,B):
    return [[sum(A[i][k]*B[k][j] for k in range(4)) for j in range(4)] for i in range(4)]

def frames(q, model="ur10e"):
    if model not in ROBOT_MODELS:raise ValueError("Unsupported cobot model")
    A,D=ROBOT_MODELS[model]
    q=_checkvec(q,6,'joints',10.)
    T=[[1.,0.,0.,0.],[0.,1.,0.,0.],[0.,0.,1.,0.],[0.,0.,0.,1.]]
    points=[[0.,0.,0.]]
    for th,a,d,al in zip(q,A,D,ALPHA):
        c,s=math.cos(th),math.sin(th)
        ca,sa=math.cos(al),math.sin(al)
        H=[[c,-s*ca,s*sa,a*c], [s,c*ca,-c*sa,a*s], [0.,sa,ca,d], [0.,0.,0.,1.]]
        T=_mul(T,H); points.append([T[i][3] for i in range(3)])
    tcp=[T[i][3]+sum(T[i][j]*TOOL_OFFSET[j] for j in range(3)) for i in range(3)]
    return {'tcp_m':tcp,'link_points_m':points,'transform':T}

def _solve3(a,b):
    mat=[list(row)+[b[i]] for i,row in enumerate(a)]
    for j in range(3):
        pivot=max(range(j,3),key=lambda i:abs(mat[i][j]))
        if abs(mat[pivot][j])<1e-13: return [0.,0.,0.]
        mat[pivot],mat[j]=mat[j],mat[pivot]
        s=mat[j][j]
        for k in range(j,4):mat[j][k]/=s
        for i in range(3):
            if i==j:continue
            v=mat[i][j]
            for k in range(j,4):mat[i][k]-=v*mat[j][k]
    return [r[3] for r in mat]

def inverse_position(target,seed,iterations=220,model="ur10e"):
    target=_checkvec(target,3,'target',3.)
    q=_checkvec(seed,6,'seed',7.)
    for i,(lo,hi) in enumerate(LIMITS):q[i]=min(hi,max(lo,q[i]))
    for iteration in range(iterations):
        pos=frames(q,model)['tcp_m'];e=[target[j]-pos[j] for j in range(3)]
        err=math.sqrt(sum(x*x for x in e))
        if err<0.0025:return {'joints_rad':q,'residual_m':err,'iterations':iteration,'reachable':True}
        jac=[[0.]*6 for _ in range(3)]
        for k in range(6):
            tmp=q[:];tmp[k]+=0.00025
            p=frames(tmp,model)['tcp_m']
            for j in range(3):jac[j][k]=(p[j]-pos[j])/0.00025
        JJ=[[sum(jac[i][k]*jac[j][k] for k in range(6)) for j in range(3)] for i in range(3)]
        for j in range(3):JJ[j][j]+=.04**2
        v=_solve3(JJ,e)
        dq=[sum(jac[j][k]*v[j] for j in range(3)) for k in range(6)]
        dq=[max(-.22,min(.22,x)) for x in dq]
        if max(map(abs,dq))<1e-8:break
        # accept only improving steps, avoiding unstable overshoot near singularity
        accepted=False
        for fac in (1.,.5,.25,.125):
            trial=[max(LIMITS[k][0],min(LIMITS[k][1],q[k]+fac*dq[k])) for k in range(6)]
            p=frames(trial,model)['tcp_m']
            newerr=math.sqrt(sum((target[j]-p[j])**2 for j in range(3)))
            if newerr<err:
                q=trial;accepted=True;break
        if not accepted:break
    pos=frames(q,model)['tcp_m']
    err=math.sqrt(sum((target[j]-pos[j])**2 for j in range(3)))
    return {'joints_rad':q,'residual_m':err,'iterations':iterations,'reachable':err<.004}

def _box_distance(p,b):
    # distance to AABB (0 inside), no approximation about path integration
    lo=b['min_m'];hi=b['max_m']
    return math.sqrt(sum(max(lo[i]-p[i],0,p[i]-hi[i])**2 for i in range(3)))

def _geometry_clear(q,obstacles,margin=.045,model="ur10e"):
    pts=frames(q,model)['link_points_m']
    # Each robot linkage approximated as a capsule swept between neighboring DH origins.
    # Conservative only relative to this simplified geometry, NOT the OEM shell.
    for k in range(1,len(pts)):
        a,b=pts[k-1],pts[k]
        for t in range(13):
            p=[a[i]+(b[i]-a[i])*t/12 for i in range(3)]
            if p[2]<-.020:return False
            if any(_box_distance(p,o)<margin for o in obstacles):return False
    return True

def _interpolation_clear(q0,q1,obs,model="ur10e"):
    steps=max(2,int(math.ceil(max(abs(a-b) for a,b in zip(q0,q1))/.075)))
    for n in range(steps+1):
        q=[a+(b-a)*n/steps for a,b in zip(q0,q1)]
        if not _geometry_clear(q,obs,model=model):return False
    return True

def _duration(delta,vmax,amax):
    # Simple independent symmetric trapezoidal speed bound; not a synchronized jerk-limited trajectory.
    dist=abs(delta)
    if dist<=vmax*vmax/amax:return 2*math.sqrt(dist/amax)
    return 2*vmax/amax+(dist-vmax*vmax/amax)/vmax

def _check_obstacles(boxes):
    if not isinstance(boxes,list) or len(boxes)>12:raise ValueError('obstacles must be an array of at most 12 boxes')
    out=[]
    for i,box in enumerate(boxes):
        if not isinstance(box,dict):raise ValueError('Invalid obstacle')
        lo=_checkvec(box.get('min_m'),3,f'obstacle {i} minimum',5)
        hi=_checkvec(box.get('max_m'),3,f'obstacle {i} maximum',5)
        if any(hi[j]<=lo[j] or (hi[j]-lo[j])>3 for j in range(3)):raise ValueError('Invalid obstacle box dimensions')
        out.append({'min_m':lo,'max_m':hi})
    return out

def _candidate(seed,target,model="ur10e"):
    for q0 in (seed, [seed[0]+.15,seed[1]-.6,seed[2]+.65,seed[3],seed[4],seed[5]],
               [seed[0]-.15,seed[1]+.6,seed[2]-.65,seed[3],seed[4],seed[5]]):
        ans=inverse_position(target,q0,model=model)
        if ans['reachable']:
            return ans['joints_rad'],ans['residual_m']
    return None,None

def plan(request):
    if not isinstance(request,dict):raise ValueError('Expected JSON object')
    model=request.get('model','ur10e')
    if not isinstance(model,str) or model not in ROBOT_MODELS:raise ValueError('Unsupported cobot model')
    start=_checkvec(request.get('start_joints_rad',DEFAULT_START),6,'start_joints_rad',7.)
    if any(not lo<=v<=hi for v,(lo,hi) in zip(start,LIMITS)):raise ValueError('Start exceeds demonstrator joint limits')
    waypoints=request.get('waypoints_m')
    if waypoints is None:
        waypoints=[frames(DEFAULT_FINISH,model)['tcp_m']]
    if not isinstance(waypoints,list) or not 1<=len(waypoints)<=5:raise ValueError('Expected 1 to 5 Cartesian waypoints')
    waypoints=[_checkvec(x,3,'waypoint',3) for x in waypoints]
    vmax=float(request.get('max_velocity_rad_s',.9));amax=float(request.get('max_acceleration_rad_s2',1.5))
    if not all(math.isfinite(x) for x in (vmax,amax)) or not .05<=vmax<=2.5 or not .1<=amax<=6:raise ValueError('Invalid speed/acceleration bounds')
    obstacles=_check_obstacles(request.get('obstacles',[]))
    if not _geometry_clear(start,obstacles,model=model):
        return {'status':'NO_PATH','reason':'Start configuration conflicts with a sampled obstacle or floor proxy', 'candidates':[],'safety':'Simulation-only; never send to a physical robot'}
    start_p=frames(start,model)['tcp_m']
    variants=[('direct',waypoints)]
    # one alternate safe-height detour and two lateral detours are compared, not assumed safe
    if len(waypoints)==1:
        goal=waypoints[0]
        h=min(.95,max(start_p[2],goal[2])+.20)
        variants.extend([('raised',[[start_p[0],start_p[1],h],[goal[0],goal[1],h],goal]),
                         ('lateral_plus_y',[[start_p[0],start_p[1]+.18,start_p[2]],[goal[0],goal[1]+.18,goal[2]],goal]),
                         ('lateral_minus_y',[[start_p[0],start_p[1]-.18,start_p[2]],[goal[0],goal[1]-.18,goal[2]],goal])])
    outcomes=[]
    for name,via in variants:
        q=start[:]; p=start_p[:];joints=[q[:]];positions=[p[:]];residuals=[];bad=None
        for target in via:
            dist=math.dist(p,target)
            steps=max(1,math.ceil(dist/.12))
            for i in range(1,steps+1):
                point=[p[j]+(target[j]-p[j])*i/steps for j in range(3)]
                qnext,res=_candidate(q,point,model)
                if qnext is None:
                    bad='IK failed at a sampled Cartesian waypoint';break
                if not _interpolation_clear(q,qnext,obstacles,model):
                    bad='Collision proxy rejected interpolated joint motion';break
                q=qnext;positions.append(frames(q,model)['tcp_m']);joints.append(q[:]);residuals.append(res)
            if bad:break
            p=list(target)
        if bad:
            outcomes.append({'strategy':name,'feasible':False,'reason':bad});continue
        segment_s=[max(_duration(b[k]-a[k],vmax,amax) for k in range(6)) for a,b in zip(joints,joints[1:])]
        travel=sum(sum(abs(b[k]-a[k]) for k in range(6)) for a,b in zip(joints,joints[1:]))
        results={'strategy':name,'feasible':True,'duration_s':round(sum(segment_s),3),
                 'joint_travel_rad':round(travel,3),'tcp_path_length_m':round(sum(math.dist(a,b) for a,b in zip(positions,positions[1:])),3),
                 'max_position_error_mm':round(1000*max(residuals or [0]),2),
                 'sample_count':len(joints),
                 'trajectory':[{'t_s':round(sum(segment_s[:i]),3),'joints_rad':[round(v,5) for v in x],
                                'tcp_m':[round(v,4) for v in positions[i]],
                                'link_points_m':[[round(a,4) for a in v] for v in frames(x,model)['link_points_m']]} for i,x in enumerate(joints)]}
        outcomes.append(results)
    feasible=[x for x in outcomes if x['feasible']]
    best=min(feasible,key=lambda x:(x['duration_s'],x['joint_travel_rad'],x['strategy'])) if feasible else None
    return {'status':'PLANNED' if best else 'NO_PATH', 'recommended_strategy':best['strategy'] if best else None,
           'estimated_best_duration_s':best['duration_s'] if best else None,
           'candidates':outcomes,'robot':model.upper()+'-class position-only DH model', 'model':model,'start_tcp_m':[round(v,4) for v in start_p],
           'waypoints_m':waypoints,'obstacles':obstacles,'speed_assumptions':{'vmax_rad_s':vmax,'amax_rad_s2':amax},
           'quality':'Numerical position-IK + discretized joint and obstacle-proxy checks; no orientation constraints, self-collision, torque or jerk validation',
           'safety':'OFFLINE RESEARCH ONLY. Never execute on physical robot or use for safety approval.'}
