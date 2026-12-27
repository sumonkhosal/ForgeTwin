"""Bounded collision *screening* for modelled holder, STEP target and virtual clamps.

Straight-line tool-centre motion only. NOT a complete machine/fixture collision
engine: no machine links, holders sourced from OEM, moving stock, tool bending,
or continuous solid/solid clearance validation.
"""
from __future__ import annotations
import math
import hashlib
from .toolpath import TOOLMAP, _n, run_cam


def _intersects_segment_box(a, b, low, high):
    """Conservative axis-aligned slab screen, including boundary contact."""
    lo=0.;hi=1.
    for i in range(3):
        d=b[i]-a[i]
        if abs(d)<1e-10:
            if a[i]<low[i] or a[i]>high[i]:return False
        else:
            t0=(low[i]-a[i])/d;t1=(high[i]-a[i])/d
            lo=max(lo,min(t0,t1));hi=min(hi,max(t0,t1))
            if lo>hi:return False
    return True


def screen(request):
    if not isinstance(request,dict) or not isinstance(request.get('job'),dict):
        raise ValueError('A structured CAM job is required')
    if request.get('operator_review_confirmed') is not True:
        raise ValueError('Explicit operator review of workholding/holder assumptions required')
    job=request['job'];result=run_cam(job)
    moves=result['toolpath']
    if len(moves)>2500:raise ValueError('Holder screening limited to 2500 toolpath segments')
    raw_profiles=request.get('tool_envelopes')
    if not isinstance(raw_profiles,dict) or not raw_profiles:
        raise ValueError('Tool-holder profiles must be entered explicitly; no silent OEM assumptions')
    tools={m['tool'] for m in moves if m['tool'] is not None}
    profiles={}
    for tid in tools:
        obj=raw_profiles.get(str(tid))
        if not isinstance(obj,dict):raise ValueError(f'Missing explicit holder profile for tool T{tid}')
        diameter=TOOLMAP[tid]['diameter_mm']
        holder_diameter=_n(obj.get('holder_diameter_mm'),f'T{tid} holder diameter',diameter,150)
        holder_length=_n(obj.get('holder_length_mm'),f'T{tid} holder length',1,200)
        stickout=_n(obj.get('stickout_mm'),f'T{tid} tool stickout',2,200)
        profiles[tid]=(holder_diameter/2,holder_length,stickout)
    zones=job.get('fixture_keepouts',[])
    if not isinstance(zones,list):raise ValueError('Fixture list must be array')
    if len(zones)>12:raise ValueError('Maximum 12 fixture boxes')
    stock_z=-result['stock_mm'][2]
    # G0 and G1 included: holder can hit clamps even during non-cutting moves.
    hits=[];near=[];sampled=0
    for index,m in enumerate(moves):
        tid=m['tool'];radius,length,offset=profiles[tid]
        a=m['from_mm'];b=m['to_mm']
        # Holder near-face is offset *above* tool TIP. Test its 3D swept AABB.
        a0=[a[0],a[1],a[2]+offset];b0=[b[0],b[1],b[2]+offset]
        a1=[a0[0],a0[1],a0[2]+length];b1=[b0[0],b0[1],b0[2]+length]
        for zone_index,zone in enumerate(zones):
            # run_cam already validates zones; re-interpret bounded Z geometry here.
            x,y,w,h=zone['rect_mm'];top=zone.get('top_z_mm',5.)
            # Conservative continuous holder AABB sweep = centerline expanded XY and Z.
            low=[x-radius,y-radius,stock_z-length]
            high=[x+w+radius,y+h+radius,top]
            # Shift the tip centerline Z by stickout so its holder bottom is the contact face.
            collide=_intersects_segment_box(a0,b0,low,high)
            if collide:
                hits.append({'segment':index+1,'operation':m['operation'],'tool_id':tid,
                             'fixture_index':zone_index+1,'motion':m['mode'],
                             'reason':'CONSERVATIVE_HOLDER_VS_RECTANGULAR_FIXTURE_SWEEP'})
                if len(hits)>=60:break
        sampled+=1
        if len(hits)>=60:break
    cad_matches=False;solid_flags=[];solid_status='CAD_NOT_SUPPLIED';solid_evaluated=0
    if request.get('cad') is not None:
        from .cad_assist import _read
        from .verify3d import load_step_single_solid
        from .solid_verify import _boolean, _volume, _sweep
        kind,raw=_read(request['cad'])
        if kind!='step':raise ValueError('STEP required for holder-versus-part check')
        digest=hashlib.sha256(raw).hexdigest()
        if request.get('cad_sha256') is not None and request['cad_sha256']!=digest:
            raise ValueError('STEP source fingerprint mismatch')
        part,bounds=load_step_single_solid(raw)
        stock=result['stock_mm']
        if any(abs(bounds[j+3]-bounds[j]-stock[j])>.08 for j in range(3)):
            raise ValueError('STEP envelope and job stock disagree')
        cad_matches=True
        solid_status='SAMPLED_HOLDER_SOLID_SWEEPS'
        # Only 60 potential low-holder moves permitted for bounded OCC checks.
        # When the threshold is exceeded, report INCOMPLETE, never "clear".
        possible=[]
        for idx,m in enumerate(moves):
            rad,length,stickout=profiles[m['tool']]
            a,b=m['from_mm'],m['to_mm']
            if min(a[2],b[2])+stickout>=0:continue
            possible.append((idx,m,rad,length,stickout))
        if len(possible)>60:
            solid_status='NOT_EVALUATED_TOO_MANY_LOW_HOLDER_MOVES'
        else:
            for idx,m,rad,length,stickout in possible:
                a,b=m['from_mm'],m['to_mm']
                if math.hypot(b[0]-a[0],b[1]-a[1])>1e-8 and abs(a[2]-b[2])>1e-8:
                    solid_status='INCOMPLETE_DIAGONAL_SWEEP'
                    continue
                zlow=bounds[5]+min(a[2],b[2])+stickout
                zhigh=bounds[5]+max(a[2],b[2])+stickout+length
                s1=[bounds[0]+a[0],bounds[1]+a[1],a[2]]
                s2=[bounds[0]+b[0],bounds[1]+b[1],b[2]]
                envelope=_sweep(s1,s2,rad,zlow,zhigh)
                overlap=_boolean(part,envelope,'common')
                solid_evaluated+=1
                vol=_volume(overlap)
                if vol>0.0001:
                    solid_flags.append({'segment':idx+1,'tool_id':m['tool'],
                                        'possible_overlap_mm3':round(vol,5),
                                        'reason':'IDEALIZED_HOLDER_SOLID_OVERLAPS_STEP_TARGET'})
                    if len(solid_flags)>=25:
                        solid_status='INCOMPLETE_MANY_INTERFERENCES'
                        break
    return {'schema_version':'forgetwin-holder-fixture-screen-v024',
            'screening_complete':sampled==len(moves), 'moves_checked':sampled,
            'fixture_count':len(zones),'tools_profiled':sorted(profiles),
            'holder_fixture_flags':hits,'holder_fixture_flags_count':len(hits),
            'holder_part_flags':solid_flags,'holder_part_flags_count':len(solid_flags),
            'holder_part_check_status':solid_status,'cad_target_fingerprint_validated':cad_matches,
            'holder_part_moves_evaluated':solid_evaluated,
            'screening_status':('POTENTIAL_INTERFERENCE' if hits or solid_flags else
                'NO_INTERFERENCE_IN_DECLARED_RECTANGULAR_FIXTURES' if zones else 'NO_FIXTURES_DECLARED'),
            'collision_free_certified':False,'machine_ready':False,
            'warnings':[
               'Tool-holder profiles are USER assumptions; holder represented by a vertical bounding cylinder swept as an inflated AABB (conservative false positives possible).',
               'Only declared rectangular virtual fixtures are checked. Empty fixture list means NOT VERIFIED, not no collision.',
               'Optional holder-to-STEP part contact uses bounded OCC Boolean of an idealized straight cylinder, no OEM holder mesh or angled cutter motion. It may be untested if too many moves.',
               'No real machine, axis links, holders, part-body shank clearance, mounting offsets, rotary axes, tool bending or verified NC interpolation.',
               'Positive or negative results never establish machine safety.'
            ]}
