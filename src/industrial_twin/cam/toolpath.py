"""Isolated educational 2.5D CAM subset. NEVER sends NC code to any physical controller.

No stock removal / clamp / machine-frame / controller post validation is claimed.
The only emitted dialect is a deliberately small RS274-style illustrative subset.
"""
from __future__ import annotations
import math
from dataclasses import dataclass

MACHINE = {"name":"VF-2-class REFERENCE (not an OEM control profile)", "x_travel_mm":762., "y_travel_mm":406., "z_travel_mm":508., "spindle_max_rpm":8100.,"units":"mm", "controller":"RS274 educational subset", "verified_controller":False}
TOOLS = [
    {"id":1,"name":"Flat end mill Ø6","kind":"endmill","diameter_mm":6.,"max_rpm":8000,"example_feed_mm_min":540.},
    {"id":2,"name":"Flat end mill Ø10","kind":"endmill","diameter_mm":10.,"max_rpm":8000,"example_feed_mm_min":750.},
    {"id":3,"name":"Ball nose Ø8","kind":"ball","diameter_mm":8.,"max_rpm":7500,"example_feed_mm_min":480.},
    {"id":4,"name":"Twist drill Ø5","kind":"drill","diameter_mm":5.,"max_rpm":4000,"example_feed_mm_min":180.},
    {"id":5,"name":"Twist drill Ø8","kind":"drill","diameter_mm":8.,"max_rpm":3000,"example_feed_mm_min":140.},
    {"id":6,"name":"Chamfer mill Ø12","kind":"chamfer","diameter_mm":12.,"max_rpm":5500,"example_feed_mm_min":320.},
]
TOOLMAP={t['id']:t for t in TOOLS}

def _n(v, name, lo, hi):
    if type(v) not in (int,float) or not math.isfinite(v) or not lo<=v<=hi: raise ValueError(f'{name} must be finite in [{lo}, {hi}]')
    return float(v)

def _xy(v, name, stock):
    if not isinstance(v, (list,tuple)) or len(v)!=2: raise ValueError(name+' must be X,Y')
    return (_n(v[0],name+'.x',0,stock[0]), _n(v[1],name+'.y',0,stock[1]))

def _nearest(points, start):
    remaining=list(points); route=[]; at=start
    while remaining:
        i=min(range(len(remaining)), key=lambda i:(math.dist(at, remaining[i]), i))
        at=remaining.pop(i); route.append(at)
    # 2-opt open path refinement: bounded, deterministic
    for _ in range(3):
        improved=False
        for i in range(len(route)):
            for j in range(i+2,len(route)):
                candidate=route[:i]+list(reversed(route[i:j+1]))+route[j+1:]
                def cost(r):return math.dist(start,r[0])+sum(math.dist(a,b) for a,b in zip(r,r[1:])) if r else 0
                if cost(candidate)+1e-8<cost(route):route=candidate;improved=True
        if not improved:break
    return route

def _f(v):return f'{v:.3f}'

def _check_rect(rect, stock, radius=0):
    if not isinstance(rect, (list,tuple)) or len(rect)!=4: raise ValueError('Rectangle must be [x,y,width,height]')
    x=_n(rect[0],'rectangle x',0,stock[0]);y=_n(rect[1],'rectangle y',0,stock[1]);w=_n(rect[2],'rectangle width',1,stock[0]);h=_n(rect[3],'rectangle height',1,stock[1])
    if x+ w>stock[0] or y+h>stock[1]:raise ValueError('Rectangle outside stock')
    if w<=2*radius or h<=2*radius: raise ValueError('Feature narrower than cutter')
    return x,y,w,h

