"""Deterministic XY height-grid cutter footprint approximation, NOT CNC verification.

Approximates flat cylindrical cutting-tool swept footprints from reference G1
segments. It ignores holder, real flute geometry, workpiece CAD/target shape,
kinematics, undercuts, feeds/chips, drill tip, and fixture geometry.
"""
from __future__ import annotations
import math
from .toolpath import TOOLMAP, _n, run_cam


def simulate(request):
    if not isinstance(request,dict) or not isinstance(request.get('job'),dict):
        raise ValueError('A CAM job object is required for stock preview')
    resolution=_n(request.get('resolution_mm',2.),'grid pitch',.75,8)
    result=run_cam(request['job'])  # authoritative current toolpath, not browser-supplied segments
    sx,sy,sz=result['stock_mm']
    nx=math.ceil(sx/resolution);ny=math.ceil(sy/resolution)
    if nx*ny>24000:
        raise ValueError('Grid exceeds 24,000 cells; increase the grid pitch')
    if len(result['toolpath'])>9000:
        raise ValueError('Path exceeds 9000 segments for bounded stock preview')
    dx=sx/nx;dy=sy/ny
    grid=[[0.]*nx for _ in range(ny)]
    affected=set();segments=0;work_budget=0
    for segment in result['toolpath']:
        if segment['mode']!='G1':continue
        a=segment['from_mm'];b=segment['to_mm']
        if min(a[2],b[2])>=0:continue
        tool=TOOLMAP[segment['tool']];radius=tool['diameter_mm']/2
        segments+=1
        i0=max(0,math.floor((min(a[0],b[0])-radius)/dx))
        i1=min(nx-1,math.floor((max(a[0],b[0])+radius)/dx))
        j0=max(0,math.floor((min(a[1],b[1])-radius)/dy))
        j1=min(ny-1,math.floor((max(a[1],b[1])+radius)/dy))
        work_budget+=(i1-i0+1)*(j1-j0+1)
        if work_budget>3_000_000:
            raise ValueError('Stock grid workload exceeds bounded preview budget; increase grid pitch or simplify operations')
        ux=b[0]-a[0];uy=b[1]-a[1];norm=ux*ux+uy*uy
        for j in range(j0,j1+1):
            y=(j+.5)*dy
            for i in range(i0,i1+1):
                x=(i+.5)*dx
                t=max(0.,min(1.,((x-a[0])*ux+(y-a[1])*uy)/norm)) if norm>1e-12 else 0.
                px=a[0]+t*ux;py=a[1]+t*uy
                if (x-px)**2+(y-py)**2>radius**2:continue
                # Vertical plunge cylinder spans endpoint minimum; inclined
                # motion uses the interpolated axial coordinate instead.
                z=min(a[2],b[2]) if norm<1e-12 else a[2]+t*(b[2]-a[2])
                depth=min(sz,max(0.,-z))
                if depth>grid[j][i]:
                    grid[j][i]=depth;affected.add((i,j))
    volume=dx*dy*sum(sum(row) for row in grid)
    total=sx*sy*sz
    return {'schema_version':'forgetwin-stock-grid-v022', 'method':'XY_GRID_FLAT_CYLINDER_ENVELOPE_APPROXIMATION',
            'validated_for_machine':False,'machine_ready':False,'is_cad_boolean':False,
            'width_cells':nx,'height_cells':ny,'cell_size_mm':[round(dx,4),round(dy,4)],
            'stock_mm':[sx,sy,sz], 'depth_grid_mm':[[round(v,2) for v in row] for row in grid],
            'estimated_removed_volume_mm3':round(volume,1),
            'estimated_removed_pct':round(100*volume/total,3),
            'estimated_remaining_volume_mm3':round(max(0,total-volume),1),
            'max_grid_depth_mm':round(max(map(max,grid)),2),
            'affected_cells':len(affected),'cutting_segments_evaluated':segments,
            'source':'REGENERATED_UNVERIFIED_CAM_TOOLPATH',
            'warnings':['This is an approximate 2.5D XY height-grid subtraction, not an exact B-Rep/voxel material-removal simulation or comparison to the CAD target.',
                        'Round flat-end cutter is assumed for ALL tool kinds, including drills and ball cutters; drill points, holders and shanks are not modeled.',
                        'Grid pitch loses features and small remaining walls; no engagement, collision, gouge, undercut or workholding proof.',
                        'G-code remains illustrative and is not qualified for controller execution.']}
