"""Bounded CAD-to-stock **voxel** comparison for an operator-reviewed 3-axis CAM study.

Real OCCT STEP solid classification is used at voxel centers. Cutter envelopes are
approximate, NOT solid B-Rep subtraction, collision detection, dimensional
inspection, or certified machine verification. No physical CNC output.
"""
from __future__ import annotations

import hashlib
import math
import os
import tempfile
from .cad_assist import _read
from .toolpath import TOOLMAP, _n, run_cam


def load_step_single_solid(raw):
    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.BRepCheck import BRepCheck_Analyzer
        from OCP.TopAbs import TopAbs_SOLID
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    except ImportError as exc:
        raise ValueError('3D target comparison requires optional OpenCascade/OCP (install requirements-cam-v022.txt)') from exc
    from .cad_analyzer import _bounds
    with tempfile.TemporaryDirectory(prefix='forgetwin-3d-') as directory:
        filename=os.path.join(directory,'model.step')
        with open(filename,'wb') as handle:handle.write(raw)
        reader=STEPControl_Reader()
        if reader.ReadFile(filename)!=IFSelect_RetDone or reader.TransferRoots()==0:
            raise ValueError('STEP import could not be completed')
        shape=reader.OneShape()
        it=TopExp_Explorer(shape,TopAbs_SOLID)
        solids=[]
        while it.More():
            solids.append(TopoDS.Solid_s(it.Current()))
            if len(solids)>1:break
            it.Next()
        if len(solids)!=1:
            raise ValueError('3D target comparison requires exactly one STEP solid; assemblies and shells are unsupported')
        solid=solids[0]
        if not BRepCheck_Analyzer(solid).IsValid():
            raise ValueError('STEP solid is topologically invalid')
        bounds=_bounds(solid)
        if any(not math.isfinite(v) for v in bounds) or any(bounds[i+3]-bounds[i]<=0 for i in range(3)):
            raise ValueError('Invalid STEP solid bounds')
    return solid, bounds


def _tool_tip_thresholds(moves, nx, ny, dx, dy):
    """Minimum cutter bottom per XY voxel center for G1 sweeps only.

    Flat mills and drills: vertical cylindrical envelope. Ball end: spherical
    lower hemisphere plus cylindrical shank. Neither is a cutting-load model.
    """
    deepest=[[math.inf]*nx for _ in range(ny)]
    budget=0;cut_moves=0
    for m in moves:
        if m['mode']!='G1':continue
        a,b=m['from_mm'],m['to_mm']
        if min(a[2],b[2])>=0:continue
        tool=TOOLMAP[m['tool']];rad=tool['diameter_mm']/2
        x0=max(0,math.floor((min(a[0],b[0])-rad)/dx))
        x1=min(nx-1,math.floor((max(a[0],b[0])+rad)/dx))
        y0=max(0,math.floor((min(a[1],b[1])-rad)/dy))
        y1=min(ny-1,math.floor((max(a[1],b[1])+rad)/dy))
        if x0>x1 or y0>y1:continue
        budget+=(x1-x0+1)*(y1-y0+1)
        if budget>3_000_000:
            raise ValueError('3D comparison cutting-sweep budget exceeded; increase pitch or simplify toolpath')
        ux,uy=b[0]-a[0],b[1]-a[1]
        norm=ux*ux+uy*uy
        for j in range(y0,y1+1):
            y=(j+.5)*dy
            for i in range(x0,x1+1):
                x=(i+.5)*dx
                t=max(0.,min(1.,((x-a[0])*ux+(y-a[1])*uy)/norm)) if norm>1e-12 else 0.
                qx=a[0]+t*ux;qy=a[1]+t*uy
                d2=(x-qx)**2+(y-qy)**2
                if d2>rad*rad:continue
                z=min(a[2],b[2]) if norm<1e-12 else a[2]+t*(b[2]-a[2])
                if tool['kind']=='ball':
                    z+=rad-math.sqrt(max(0,rad*rad-d2))
                deepest[j][i]=min(deepest[j][i],z)
        cut_moves+=1
    return deepest,budget,cut_moves