def run_cam(job):
    if not isinstance(job,dict): raise ValueError('CAM job must be object')
    stock=job.get('stock_mm',[180,120,20]);
    if not isinstance(stock,(list,tuple)) or len(stock)!=3:raise ValueError('stock_mm needs [width,depth,thickness]')
    sx=_n(stock[0],'stock width',20,450);sy=_n(stock[1],'stock depth',20,350);sz=_n(stock[2],'stock thickness',2,160)
    stock=(sx,sy,sz)
    safe=_n(job.get('safe_z_mm',12),'safe Z',3,100)
    rapid=_n(job.get('rapid_mm_min',5000),'rapid feed',200,20000)
    # Optional virtual tool-center keepout boxes. Not real cutter / fixture collision verification.
    keepouts=[]
    for index, zone in enumerate(job.get('fixture_keepouts', [])):
        if not isinstance(zone,dict): raise ValueError('Fixture keepout must be an object')
        x,y,w,h=_check_rect(zone.get('rect_mm'),stock)
        top=_n(zone.get('top_z_mm',5),f'fixture {index} top Z',-sz,100)
        keepouts.append((x,y,w,h,top))
    if len(keepouts)>12:raise ValueError('Maximum 12 virtual keepout zones')
    ops=job.get('operations')
    if not isinstance(ops,list) or not 1<=len(ops)<=20: raise ValueError('Provide 1..20 operations')
    moves=[]; lines=['(FORGETWIN 0.20 SIMULATION ONLY - NOT MACHINE VERIFIED)','(No controller, clamps, fixturing, stock removal or tool offsets validated)', 'G21 G17 G90 G94 G54',f'G0 Z{_f(safe)}']
    total_length=0.; motion_sec=0.; toolchanges=0; current=(0.,0.,safe); current_tool=None;current_op=0
    op_records=[]; baseline_sec=0.
    def move(mode,x=None,y=None,z=None,feed=None):
        nonlocal current, total_length, motion_sec
        p=(current[0] if x is None else float(x), current[1] if y is None else float(y), current[2] if z is None else float(z))
        if p[0]<0 or p[0]>MACHINE['x_travel_mm'] or p[1]<0 or p[1]>MACHINE['y_travel_mm'] or p[2]<-MACHINE['z_travel_mm'] or p[2]>100: raise ValueError('Tool-center point outside reference machine work envelope')
        if mode=='G0' and (p[0]!=current[0] or p[1]!=current[1]) and (p[2]<safe-1e-8 or current[2]<safe-1e-8):raise ValueError('Unsafe horizontal rapid below clearance plane')
        # Axis-aligned swept point test, expanded in XY by cutter radius. This deliberately
        # refuses ambiguous paths in declared virtual keepouts, but does not model shanks/holders.
        radius=TOOLMAP[current_tool]['diameter_mm']/2 if current_tool in TOOLMAP else 0
        for i,(bx,by,bw,bh,bt) in enumerate(keepouts):
            bounds=((bx-radius,bx+bw+radius),(by-radius,by+bh+radius),(-MACHINE['z_travel_mm'],bt))
            lo,hi=0.,1.
            for coord,(minv,maxv) in enumerate(bounds):
                d=p[coord]-current[coord]
                if abs(d)<1e-10:
                    if not minv<current[coord]<maxv: lo=2.;break
                else:
                    a=(minv-current[coord])/d;b=(maxv-current[coord])/d
                    lo=max(lo,min(a,b));hi=min(hi,max(a,b))
            if lo<=hi and lo<=1 and hi>=0:
                raise ValueError(f'Virtual fixture keepout {i+1} intersects tool-center motion; review setup')
        length=math.dist(p,current)
        speed=rapid if mode=='G0' else float(feed)
        motion_sec+=60*length/speed;total_length+=length
        if length>1e-10:
            fields=' '.join(axis+_f(v) for axis,v,old in zip('XYZ',p,current) if abs(v-old)>1e-8)
            lines.append(f'{mode} {fields}'+ (f' F{_f(speed)}' if mode=='G1' else ''))
            moves.append({'from_mm':list(current),'to_mm':list(p),'mode':mode,'tool':current_tool,'feed_mm_min':speed,'operation':current_op})
        current=p
        if len(moves)>15000:raise ValueError('CAM preview exceeds 15,000 motion segments')
    for k,op in enumerate(ops):
        current_op=k+1
        if not isinstance(op,dict) or op.get('type') not in ('drill','contour','face','pocket','rest_pocket'):raise ValueError('Unsupported operation')
        kind=op['type']; tid=op.get('tool_id',4 if kind=='drill' else 2)
        if type(tid) is not int or tid not in TOOLMAP:raise ValueError('Unknown tool ID')
        tool=TOOLMAP[tid]
        if (kind=='drill' and tool['kind']!='drill') or (kind!='drill' and tool['kind'] not in ('endmill','ball')):raise ValueError('Tool incompatible with operation')
        feed=_n(op.get('feed_mm_min',tool['example_feed_mm_min']),'feed',20,2500)
        rpm=_n(op.get('rpm',min(tool['max_rpm'],5000)),'rpm',100,MACHINE['spindle_max_rpm'])
        if rpm>tool['max_rpm']:raise ValueError('RPM exceeds illustrative tool limit')
        depth=_n(op.get('depth_mm',5),'depth',0.2,sz)
        if current_tool!=tid:
            move('G0',z=safe);lines.extend(['M5', f'T{tid} M6',f'S{int(rpm)} M3'])
            current_tool=tid;toolchanges+=1
        else: lines.append(f'S{int(rpm)} M3')
        op_start=motion_sec; lines.append(f'(OP {k+1}: {kind.upper()} - simulation geometry only)')
        if kind=='drill':
            pts=op.get('points_mm')
            if not isinstance(pts,list) or not 1<=len(pts)<=80:raise ValueError('Provide 1..80 drill points')
            points=[_xy(v,'hole',stock) for v in pts]
            r=tool['diameter_mm']/2
            if any(px<r or py<r or px>sx-r or py>sy-r for px,py in points):raise ValueError('Drill diameter extends beyond stock')
            # straight drill plunges only, no peck/coolant/fixture verification
            start_xy=(current[0],current[1])
            before=sum(math.dist(a,b) for a,b in zip([start_xy]+points, points))
            routed=_nearest(points,(current[0],current[1])) if op.get('optimize_order',True) else points
            after=sum(math.dist(a,b) for a,b in zip([(current[0],current[1])]+routed, routed))
            baseline_sec+=max(0,before-after)*60/rapid
            for px,py in routed:
                move('G0',z=safe);move('G0',x=px,y=py);move('G1',z=-depth,feed=feed);move('G0',z=safe)
        elif kind=='contour':
            x,y,w,h=_check_rect(op.get('rect_mm',[20,20,90,60]),stock)
            r=tool['diameter_mm']/2
            # Outside contour around selected rectangle; tool center must remain within stock.
            x0=x-r;y0=y-r;x1=x+w+r;y1=y+h+r
            if min(x0,y0)<0 or x1>sx or y1>sy:raise ValueError('Outside-contour cutter center outside stock')
            step=_n(op.get('stepdown_mm',3),'stepdown',0.2,15)
            move('G0',z=safe);move('G0',x=x0,y=y0)
            levels=[]; level=0.
            while level<depth-1e-8:
                level=min(depth,level+step);levels.append(level)
            for level in levels:
                move('G1',z=-level,feed=feed)
                for px,py in [(x1,y0),(x1,y1),(x0,y1),(x0,y0)]:move('G1',x=px,y=py,feed=feed)
                if level!=levels[-1]: move('G0',z=safe);move('G0',x=x0,y=y0)
            move('G0',z=safe)
        elif kind=='rest_pocket':
            # Restricted v0.27 corner cleanup, NOT arbitrary 3D rest machining.
            # Explicitly admit only the four corner-diagonal moves used by the
            # modeled Ø10 -> Ø6 flat-endmill reference study.
            if tid != 1:
                raise ValueError('Restricted rest_pocket requires Ø6 flat end mill T1')
            x,y,w,h=_check_rect(op.get('rect_mm'),stock,5)
            paths=op.get('paths')
            if not isinstance(paths,list) or not 1<=len(paths)<=320:
                raise ValueError('Restricted rest_pocket requires 1..320 modeled corner strokes')
            corners=[((x+5,y+5),(x+3,y+3)),
                     ((x+w-5,y+5),(x+w-3,y+3)),
                     ((x+w-5,y+h-5),(x+w-3,y+h-3)),
                     ((x+5,y+h-5),(x+3,y+h-3))]
            seen=set()
            for row in paths:
                if not isinstance(row,dict):raise ValueError('Invalid rest corner stroke')
                d=_n(row.get('depth_mm'),'rest depth',.2,depth)
                pts=row.get('points_mm')
                if not isinstance(pts,list) or len(pts)!=2:
                    raise ValueError('Rest corner stroke must have exactly two XY points')
                start=_xy(pts[0],'rest start',stock)
                finish=_xy(pts[1],'rest end',stock)
                corner=next((idx for idx,(a,b) in enumerate(corners)
                             if math.dist(start,a)<1e-5 and math.dist(finish,b)<1e-5),None)
                if corner is None:
                    raise ValueError('Rest stroke is not an approved short corner diagonal')
                signature=(round(d,7),corner)
                if signature in seen: raise ValueError('Repeated rest corner stroke')
                seen.add(signature)
                move('G0',z=safe)
                move('G0',x=start[0],y=start[1])
                move('G1',z=-d,feed=feed)
                move('G1',x=finish[0],y=finish[1],feed=feed)
                move('G0',z=safe)
        elif kind=='pocket':
            x,y,w,h=_check_rect(op.get('rect_mm',[25,25,65,45]),stock,tool['diameter_mm']/2)
            r=tool['diameter_mm']/2
            step=_n(op.get('stepdown_mm',2),'stepdown',0.2,15)
            stepover=_n(op.get('stepover_pct',45),'stepover %',10,80)/100*tool['diameter_mm']
            levels=[];level=0.
            while level<depth-1e-8:
                level=min(depth,level+step);levels.append(level)
                if len(levels)>80:raise ValueError('Too many pocket depth levels')
            lanes=[y+r]; yy=y+r
            while yy+stepover < y+h-r-1e-8:
                yy+=stepover;lanes.append(yy)
            if y+h-r-lanes[-1]>1e-7:lanes.append(y+h-r)
            if len(lanes)>200:raise ValueError('Too many pocket raster lanes')
            pattern=op.get('pattern','raster')
            if pattern not in ('raster','offset','raster_y','oneway_x'):
                raise ValueError('Pocket pattern must be raster, raster_y, oneway_x or offset')
            if pattern=='raster':
                for level in levels:
                    move('G0',z=safe);move('G0',x=x+r,y=lanes[0]);move('G1',z=-level,feed=feed)
                    for i,yy in enumerate(lanes):
                        move('G1',x=x+w-r if i%2==0 else x+r,y=yy,feed=feed)
                        if i+1<len(lanes):move('G1',y=lanes[i+1],feed=feed)
                    move('G0',z=safe)
            elif pattern=='raster_y':
                # Orthogonal zig-zag: Y cutting strokes at X stepping pitch.
                cols=[x+r]; xx=x+r
                while xx+stepover<x+w-r-1e-8:
                    xx+=stepover;cols.append(xx)
                if x+w-r-cols[-1]>1e-7:cols.append(x+w-r)
                if len(cols)>200:raise ValueError('Too many orthogonal pocket lanes')
                for level in levels:
                    move('G0',z=safe);move('G0',x=cols[0],y=y+r);move('G1',z=-level,feed=feed)
                    for i,xx in enumerate(cols):
                        move('G1',x=xx,y=y+h-r if i%2==0 else y+r,feed=feed)
                        if i+1<len(cols):move('G1',x=cols[i+1],feed=feed)
                    move('G0',z=safe)
            elif pattern=='oneway_x':
                # Every stroke has the same cutting direction; only reposition at safe Z.
                for level in levels:
                    for yy in lanes:
                        move('G0',z=safe);move('G0',x=x+r,y=yy)
                        move('G1',z=-level,feed=feed)
                        move('G1',x=x+w-r,y=yy,feed=feed)
                        move('G0',z=safe)
            else:
                # Concentric rectangular offsets from boundary inward.  A simple
                # reference strategy, not trochoidal/adaptive constant-engagement milling.
                # Every loop remains tool-center inset by >= radius.
                loops=[];inset=0.
                while True:
                    x0=x+r+inset;y0=y+r+inset
                    x1=x+w-r-inset;y1=y+h-r-inset
                    if x0>x1+1e-8 or y0>y1+1e-8:break
                    loops.append((x0,y0,x1,y1))
                    if len(loops)>240:raise ValueError('Too many offset pocket loops')
                    inset+=stepover
                if not loops:raise ValueError('Pocket is too small for offset pattern')
                for level in levels:
                    move('G0',z=safe);move('G0',x=loops[0][0],y=loops[0][1]);move('G1',z=-level,feed=feed)
                    for x0,y0,x1,y1 in loops:
                        move('G1',x=x0,y=y0,feed=feed)
                        move('G1',x=x1,y=y0,feed=feed)
                        move('G1',x=x1,y=y1,feed=feed)
                        move('G1',x=x0,y=y1,feed=feed)
                        move('G1',x=x0,y=y0,feed=feed)
                    # Cover narrow final center slot/spot if no complete inner loop fits.
                    # Reference-only — not an engagement-aware pocket algorithm.
                    cx=x+w/2;cy=y+h/2
                    move('G1',x=cx,y=cy,feed=feed)
                    move('G0',z=safe)
        else: # face, zigzag finish passes on rectangle, at a single depth
            x,y,w,h=_check_rect(op.get('rect_mm',[20,20,100,60]),stock,tool['diameter_mm']/2)
            r=tool['diameter_mm']/2
            stepover=_n(op.get('stepover_pct',55),'stepover %',10,80)/100*tool['diameter_mm']
            levels=[];yy=y+r
            while yy<y+h-r-1e-8:
                levels.append(yy);yy+=stepover
            levels.append(y+h-r)
            if len(levels)>250:raise ValueError('Too many passes')
            move('G0',z=safe);move('G0',x=x+r,y=levels[0]);move('G1',z=-depth,feed=feed)
            for i,yy in enumerate(levels):
                end_x=x+w-r if i%2==0 else x+r
                move('G1',x=end_x,y=yy,feed=feed)
                if i+1<len(levels):move('G1',y=levels[i+1],feed=feed)
            move('G0',z=safe)
        op_records.append({'operation':k+1,'kind':kind,'tool_id':tid,'estimated_motion_s':round(motion_sec-op_start,3)})
    move('G0',z=safe);lines.extend(['M5','M30'])
    # time explicitly approximate, no acceleration, controller dwell or spindle warmup
    total_sec=motion_sec+max(0,toolchanges-1)*8+10
    warnings=['SIMULATION ONLY — generated G-code has NOT been run through a controller-specific interpreter or verified on equipment.', 'No clamp/fixture, cutter engagement, stock removal, chip evacuation, spindle acceleration or machine-specific collision validation.', 'Feeds/speeds are adjustable illustrative assumptions, not validated material/tool recommendations.']
    return {'schema_version':'forgetwin-cam-1','origin':'SYNTHETIC','validated_for_machine':False, 'machine':MACHINE,'tools':TOOLS,'stock_mm':list(stock),'safe_z_mm':safe,'operations':op_records,'gcode':'\n'.join(lines)+'\n','toolpath':moves,'tool_changes':max(0,toolchanges-1), 'motion_distance_mm':round(total_length,2), 'estimated_cycle_s':round(total_sec,2), 'estimated_motion_s':round(motion_sec,2), 'illustrative_drill_order_saving_s':round(baseline_sec,3), 'warnings':warnings,'fixture_keepouts':job.get('fixture_keepouts',[])}

SAMPLE_CAM={'stock_mm':[180,120,20],'safe_z_mm':12,'operations':[{'type':'drill','tool_id':4,'points_mm':[[25,22],[130,80],[28,86],[140,20]],'depth_mm':9,'optimize_order':True},{'type':'contour','tool_id':2,'rect_mm':[40,30,96,62],'depth_mm':5,'stepdown_mm':2.5}]}
