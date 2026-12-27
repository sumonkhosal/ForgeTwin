"""Conservative STEP/STL 2.5D CAM *suggestion* assistant.

This is intentionally NOT full automatic CAM: no stock fixtures, setup or tool
engagement inference for arbitrary CAD. STEP requires optional OCP installed
(e.g. pip install cadquery). No physical CNC connection.
"""
from __future__ import annotations
import base64
import math
import os
import struct
import tempfile
from collections import Counter

MAX_RAW_BYTES=2_500_000

def _read(data):
    if not isinstance(data,dict):raise ValueError('Expected CAD upload object')
    kind=str(data.get('format','')).lower().strip('.')
    if kind not in ('step','stp','stl'):raise ValueError('CAD input must be STEP or STL')
    encoded=data.get('content_b64')
    if not isinstance(encoded,str) or len(encoded)>int(MAX_RAW_BYTES*1.4):raise ValueError('CAD upload exceeds pilot file limit')
    try:raw=base64.b64decode(encoded,validate=True)
    except Exception as exc:raise ValueError('Invalid base64 CAD data') from exc
    if not 50<=len(raw)<=MAX_RAW_BYTES:raise ValueError('CAD file must be 50 bytes to 2.5 MB')
    return ('step' if kind in ('step','stp') else 'stl'),raw

def _step(raw):
    try:
        from OCP.STEPControl import STEPControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopAbs import TopAbs_FACE,TopAbs_SOLID,TopAbs_REVERSED
        from OCP.TopoDS import TopoDS
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.GeomAbs import GeomAbs_Cylinder
    except ImportError:
        return {'status':'ENGINE_REQUIRED','error':'STEP inspection requires optional OpenCascade Python bindings. Install cadquery, then restart ForgeTwin.','operations':[], 'ready_for_cam':False}
    with tempfile.TemporaryDirectory(prefix='forgetwin-cad-') as t:
        filename=os.path.join(t,'uploaded_part.step')
        with open(filename,'wb') as f:f.write(raw)
        reader=STEPControl_Reader()
        if reader.ReadFile(filename)!=IFSelect_RetDone:raise ValueError('STEP reader rejected the file')
        if reader.TransferRoots()==0:raise ValueError('STEP contains no transferable geometry')
        shape=reader.OneShape()
        bb=Bnd_Box();BRepBndLib.Add_s(shape,bb)
        vals=bb.Get(); mn=list(vals[:3]);mx=list(vals[3:]); dim=[max(0,mx[i]-mn[i]) for i in range(3)]
        if any(not math.isfinite(x) or x>100000 for x in dim):raise ValueError('Invalid CAD bounding box')
        solids=0; it=TopExp_Explorer(shape,TopAbs_SOLID)
        while it.More():solids+=1;it.Next()
        holes=[];cylinders=0;faces=0
        it=TopExp_Explorer(shape,TopAbs_FACE)
        while it.More():
            faces+=1
            if faces>1500:return {'status':'NEEDS_MANUAL_CAM','reason':'Assembly too complex for conservative automatic detection (more than 1500 faces)',
                    'faces':faces,'solids':solids,'dimensions_mm':[round(x,3) for x in dim], 'operations':[], 'ready_for_cam':False}
            face=TopoDS.Face_s(it.Current()); surf=BRepAdaptor_Surface(face)
            if surf.GetType()==GeomAbs_Cylinder:
                cylinders+=1;cy=surf.Cylinder(); direction=cy.Axis().Direction(); radius=cy.Radius()
                # Restricted to ordinary through-Z drilling features in an axis-aligned single solid.
                if (face.Orientation()==TopAbs_REVERSED and abs(direction.Z())>.999 and .75<=radius<=20):
                    center=[cy.Location().X(),cy.Location().Y()]
                    fb=Bnd_Box();BRepBndLib.Add_s(face,fb);zlo=fb.Get()[2];zhi=fb.Get()[5]
                    if (abs((zhi-zlo)-dim[2])<.12 and
                        mn[0]+radius+0.5 < center[0] < mx[0]-radius-.5 and
                        mn[1]+radius+.5 < center[1] < mx[1]-radius-.5):
                        holes.append((round(center[0]-mn[0],3),round(center[1]-mn[1],3),round(radius*2,3)))
            it.Next()
    holes=sorted(set(holes))
    feature_list=[{'type':'through_z_hole_candidate', 'x_mm':x,'y_mm':y,'diameter_mm':d,'depth_mm':round(dim[2],3),
                   'confidence':'CANDIDATE_REVIEW_REQUIRED'} for x,y,d in holes]
    ops=[]; unsupported=[]
    for diameter,points in sorted({d:[(x,y) for x,y,d2 in holes if d2==d] for _,_,d in holes}.items()):
        tool={5.:4,8.:5}.get(diameter)
        if tool is None:unsupported.append(diameter);continue
        ops.append({'type':'drill','tool_id':tool,'points_mm':[list(p) for p in points],
                    'depth_mm':round(dim[2],3),'optimize_order':True})
    plate=(solids==1 and 20<=dim[0]<=450 and 20<=dim[1]<=350 and 2<=dim[2]<=160)
    ready=plate and len(holes)>0 and len(unsupported)==0 and bool(ops)
    warnings=['STEP orientation and units are assumed to be millimetres with Z normal to stock top.',
              'Only vertical, through-thickness cylindrical faces are suggested. Holes may be misidentified; manually verify.',
              'Unknown fixtures, machine datum, material, tolerances, clamps and work offsets; outputs are preview-only.']
    if not plate:warnings.append('Single prismatic stock envelope not proven; manual setup required.')
    if unsupported:warnings.append('Unsupported bore diameters require suitable tool choice: '+str(unsupported))
    return {'status':'REVIEW_REQUIRED' if ready else 'NEEDS_MANUAL_CAM','format':'STEP',
            'solids':solids,'faces':faces,'cylindrical_faces':cylinders,
            'dimensions_mm':[round(x,3) for x in dim],'bounding_box_mm':[[round(x,3) for x in mn],[round(x,3) for x in mx]],
            'features':feature_list,'operations':ops,'ready_for_cam':ready,
            'review_required':True, 'warnings':warnings,
            'suggested_job':{'stock_mm':[round(x,3) for x in dim], 'safe_z_mm':12.,'operations':ops} if ready else None}