def verify(request):
    if not isinstance(request,dict) or not (isinstance(request.get('job'),dict) or isinstance(request.get('surface_request'),dict)):
        raise ValueError('A CAM job or STEP-based 3D surface request is required')
    if request.get('operator_review_confirmed') is not True:
        raise ValueError('Explicit operator review of STEP orientation, stock datum and setup required')
    kind,raw=_read(request.get('cad'))
    if kind!='step':raise ValueError('3D target comparison accepts a single-solid STEP source only')
    solid,bounds=load_step_single_solid(raw)
    digest=hashlib.sha256(raw).hexdigest()
    declared=request.get('cad_sha256')
    if declared is not None and declared!=digest:
        raise ValueError('STEP source fingerprint does not match the inspected CAD')
    if isinstance(request.get('surface_request'),dict):
        from .surface_study import surface_preview
        sr=dict(request['surface_request'])
        sr['cad']=request['cad']
        sr['operator_review_confirmed']=True
        result=surface_preview(sr)  # regenerate path from CAD, never trust client motion segments
    else:
        result=run_cam(request['job'])  # re-generate from validated bounded job
    sx,sy,sz=result['stock_mm']
    mn=bounds[:3];mx=bounds[3:]
    dims=[mx[i]-mn[i] for i in range(3)]
    if any(abs(a-b)>.08 for a,b in zip((sx,sy,sz),dims)):
        raise ValueError('STEP envelope must match rectangular stock to within 0.08 mm; explicit stock transforms are unsupported')
    pitch=_n(request.get('pitch_mm',3.),'3D voxel pitch',1.5,8.)
    nx=math.ceil(sx/pitch);ny=math.ceil(sy/pitch);nz=math.ceil(sz/pitch)
    if nx*ny*nz>36000:
        raise ValueError('3D grid exceeds 36,000 voxels; increase voxel pitch')
    if len(result['toolpath'])>9000:
        raise ValueError('3D comparison toolpath exceeds 9000 segments')
    dx,dy,dz=sx/nx,sy/ny,sz/nz
    deepest,budget,cut_moves=_tool_tip_thresholds(result['toolpath'],nx,ny,dx,dy)
    try:
        from OCP.BRepClass3d import BRepClass3d_SolidClassifier
        from OCP.gp import gp_Pnt
        from OCP.TopAbs import TopAbs_IN,TopAbs_ON
    except ImportError as exc:raise ValueError('OCP solid classification unavailable') from exc
    cls=BRepClass3d_SolidClassifier(solid)
    target=removed=overcut=leftover=0
    overcut_map=[[0]*nx for _ in range(ny)]
    leftover_map=[[0]*nx for _ in range(ny)]
    target_map=[[0]*nx for _ in range(ny)]
    for j in range(ny):
        for i in range(nx):
            x=mn[0]+(i+.5)*dx;y=mn[1]+(j+.5)*dy
            bottom=deepest[j][i]
            for k in range(nz):
                # CAM Z=0 is the STEP upper datum, -Z goes into the stock.
                zc= -sz+(k+.5)*dz
                cls.Perform(gp_Pnt(x,y,mx[2]+zc),1.e-7)
                is_target=cls.State() in (TopAbs_IN,TopAbs_ON)
                is_removed=zc>=bottom-1e-9
                target+=is_target
                removed+=is_removed
                if is_target:target_map[j][i]+=1
                if is_target and is_removed:
                    overcut+=1;overcut_map[j][i]+=1
                if not is_target and not is_removed:
                    leftover+=1;leftover_map[j][i]+=1
    volume=dx*dy*dz
    return {
        'schema_version':'forgetwin-cad-voxel-compare-v023',
        'method':'OPEN_CASCADE_POINT_IN_SOLID_VOXEL_CLASSIFICATION_WITH_APPROXIMATE_CUTTER_ENVELOPE',
        'source_sha256':digest,'datum':'STEP BBOX MIN XY / BBOX MAX Z, NO ROTATION OR EXTRA STOCK',
        'grid':[nx,ny,nz], 'voxel_pitch_mm':[round(v,4) for v in (dx,dy,dz)],
        'voxels_total':nx*ny*nz, 'voxels_in_target':target,'voxels_removed':removed,
        'voxels_removed_inside_cad_target':overcut,
        'voxels_unremoved_outside_cad_target':leftover,
        'estimated_removed_mm3':round(removed*volume,1),
        'estimated_overcut_mm3':round(overcut*volume,1),
        'estimated_remaining_excess_mm3':round(leftover*volume,1),
        'overcut_xy_voxel_counts':overcut_map,
        'remaining_xy_voxel_counts':leftover_map,
        'target_xy_voxel_counts':target_map,
        'cutting_segments_evaluated':cut_moves,'xy_sweep_cell_work':budget,
        'comparison_complete':True,'geometry_verified_to_tolerance':False,
        'machine_ready':False,'validated_for_machine':False,'is_exact_boolean':False,
        'warnings':[
            'True STEP solid occupancy is sampled at voxel centers; result is RESOLUTION-DEPENDENT, not exact solid Boolean or metrology.',
            'Cutters are simplified flat-cylinder/drill or ball-tip swept envelopes; drill point, flute length, holder, clamps and coolant not modeled.',
            'Overcut/excess are approximate volume indicators, not certified collision, tolerance, scallop or surface-finish checks.',
            'Only 3-axis straight G1 reference segments and stock matching the STEP bounding box; user must verify setup orientation and datum.',
            'No controller-specific postprocessing or CNC execution approved.'
        ]
    }
