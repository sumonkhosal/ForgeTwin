"""Deterministic, offline motion profile visualizer (not machine control).

Independent rest-to-rest trapezoidal profiles for segments, including triangular
profiles for short moves. Does NOT model jerk, torque, obstacle clearance,
controller blending or actual machine limits. All units SI.
"""
from __future__ import annotations
import math

SCHEMA = 'forgetwin-motion-study-1'
DEFAULT_WAYPOINTS = [[0.0,0.0,0.45],[0.35,0.08,0.48],[0.55,0.22,0.42],[0.72,0.27,0.52]]


def _finite(value,name,lo,hi):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError(f'{name} must be a finite number between {lo} and {hi}')
    return float(value)


def _points(values):
    if not isinstance(values,list) or not 2<=len(values)<=20:
        raise ValueError('Please supply 2..20 Cartesian waypoints')
    return [[_finite(c,f'point {i} axis {a}',-30,30) for a,c in zip('xyz',row)] if isinstance(row,list) and len(row)==3 else _bad_point() for i,row in enumerate(values)]


def _bad_point():
    raise ValueError('Waypoints must contain [X, Y, Z] in metres')


def _segment(length,vmax,amax):
    if length<=1e-12:return {'length_m':0.,'t_acc_s':0.,'t_cruise_s':0.,'t_total_s':0.,'peak_mps':0.,'accel_mps2':amax}
    t_acc=vmax/amax
    if length < vmax*vmax/amax:
        t_acc=math.sqrt(length/amax); t_cruise=0.;peak=amax*t_acc
    else:
        t_cruise=(length-vmax*vmax/amax)/vmax;peak=vmax
    return {'length_m':length,'t_acc_s':t_acc,'t_cruise_s':t_cruise,'t_total_s':2*t_acc+t_cruise,'peak_mps':peak,'accel_mps2':amax}


def _at(seg,t):
    ta,tc,a,v=seg['t_acc_s'],seg['t_cruise_s'],seg['accel_mps2'],seg['peak_mps']
    T=seg['t_total_s']
    if T<=0:return seg['length_m'],0.,0.
    t=min(T,max(0,t))
    if t<ta:return .5*a*t*t,a*t,a
    if t<ta+tc:return .5*a*ta*ta+v*(t-ta),v,0.
    r=T-t
    return seg['length_m']-.5*a*r*r,a*r,-a if r>1e-10 else 0.


def profile(request):
    if not isinstance(request,dict):raise ValueError('Expected motion configuration object')
    points=_points(request.get('points_m',DEFAULT_WAYPOINTS))
    velocity=_finite(request.get('max_velocity_mps',.45),'maximum velocity m/s',.01,3.)
    acceleration=_finite(request.get('max_acceleration_mps2',.8),'maximum acceleration m/s²',.02,8.)
    scale=_finite(request.get('speed_override',1.),'speed override',.1,2.)
    dwell=_finite(request.get('dwell_s',.4),'waypoint dwell seconds',0.,30.)
    sample_dt=_finite(request.get('sample_interval_s',.08),'sample interval seconds',.02,.5)
    vmax=velocity*scale
    # Override scales time but not the specified acceleration limit; shortening
    # segments can therefore remain acceleration-limited.
    segments=[];samples=[];tbase=0.;total_length=0.
    samples.append({'t_s':0.,'position_m':points[0], 'distance_m':0.,'speed_mps':0.,'acceleration_mps2':0.,'segment':0,'phase':'START'})
    for i,(start,end) in enumerate(zip(points,points[1:])):
        length=math.dist(start,end); motion=_segment(length,vmax,acceleration)
        seg={**motion,'index':i+1,'start_m':start,'target_m':end,'start_time_s':tbase,'end_motion_s':tbase+motion['t_total_s']}
        count=max(1,math.ceil(motion['t_total_s']/sample_dt))
        for j in range(1,count+1):
            local=motion['t_total_s']*j/count
            distance,speed,acc=_at(motion,local)
            fraction=distance/length if length>1e-12 else 1.
            samples.append({'t_s':round(tbase+local,5),'position_m':[round(start[k]+(end[k]-start[k])*fraction,5) for k in range(3)],
                'distance_m':round(total_length+distance,5),'speed_mps':round(speed,5),'acceleration_mps2':round(acc,5),
                'segment':i+1,'phase':'ACCEL' if local<motion['t_acc_s'] else 'CRUISE' if local<motion['t_acc_s']+motion['t_cruise_s'] else 'DECEL'})
        tbase+=motion['t_total_s'];total_length+=length
        if dwell and i<len(points)-2:
            samples.append({'t_s':round(tbase+dwell,5),'position_m':end,'distance_m':round(total_length,5),'speed_mps':0.,'acceleration_mps2':0.,'segment':i+1,'phase':'DWELL'})
            tbase+=dwell
        segments.append({**seg,'end_time_s':round(tbase,5),'dwell_after_s':dwell if i<len(points)-2 else 0.})
    if tbase>3600:raise ValueError('Cycle exceeds maximum duration (3600 s)')
    # Uniform upper bound independently of number of segments, including dense paths.
    if len(samples)>10000:raise ValueError('Motion profile too dense; increase sampling interval')
    summary={'cycle_time_s':round(tbase,4),'motion_time_s':round(sum(s['t_total_s'] for s in segments),4),
        'dwell_time_s':round(dwell*max(0,len(points)-2),4),'distance_m':round(total_length,5),
        'peak_speed_mps':round(max(s['peak_mps'] for s in segments),4),'peak_acceleration_mps2':round(acceleration,4),
        'mean_path_speed_mps':round(total_length/tbase,5) if tbase>0 else 0.,'segment_count':len(segments)}
    all_accel_limited=all(s['t_cruise_s']<=1e-9 for s in segments)
    insight=('All moves are acceleration-limited. Increasing the velocity limit alone will not shorten the cycle; study acceleration or dwell instead.'
             if all_accel_limited else 'Longer moves include cruise at the velocity limit. Compare velocity overrides alongside dwell and acceleration bounds.')
    comparisons=[]
    for label,factor in [('ECO',.65),('CURRENT',1.),('FASTER',1.3)]:
        v=min(3.,vmax*factor)
        move=sum(_segment(s['length_m'],v,acceleration)['t_total_s'] for s in segments)
        comparisons.append({'mode':label,'velocity_limit_mps':round(v,4),'estimated_cycle_s':round(move+summary['dwell_time_s'],4),
                            'note':'Estimated independent rest-to-rest segment profiles'})
    return {'schema_version':SCHEMA,'source':'SIMULATED_ONLY','config':{'max_velocity_mps':velocity,'max_acceleration_mps2':acceleration,
        'speed_override':scale,'dwell_s':dwell,'sample_interval_s':sample_dt},'points_m':points,'segments':segments,
        'samples':samples,'summary':summary,'comparisons':comparisons,'bottleneck_insight':insight,
        'warnings':['Illustrative trapezoidal Cartesian motion; not a robot joint or CNC controller trajectory.',
            'No swept-geometry collision checking, jerk, torque, payload dynamics, blending or machine authorization.',
            'All waypoints refer to a local planning frame; confirm base/world transforms before any real planning.']}
