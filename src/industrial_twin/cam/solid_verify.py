"""v0.24: OCC solid Boolean stock comparison for a *restricted* flat cutter model.

Never machine authorization. This is an exact B-Rep Boolean of an IDEALIZED
flat cylindrical tool swept along straight 3-axis plunge/constant-Z strokes,
not exact physical cutter/holder geometry, controller motion, or CNC verification.
"""
from __future__ import annotations
import hashlib
import math
from .cad_assist import _read
from .toolpath import TOOLMAP, run_cam
from .verify3d import load_step_single_solid

MAX_CUT_SEGMENTS = 90


def _volume(shape):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    prop=GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, prop)
    return max(0., prop.Mass())


def _boolean(a,b,kind):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common
    from OCP.BRepCheck import BRepCheck_Analyzer
    algorithm = (BRepAlgoAPI_Cut if kind=='cut' else BRepAlgoAPI_Common)(a,b)
    algorithm.Build()
    if not algorithm.IsDone():
        raise ValueError('OpenCascade Boolean failed; no solid-comparison result produced')
    res=algorithm.Shape()
    if res.IsNull() or not BRepCheck_Analyzer(res).IsValid():
        raise ValueError('OpenCascade Boolean produced invalid geometry; comparison abandoned')
    return res


def _sweep(a,b,r,zlo,zhi):
    """Continuous horizontal/vertical swept vertical cylinder clipped to stock Z."""
    import cadquery as cq
    from OCP.gp import gp_Pnt
    ax,ay=a[0],a[1];bx,by=b[0],b[1]
    height=zhi-zlo
    cyl=lambda x,y:cq.Solid.makeCylinder(r,height,cq.Vector(x,y,zlo),cq.Vector(0,0,1))
    first=cyl(ax,ay)
    d=math.hypot(bx-ax,by-ay)
    if d<1e-8:return first.wrapped
    ux=(bx-ax)/d;uy=(by-ay)/d;perpx=-uy*r;perpy=ux*r
    rect=[(ax+perpx,ay+perpy),(bx+perpx,by+perpy),(bx-perpx,by-perpy),(ax-perpx,ay-perpy)]
    middle=cq.Workplane('XY').polyline(rect).close().extrude(height).val().translate((0,0,zlo))
    return first.fuse(middle,cyl(bx,by)).wrapped


def compare(request):
    if not isinstance(request,dict) or not isinstance(request.get('job'),dict):
        raise ValueError('A structured 2.5D CAM job is required (3D surface mode is unsupported)')
    if request.get('operator_review_confirmed') is not True:
        raise ValueError('Explicit operator review is required')
    kind,raw=_read(request.get('cad'))
    if kind!='step':raise ValueError('STEP solid required')
    digest=hashlib.sha256(raw).hexdigest()
    if request.get('cad_sha256') is not None and request['cad_sha256']!=digest:
        raise ValueError('STEP source fingerprint mismatch')
    cad,bounds=load_step_single_solid(raw)
    result=run_cam(request['job'])
    stock=result['stock_mm']
    if any(abs(bounds[j+3]-bounds[j]-stock[j])>.08 for j in range(3)):
        raise ValueError('STEP envelope must match rectangular stock within 0.08 mm')
    # Disallow tool geometries the flat-ended straight-sided sweep cannot represent.
    cutting=[m for m in result['toolpath'] if m['mode']=='G1' and min(m['from_mm'][2],m['to_mm'][2]) < 0]
    if len(cutting)>MAX_CUT_SEGMENTS:
        raise ValueError(f'Solid Boolean study limited to {MAX_CUT_SEGMENTS} cutting segments')
    if not cutting:raise ValueError('No in-stock G1 cutting moves')
    if any(TOOLMAP[m['tool']]['kind'] not in ('endmill','drill') for m in cutting):
        raise ValueError('Only flat endmill/ideal cylindrical drill envelopes; ball cutters unsupported')
    for m in cutting:
        a=m['from_mm'];b=m['to_mm']
        if math.hypot(b[0]-a[0],b[1]-a[1])>1e-7 and abs(b[2]-a[2])>1e-7:
            raise ValueError('Diagonal XYZ cutter sweeps unsupported; use voxel study')
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    sx,sy,sz=stock;orig=bounds[:3]
    block=BRepPrimAPI_MakeBox(gp_Pnt(*orig),sx,sy,sz).Shape()
    remaining=block
    planned=0
    for m in cutting:
        a,b=m['from_mm'],m['to_mm']
        r=TOOLMAP[m['tool']]['diameter_mm']/2
        # The simplified cutter has infinite effective flute above the cutting end.
        lower=max(-sz,min(a[2],b[2]))
        if lower>=0:continue
        a_local=[orig[0]+a[0],orig[1]+a[1],a[2]]
        b_local=[orig[0]+b[0],orig[1]+b[1],b[2]]
        swept=_sweep(a_local,b_local,r,orig[2]+sz+lower,orig[2]+sz+0.01)
        remaining=_boolean(remaining,swept,'cut')
        planned+=1
    excess=_boolean(remaining,cad,'cut')
    gouge=_boolean(cad,remaining,'cut')
    stockvol=_volume(block);targetvol=_volume(cad);remainingvol=_volume(remaining)
    removed=max(0,stockvol-remainingvol)
    # Overcut+target volume is bounded by initial stock if STEP and datum really align.
    return {
        'schema_version':'forgetwin-occ-stock-compare-v024',
        'method':'OPENCASCADE_BREP_BOOLEAN_OF_IDEALIZED_FLAT_CYLINDER_SWEEPS',
        'source_sha256':digest,
        'stock_volume_mm3':round(stockvol,4),
        'target_cad_volume_mm3':round(targetvol,4),
        'remaining_stock_volume_mm3':round(remainingvol,4),
        'removed_volume_mm3':round(removed,4),
        'overcut_into_target_mm3':round(_volume(gouge),4),
        'uncut_excess_mm3':round(_volume(excess),4),
        'cutting_segments_evaluated':planned,
        'brep_boolean_complete':True,
        'exact_boolean_of_idealized_tool':True,
        'exact_real_tool_or_machine_simulation':False,
        'machine_ready':False,
        'warnings':[
            'Solid Booleans are exact for the SIMPLIFIED swept flat cylinders; no runout, cutting edges, conical drill tips, deflection, thermal effects or tolerances.',
            'Tool flute is treated as vertically continuous from tool-tip height to stock top; cutter/holder geometry is NOT in the Boolean model.',
            'Only reviewed STEP matching stock bounds and 3-axis vertical plunge/constant-Z straight cutting segments; no multi-axis, ball-nose, arcs or diagonal cuts.',
            'No machine, fixtures, offsets, dynamics or controller execution validated. Not approved for CNC.'
        ]
    }
