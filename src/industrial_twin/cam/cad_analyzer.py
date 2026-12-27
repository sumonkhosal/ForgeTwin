"""Conservative B-Rep STEP machining *candidates* for top-side 2.5D previews.

Uses actual OpenCascade planar/cylindrical topology, not STEP text/regex or ML.
Nothing here proves design intent, material, orientation, workholding or machinability.
No arbitrary 3-D pocket, island, tapered bore or undercut is recognized.
"""
from __future__ import annotations

import math
import hashlib
import os
import tempfile
from .cad_assist import _read


def _bounds(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    bb=Bnd_Box();BRepBndLib.Add_s(shape,bb)
    return bb.Get()


def _candidate_rect(face, plane_z, stock_min, stock_max):
    """Four distinct straight boundary edges on an interior +Z planar bottom.

    A CAD pocket is suggested only when the rectangle ends at vertical walls
    reaching the stock's highest Z; not enough to classify arbitrary steps.
    """
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopoDS import TopoDS
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GeomAbs import GeomAbs_Line
    box=_bounds(face)
    x0,y0,z0,x1,y1,z1=box
    if abs(z1-z0)>.03 or not stock_min[2]+.3<z0<stock_max[2]-.3:
        return None
    if not all(math.isfinite(v) for v in box):return None
    if min(x1-x0,y1-y0)<7:
        return None
    if (x0<stock_min[0]+1 or y0<stock_min[1]+1 or
        x1>stock_max[0]-1 or y1>stock_max[1]-1):
        return None
    explorer=TopExp_Explorer(face,TopAbs_EDGE)
    endpoints=[];edges=0
    while explorer.More():
        edges+=1
        if edges>4:return None  # includes islands / holes / rounded features
        ad=BRepAdaptor_Curve(TopoDS.Edge_s(explorer.Current()))
        if ad.GetType()!=GeomAbs_Line:return None
        a=ad.Value(ad.FirstParameter());b=ad.Value(ad.LastParameter())
        if abs(a.Z()-plane_z)>.04 or abs(b.Z()-plane_z)>.04:return None
        p=(a.X(),a.Y());q=(b.X(),b.Y())
        if math.dist(p,q)<.01:return None
        if abs(p[0]-q[0])>.03 and abs(p[1]-q[1])>.03:return None
        endpoints.extend([p,q]);explorer.Next()
    if edges!=4:return None
    corners={(round(x,2),round(y,2)) for x,y in endpoints}
    want={(round(x,2),round(y,2)) for x in (x0,x1) for y in (y0,y1)}
    if corners!=want:return None
    return (x0,y0,x1-x0,y1-y0,z0)


def analyze(request):
    kind,raw=_read(request)
    if kind!='step':
        raise ValueError('v0.22 exact-topology feature recognition requires STEP; STL is preview-only')
    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopAbs import TopAbs_SOLID,TopAbs_FACE,TopAbs_REVERSED
        from OCP.TopoDS import TopoDS
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Plane,GeomAbs_Cylinder
        from OCP.BRepCheck import BRepCheck_Analyzer
    except ImportError:
        return {'schema_version':'forgetwin-cad-v022','status':'ENGINE_REQUIRED',
                'error':'Optional OpenCascade (OCP/CadQuery) is required for STEP topology inspection.',
                'features':[],'ready_for_cam':False,'review_required':True,'machine_ready':False}
    with tempfile.TemporaryDirectory(prefix='forgetwin-cad-v022-') as directory:
        name=os.path.join(directory,'part.step')
        with open(name,'wb') as handle:handle.write(raw)
        reader=STEPControl_Reader()
        if reader.ReadFile(name)!=IFSelect_RetDone or reader.TransferRoots()==0:
            raise ValueError('STEP reader rejected or failed to transfer the CAD model')
        shape=reader.OneShape()
        valid=BRepCheck_Analyzer(shape).IsValid()
        bbox=_bounds(shape)
        mn=bbox[:3];mx=bbox[3:];dims=[b-a for a,b in zip(mn,mx)]
        if any(not math.isfinite(n) or n<=0 or n>100000 for n in dims):
            raise ValueError('Invalid CAD bounds')
        explorer=TopExp_Explorer(shape,TopAbs_SOLID)
        count_solids=0
        while explorer.More():count_solids+=1;explorer.Next()
        face_explorer=TopExp_Explorer(shape,TopAbs_FACE)
        faces=[]
        while face_explorer.More():
            if len(faces)>=1500:break
            faces.append(TopoDS.Face_s(face_explorer.Current()));face_explorer.Next()
        too_complex=face_explorer.More()
        walls=[]
        for face in faces:
            surf=BRepAdaptor_Surface(face)
            if surf.GetType()!=GeomAbs_Plane:continue
            direction=surf.Plane().Axis().Direction()
            zlo,zhi=_bounds(face)[2],_bounds(face)[5]
            if abs(direction.Z())<.05 and zhi>=mx[2]-.04:
                walls.append((_bounds(face),zlo))
        features=[];seen=set()
        if count_solids==1 and valid and not too_complex:
            for face in faces:
                surf=BRepAdaptor_Surface(face)
                if surf.GetType()==GeomAbs_Cylinder:
                    cyl=surf.Cylinder();axis=cyl.Axis().Direction();radius=cyl.Radius()
                    if (face.Orientation()!=TopAbs_REVERSED or abs(axis.Z())<.999 or
                        not .75<=radius<=20):continue
                    bb=_bounds(face);zlo,zhi=bb[2],bb[5];cx,cy=cyl.Location().X(),cyl.Location().Y()
                    if abs(zhi-mx[2])>.08 or zhi-zlo<.2 or not(
                        mn[0]+radius+.4<cx<mx[0]-radius-.4 and
                        mn[1]+radius+.4<cy<mx[1]-radius-.4):continue
                    x,y,d,depth=round(cx-mn[0],3),round(cy-mn[1],3),round(2*radius,3),round(zhi-zlo,3)
                    key=('hole',x,y,d,depth)
                    if key in seen:continue
                    seen.add(key)
                    features.append({'type':'through_z_hole_candidate' if abs(zlo-mn[2])<.08 else 'blind_z_hole_candidate',
                                     'x_mm':x,'y_mm':y,'diameter_mm':d,'depth_mm':depth,
                                     'confidence':'TOPOLOGY_CANDIDATE_REVIEW_REQUIRED',
                                     'supported_by_tool_library':d in (5.,8.)})
                if surf.GetType()==GeomAbs_Plane:
                    d=surf.Plane().Axis().Direction()
                    # Face Orientation changes the material-facing normal.
                    nz=d.Z()*(-1 if face.Orientation()==TopAbs_REVERSED else 1)
                    if nz<.999:continue
                    bb=_bounds(face)
                    rect=_candidate_rect(face,bb[2],mn,mx)
                    if not rect:continue
                    x0,y0,w,h,z=rect
                    # Require four distinct walls with matching one-axis bounds
                    # from the pocket floor right up to the top surface.
                    matches=set()
                    for bound,wallz in walls:
                        wx0,wy0,wz0,wx1,wy1,wz1=bound
                        if abs(wz0-z)>.08 or abs(wz1-mx[2])>.08:continue
                        if abs(wx1-wx0)<.03:
                            if (abs(wx0-x0)<.04 or abs(wx0-(x0+w))<.04) and abs(wy0-y0)<.04 and abs(wy1-(y0+h))<.04:
                                matches.add('left' if abs(wx0-x0)<.04 else 'right')
                        if abs(wy1-wy0)<.03:
                            if (abs(wy0-y0)<.04 or abs(wy0-(y0+h))<.04) and abs(wx0-x0)<.04 and abs(wx1-(x0+w))<.04:
                                matches.add('front' if abs(wy0-y0)<.04 else 'back')
                    if len(matches)!=4:continue
                    rect_mm=[round(x0-mn[0],3),round(y0-mn[1],3),round(w,3),round(h,3)]
                    depth=round(mx[2]-z,3)
                    key=('pocket',*rect_mm,depth)
                    if key in seen:continue
                    seen.add(key)
                    features.append({'type':'top_rectangular_pocket_candidate',
                                     'rect_mm':rect_mm,'depth_mm':depth,
                                     'confidence':'TOPOLOGY_CANDIDATE_REVIEW_REQUIRED',
                                     'supported_by_tool_library':min(w,h)>6})
    features.sort(key=lambda f:(0 if f['type']=='top_rectangular_pocket_candidate' else 1,
                                f.get('rect_mm',[f.get('x_mm',0)])[0],f.get('y_mm',0)))
    plate=(count_solids==1 and valid and not too_complex and
           20<=dims[0]<=450 and 20<=dims[1]<=350 and 2<=dims[2]<=160)
    supported=[f for f in features if f['supported_by_tool_library']]
    warnings=[
        'Features are geometric candidates only: operator must confirm part Z direction, placement, G54 datum, source units and actual stock.',
        'Rectangular pockets require an axis-aligned planar bottom and four unbroken vertical walls; blind holes use flat-ended cylindrical reference milling.',
        'No islands, fillets, stepped/irregular 3D cavities, side holes, tilted faces, tolerances or fixturing are inferred.',
        'Exact STEP topology is inspected; generated 2.5D toolpaths and G-code remain unverified reference output.'
    ]
    if not valid:warnings.append('STEP B-Rep topology validity check failed; no CAM features proposed.')
    if count_solids!=1:warnings.append('Assemblies/multiple solids require manual setup; detection disabled.')
    if too_complex:warnings.append('More than 1500 faces; recognition disabled.')
    if not plate:warnings.append('Part does not satisfy reference 3-axis stock dimensions and single-solid restriction.')
    if len(supported)<len(features):warnings.append('Some candidates have no exact-match drill or suitable milling tool and are not automatically planned.')
    return {'schema_version':'forgetwin-cad-v022','format':'STEP','status':'REVIEW_REQUIRED' if plate and supported else 'NEEDS_MANUAL_CAM',
            'solids':count_solids,'faces':len(faces),'topology_valid':bool(valid),
            'dimensions_mm':[round(x,3) for x in dims],
            'bounding_box_mm':[[round(x,3) for x in mn],[round(x,3) for x in mx]],
            'features':features,'supported_count':len(supported) if plate else 0,
            'review_required':True,'ready_for_cam':bool(plate and supported),
            'machine_ready':False,'validated_for_machine':False,
            'warnings':warnings, 'input_bytes':len(raw),
            'source_sha256':hashlib.sha256(raw).hexdigest()}