def _stl(raw):
    # Geometry preview only. Triangulations don't safely imply drill/pocket features.
    if len(raw)>=84 and len(raw)==84+50*struct.unpack('<I',raw[80:84])[0]:
        count=struct.unpack('<I',raw[80:84])[0]
        if count>200000:raise ValueError('Too many STL triangles')
        pts=[]
        for idx in range(count):
            tup=struct.unpack_from('<12fH',raw,84+50*idx)
            pts.extend((tup[3:6],tup[6:9],tup[9:12]))
    else:
        # ASCII STL parse limited to vertex records; do not trust arbitrary tokens.
        try:content=raw.decode('ascii')
        except UnicodeDecodeError as e:raise ValueError('Invalid STL encoding') from e
        pts=[]
        for line in content.splitlines():
            line=line.strip()
            if line.startswith('vertex '):
                fields=line.split()
                if len(fields)!=4:raise ValueError('Invalid STL vertex')
                pts.append(tuple(float(v) for v in fields[1:]))
                if len(pts)>600000:raise ValueError('Too many STL vertices')
    if not pts or any(not math.isfinite(v) or abs(v)>100000 for xyz in pts for v in xyz):raise ValueError('STL contains no valid geometry')
    dims=[round(max(v[i] for v in pts)-min(v[i] for v in pts),3) for i in range(3)]
    return {'status':'NEEDS_MANUAL_CAM','format':'STL','dimensions_mm':dims,'triangle_count':len(pts)//3,
            'features':[],'operations':[],'ready_for_cam':False,'review_required':True,
            'warnings':['STL provides triangles rather than exact feature topology: automatic drilling/pocket detection intentionally disabled.',
                        'Use an oriented STEP solid and inspect the proposed setup before generating even simulation NC.']}

def inspect(data):
    kind,raw=_read(data)
    result=_step(raw) if kind=='step' else _stl(raw)
    result['input_bytes']=len(raw)
    result['validated_for_machine']=False
    result['machine_outputs_enabled']=False
    return result


def preview_suggestion(data):
    if not isinstance(data,dict) or data.get('operator_review_confirmed') is not True:
        raise ValueError('Confirm reviewed CAD feature locations, part orientation and setup before generating simulation preview')
    job=data.get('job')
    if not isinstance(job,dict) or not job.get('operations'):raise ValueError('Approved CAM job missing')
    from .toolpath import run_cam
    result=run_cam(job)
    result['generated_from']='USER_REVIEWED_FEATURE_SUGGESTIONS'
    result['machine_ready']=False
    return result
