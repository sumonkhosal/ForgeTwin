"""Restricted 3-axis ball-nose surface *reference study* from exact STEP ray hits.

Not a general 3D CAM surface strategy. Valid only for continuous top-visible
heightfield patches with gentle slopes; no undercuts, islands, steep faces,
stock allowance, collision, stock engagement or finish-tolerance proof.
"""
from __future__ import annotations
import hashlib
import math
from .cad_assist import _read
from .toolpath import TOOLMAP, MACHINE, _n
from .verify3d import load_step_single_solid


def surface_preview(request):
    if not isinstance(request,dict) or request.get('operator_review_confirmed') is not True:
        raise ValueError('Surface preview requires explicit STEP orientation/setup review')
    kind,raw=_read(request.get('cad'))
    if kind!='step':raise ValueError('Surface study requires STEP')
    solid,bounds=load_step_single_solid(raw)
    mn=bounds[:3];mx=bounds[3:]
    sx,sy,sz=(mx[i]-mn[i] for i in range(3))
    if not (20<=sx<=450 and 20<=sy<=350 and 2<=sz<=160):
        raise ValueError('STEP stock envelope outside 3-axis reference limits')
    rect=request.get('rect_mm')
    if not isinstance(rect,(list,tuple)) or len(rect)!=4:
        raise ValueError('Surface patch requires rect_mm = [x,y,width,height]')
    x=_n(rect[0],'patch X',0,sx);y=_n(rect[1],'patch Y',0,sy)
    w=_n(rect[2],'patch width',12,160);h=_n(rect[3],'patch height',12,130)
    if x+w>sx or y+h>sy:raise ValueError('Surface patch exceeds STEP bounding box')
    spacing=_n(request.get('spacing_mm',4),'surface sample pitch',2,8)
    r=TOOLMAP[3]['diameter_mm']/2
    if min(x,y,sx-x-w,sy-y-h)<r+.5:raise ValueError('Keep surface patch at least cutter radius +0.5 mm inside stock edges')
    feed=_n(request.get('feed_mm_min',380),'surface reference feed',20,1200)
    rpm=_n(request.get('rpm',4000),'surface reference RPM',100,TOOLMAP[3]['max_rpm'])
    safe=_n(request.get('safe_z_mm',12),'surface safety Z',3,100)
    cols=math.ceil(w/spacing)+1;rows=math.ceil(h/spacing)+1
    if cols*rows>1350 or cols>80 or rows>80:
        raise ValueError('Surface study limited to 1350 path sample points')
    try:
        from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
        from OCP.gp import gp_Lin,gp_Pnt,gp_Dir
    except ImportError as exc:raise ValueError('OCP ray intersector unavailable') from exc
    hit=IntCurvesFace_ShapeIntersector();hit.Load(solid,1e-6)
    memo={}
    def top_height(xloc,yloc):
        key=(round(xloc,5),round(yloc,5))
        if key in memo:return memo[key]
        # Topmost face intersected by a downward ray. A missing ray or a
        # multi-valued surface is rejected by local slope continuity later.
        origin=gp_Pnt(mn[0]+xloc,mn[1]+yloc,mx[2]+1)
        hit.Perform(gp_Lin(origin,gp_Dir(0,0,-1)),0,sz+2)
        if not hit.IsDone() or not hit.NbPnt():
            raise ValueError('Surface patch has missing vertical STEP intersections')
        z=max(hit.Pnt(k).Z() for k in range(1,hit.NbPnt()+1))
        memo[key]=z
        if len(memo)>45000:raise ValueError('Ray intersection workload exceeded')
        return z
    xs=[x+w*i/(cols-1) for i in range(cols)]
    ys=[y+h*j/(rows-1) for j in range(rows)]
    heights=[[top_height(xx,yy) for xx in xs] for yy in ys]
    # Reject discontinuities/steep ramps across the requested region. A
    # steep wall or pocket falls outside this heightfield finishing prototype.
    for j in range(rows):
        for i in range(cols):
            z=heights[j][i]
            if i and abs(z-heights[j][i-1]) > .25*(xs[i]-xs[i-1])+.15:
                raise ValueError('Surface patch contains a steep change or discontinuity; 3D surfacing preview rejected')
            if j and abs(z-heights[j-1][i]) > .25*(ys[j]-ys[j-1])+.15:
                raise ValueError('Surface patch contains a steep change or discontinuity; 3D surfacing preview rejected')
    # Conservative local ball-tip clearance estimate from points within one
    # tool radius; sampled ball contact is NOT an exact offset surface.
    samples=[(0.,0.)]
    for fraction in (.2,.4,.7,1.):
        for n in range(8):
            theta=math.tau*n/8
            samples.append((r*fraction*math.cos(theta),r*fraction*math.sin(theta)))
    sample_vals=[]
    for j,yy in enumerate(ys):
        row=[]
        for i,xx in enumerate(xs):
            minimum_tip=heights[j][i]
            for ox,oy in samples[1:]:
                # Allow the contact sampling ring to extend beyond patch but
                # not beyond the stock interior.
                tx=xx+ox;ty=yy+oy
                if tx<.05 or tx>sx-.05 or ty<.05 or ty>sy-.05:continue
                radial=r-math.sqrt(max(0,r*r-ox*ox-oy*oy))
                minimum_tip=max(minimum_tip,top_height(tx,ty)-radial)
            row.append(minimum_tip-mx[2])
        sample_vals.append(row)
    lines=['(FORGETWIN 0.23 SURFACE STUDY — UNVERIFIED, DO NOT RUN ON CNC)',
           '(Approximate ball-nose contact from STEP ray samples; NOT a machining postprocessor)',
           'G21 G17 G90 G94 G54',f'G0 Z{safe:.3f}','T3 M6',f'S{int(rpm)} M3']
    path=[];at=[0.,0.,safe];distance=0.
    def mv(mode,xx=None,yy=None,zz=None):
        nonlocal at,distance
        p=[at[0] if xx is None else xx,at[1] if yy is None else yy,at[2] if zz is None else zz]
        distance+=math.dist(at,p)
        if p!=at:
            path.append({'mode':mode,'from_mm':list(at),'to_mm':list(p),'tool':3,
                         'feed_mm_min':feed if mode=='G1' else None,'operation':1})
            fields=[]
            if xx is not None:fields.append(f'X{p[0]:.3f}')
            if yy is not None:fields.append(f'Y{p[1]:.3f}')
            if zz is not None:fields.append(f'Z{p[2]:.3f}')
            lines.append(mode+' '+' '.join(fields)+(f' F{feed:.1f}' if mode=='G1' else ''))
            at=p
    for j,yy in enumerate(ys):
        inds=list(range(cols)) if j%2==0 else list(range(cols-1,-1,-1))
        start_i=inds[0]
        mv('G0',zz=safe)
        mv('G0',xx=xs[start_i],yy=yy)
        mv('G1',zz=sample_vals[j][start_i])
        for i in inds[1:]:mv('G1',xx=xs[i],yy=yy,zz=sample_vals[j][i])
    mv('G0',zz=safe)
    lines+=['M5','M30']
    return {'schema_version':'forgetwin-3axis-surface-study-v023','surface_study_3d':True,
            'cad_sha256':hashlib.sha256(raw).hexdigest(),'stock_mm':[round(v,3) for v in (sx,sy,sz)],
            'toolpath':path,'gcode':'\n'.join(lines)+'\n','tools':list(TOOLMAP.values()),
            'operations':[{'operation':1,'kind':'3d_surface_study','tool_id':3,'estimated_motion_s':None}],
            'process_plan':[{'order':1,'kind':'3D_SURFACE_STUDY','tool_id':3,'why':'Ball Ø8 / STEP ray-sampled gentle heightfield only'}],
            'surface_patch_mm':[x,y,w,h],'surface_samples':[cols,rows],
            'surface_display_grid_z_mm':[[round(v-mx[2],4) for v in row] for row in heights],
            'surface_height_range_below_top_mm':[round(min(map(min,sample_vals)),3),round(max(map(max,sample_vals)),3)],
            'estimated_cycle_s':round(distance/feed*60+10,2),'tool_changes':0,
            'selected_strategy':'STEP vertical-ray 3-axis ball-nose surface study',
            'motion_distance_mm':round(distance,2),
            'safe_z_mm':safe,'fixture_keepouts':[],
            'validated_for_machine':False,'machine_ready':False,
            'warnings':['This is an illustrative 3-axis ball-nose finishing study, not a machining strategy approved for real material.',
                        'No rest material, roughing allowance, engagement, feed adaptation, fixture/holder collision, undercut or finish-tolerance validation.',
                        'STEP surface sampled by vertical rays; local ball nose contact approximated and not exact tool/part contact.',
                        'Operations from this study must be reprogrammed and validated in qualified external CAM with a verified postprocessor.']}
