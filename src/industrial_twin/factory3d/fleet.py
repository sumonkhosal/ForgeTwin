"""Time-expanded reservation-table planner for *synthetic* forklift aisle studies.
Collision-free under the gridded assumptions only. NOT robot/vehicle safety control.
"""
from heapq import heappush,heappop
from math import floor

NEIGHBORS=((1,0),(0,1),(-1,0),(0,-1),(0,0))

def _point(v):
    if len(v)!=2:raise ValueError('Expected 2D grid point')
    if any(type(x) is not int for x in v):raise ValueError('Grid coordinates must be integers')
    return tuple(v)

def route(start,goal,blocked=(),width=60,depth=32,occupied_by_time=None,max_steps=175,edges_by_time=None):
    """A* over (x,z,discrete time). Each step moves ≤ one grid cell or waits.
    A reserve table forbids vertex conflicts and directly opposing edge exchanges.
    """
    s,g=_point(start),_point(goal)
    if not (2<=width<=500 and 2<=depth<=500 and 1<=max_steps<=3000):
        raise ValueError('Invalid grid bounds')
    walls={_point(item) for item in blocked}
    if s in walls or g in walls: raise ValueError('Start/goal overlaps static obstacle')
    def legal(p):return 0<=p[0]<width and 0<=p[1]<depth and p not in walls
    if not legal(s) or not legal(g):raise ValueError('Start/goal outside grid')
    occupied_by_time=occupied_by_time or {}
    edges_by_time=edges_by_time or {}
    if s in occupied_by_time.get(0,set()):raise ValueError('Start reserved by another vehicle')
    frontier=[(abs(g[0]-s[0])+abs(g[1]-s[1]),0,s)]
    came={(s,0):None}; costs={(s,0):0}; visited=0
    while frontier:
        f,t,p=heappop(frontier)
        if p==g:
            positions=[];state=(p,t)
            while state is not None:
                positions.append(state[0]);state=came[state]
            return {'origin':'SIMULATED','grid_cell_m':1.0,'path':list(reversed(positions)),
                    'steps':t,'visited':visited,'validated_on_physical_vehicle':False}
        if t>=max_steps:continue
        visited+=1
        for dx,dz in NEIGHBORS:
            nextp=(p[0]+dx,p[1]+dz);nt=t+1
            if not legal(nextp):continue
            if nextp in occupied_by_time.get(nt,set()):continue
            if (nextp,p) in edges_by_time.get(t,set()):continue
            state=(nextp,nt)
            if state in costs:continue
            cost=costs[(p,t)]+1
            costs[state]=cost;came[state]=(p,t)
            h=abs(g[0]-nextp[0])+abs(g[1]-nextp[1])
            heappush(frontier,(cost+h,nt,nextp))
    raise ValueError('No route under current static/dynamic reservations')


def plan_fleet(tasks,blocked=(),width=60,depth=32,max_steps=175):
    """Plan each vehicle with global reservations; no overtaking or safety guarantees.
    All tasks share t=0; callers must provide unique initial cells.
    """
    if not isinstance(tasks,list) or not 1<=len(tasks)<=12:
        raise ValueError('Need 1..12 virtual vehicle tasks')
    reservations={}; edges={};plans=[]
    for i,task in enumerate(tasks):
        if not isinstance(task,dict) or set(task)!={'vehicle_id','start','goal'}:raise ValueError('Invalid task')
        s=_point(task['start']);g=_point(task['goal'])
        p=route(s,g,blocked,width,depth,reservations,max_steps,edges)['path']
        for t in range(max_steps+1):
            at=p[min(t,len(p)-1)]
            reservations.setdefault(t,set()).add(at)
            if t<len(p)-1:edges.setdefault(t,set()).add((p[t],p[t+1]))
        plans.append({'vehicle_id':str(task['vehicle_id']),'path':p,'steps':len(p)-1})
    return {'origin':'SIMULATED','method':'time-expanded A* with vertex/edge reservation',
            'plans':plans,'valid_under_grid_assumptions':True,
            'limitations':['No turning radius, braking, load stability, pedestrian perception or certified safety fields',
                           'Time steps are planning ticks, not guaranteed execution deadlines']}


def virtual_factory_route():
    # grid origin is hall's southwest corner; 1 metre / cell.
    return plan_fleet([
        {'vehicle_id':'FL-01','start':(2,27),'goal':(55,27)},
        {'vehicle_id':'FL-02','start':(2,25),'goal':(54,25)},
    ],width=60,depth=32,max_steps=110)
