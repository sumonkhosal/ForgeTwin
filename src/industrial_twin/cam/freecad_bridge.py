"""FreeCAD CAM Job creation *attempt* and runtime receipt validation.

FreeCAD must be installed and run separately. No auto-toolpaths, post or NC.
The returned receipt is UNSIGNED runtime evidence and never machine approval.
"""
from __future__ import annotations
import base64
import hashlib
import io
import json
import zipfile
from .freecad_handoff import export_handoff

MACRO = '''# ForgeTwin v0.24 FreeCAD CAM Job draft + local import receipt.
# Run INSIDE FreeCAD GUI only. No toolpaths, controller post or machine output.
import hashlib, json, os, traceback
import FreeCAD as App
import FreeCADGui as Gui
import Import
import Part

folder = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(folder, 'setup.json'), encoding='utf8') as f:
    setup = json.load(f)
receipt = {
  'schema_version':'forgetwin-freecad-receipt-v024',
  'source_sha256':setup['source_sha256'],
  'setup_fingerprint':setup['setup_fingerprint'],
  'freecad_version':'.'.join(str(x) for x in App.Version()[:3]),
  'job_created':False, 'postprocessor_qualified':False,
  'machine_ready':False,'import_success':False
}
try:
    model_path = os.path.join(folder, 'model.step')
    with open(model_path,'rb') as f: real_sha=hashlib.sha256(f.read()).hexdigest()
    if real_sha != setup['source_sha256']:
        raise RuntimeError('STEP fingerprint changed — refusing import')
    doc=App.newDocument('ForgeTwin_CAM_Review')
    before=set(o.Name for o in doc.Objects)
    Import.insert(model_path,doc.Name)
    incoming=[o for o in doc.Objects if o.Name not in before]
    solids=[o for o in incoming if hasattr(o,'Shape') and not o.Shape.isNull() and len(o.Shape.Solids)==1]
    if len(solids)!=1:
        raise RuntimeError('Expected exactly one imported single-solid Part object')
    part=solids[0]
    receipt['import_success']=True
    receipt['imported_volume_mm3']=float(part.Shape.Volume)
    bb=part.Shape.BoundBox
    receipt['imported_bounds_mm']=[bb.XMin,bb.YMin,bb.ZMin,bb.XMax,bb.YMax,bb.ZMax]
    import Path.Main.Job as PathJob
    job=PathJob.Create('ForgeTwin_Job_DRAFT',[part])
    doc.recompute()
    if not job or not getattr(job,'Operations',None) or not getattr(job,'Stock',None):
        raise RuntimeError('FreeCAD CAM Job did not create expected model/stock resources')
    if hasattr(job,'PostProcessor'):
        job.PostProcessor='' # Explicitly require a qualified post chosen later.
    job.Label='ForgeTwin CAM Job — UNVERIFIED DRAFT'
    receipt['job_created']=True
    receipt['cam_job_name']=job.Name
    receipt['operation_count']=len(getattr(job.Operations,'Group',[]) or [])
    receipt['postprocessor_qualified']=False
    doc.recompute()
    fcstd=os.path.join(folder,'ForgeTwin_CAM_Review_UNVERIFIED.FCStd')
    doc.saveAs(fcstd)
    receipt['saved_project_filename']=os.path.basename(fcstd)
    Gui.activeDocument().activeView().viewAxonometric()
    Gui.activeDocument().activeView().fitAll()
    App.Console.PrintWarning('ForgeTwin: unverified draft CAM Job created. Add tools, operations, fixtures and qualified post manually.\\n')
except Exception as error:
    receipt['error']=str(error)
    receipt['debug_traceback']=traceback.format_exc()[-3000:]
    App.Console.PrintError('ForgeTwin FreeCAD bridge failed: '+str(error)+'\\n')
finally:
    with open(os.path.join(folder,'freecad_runtime_receipt.json'),'w',encoding='utf8') as out:
        json.dump(receipt,out,indent=2,sort_keys=True)
'''


def _fingerprint(setup):
    # Binds runtime receipt to source and structured CAM setup, not file path.
    key={k:setup[k] for k in ('source_sha256','current_unverified_job','stock_mm','cad_bbox_min_mm')}
    return hashlib.sha256(json.dumps(key,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def export_bridge(request):
    result=export_handoff(request)
    original=base64.b64decode(result['content_b64'])
    with zipfile.ZipFile(io.BytesIO(original)) as archive:
        files={name:archive.read(name) for name in archive.namelist() if name!='SHA256SUMS.txt'}
    setup=json.loads(files['setup.json'])
    setup['schema_version']='forgetwin-freecad-draft-bridge-v024'
    setup['setup_fingerprint']=_fingerprint(setup)
    setup['freecad_job_created']=False  # Only confirmed *after* macro executes on the user's desktop.
    setup['runtime_validation']='NOT_RUN'
    files['setup.json']=json.dumps(setup,sort_keys=True,indent=2).encode()
    files['create_cam_job_in_freecad.FCMacro']=MACRO.encode()
    files['README_FIRST.txt'] += ('''\n\nFREECAD v0.24 CAM JOB DRAFT (OPT-IN):\nOpen create_cam_job_in_freecad.FCMacro IN THE FREECAD GUI. It attempts to\ncreate an actual FreeCAD CAM Job bound to the STEP geometry, clears the post,\nand saves ForgeTwin_CAM_Review_UNVERIFIED.FCStd. It does NOT create tool\ncontrollers, toolpaths, verify stock/fixtures or post NC.\nIt always writes freecad_runtime_receipt.json with success/error details.\nReturn this receipt to ForgeTwin's receipt checker to check its source and\nsetup bindings. Receipt is locally supplied and UNSIGNED; it does not\nprove machining correctness or safety. FreeCAD runtime was not tested by\nthe ForgeTwin build environment. Check API compatibility in your version.\n''').encode()
    sums=''.join(f'{hashlib.sha256(v).hexdigest()}  {k}\n' for k,v in sorted(files.items()))
    files['SHA256SUMS.txt']=sums.encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,data)
    result.update(schema_version='forgetwin-freecad-bridge-v024',
        filename='ForgeTwin_FreeCAD_Job_Draft_v024.zip',content_b64=base64.b64encode(out.getvalue()).decode(),
        size_bytes=len(out.getvalue()),setup_fingerprint=setup['setup_fingerprint'],
        freecad_job_created=False,postprocess_supported=False,
        notes='FreeCAD desktop macro attempts native CAM Job creation; runtime receipt required. No toolpaths or CNC posts.')
    return result


def validate_receipt(request):
    if not isinstance(request,dict) or not isinstance(request.get('receipt'),dict):
        raise ValueError('FreeCAD runtime receipt object required')
    if not isinstance(request.get('job'),dict):raise ValueError('Matching CAM job required')
    from .cad_assist import _read
    from .verify3d import load_step_single_solid
    from .toolpath import run_cam
    kind,raw=_read(request.get('cad'))
    if kind!='step':raise ValueError('STEP source required')
    sha=hashlib.sha256(raw).hexdigest()
    target,bbox=load_step_single_solid(raw)
    from .solid_verify import _volume
    target_volume=_volume(target)
    output=run_cam(request['job'])
    stock=output['stock_mm']
    if any(abs(bbox[i+3]-bbox[i]-stock[i])>.08 for i in range(3)):
        raise ValueError('STEP and job stock disagree')
    setup={'source_sha256':sha,'current_unverified_job':request['job'],
           'stock_mm':stock,'cad_bbox_min_mm':[round(v,5) for v in bbox[:3]]}
    receipt=request['receipt'];fp=_fingerprint(setup)
    verified_sha=receipt.get('source_sha256')==sha
    verified_fp=receipt.get('setup_fingerprint')==fp
    verified_schema=receipt.get('schema_version')=='forgetwin-freecad-receipt-v024'
    freecad_started=receipt.get('import_success') is True and receipt.get('job_created') is True
    reported_bounds=receipt.get('imported_bounds_mm')
    geometry_bounds_match=bool(isinstance(reported_bounds,(list,tuple)) and len(reported_bounds)==6
        and all(type(v) in (int,float) and abs(v-bbox[i])<=.08 for i,v in enumerate(reported_bounds)))
    reported_volume=receipt.get('imported_volume_mm3')
    geometry_volume_match=bool(type(reported_volume) in (int,float) and
        abs(reported_volume-target_volume) <= max(.5,target_volume*.0005))
    version=receipt.get('freecad_version','unknown')
    # No cryptographic signature: "consistent" is only a self-reported local check.
    return {'schema_version':'forgetwin-freecad-receipt-check-v024',
            'source_fingerprint_matches':verified_sha,'setup_fingerprint_matches':verified_fp,
            'receipt_schema_matches':verified_schema,
            'reported_cad_bounds_match':geometry_bounds_match,
            'reported_cad_volume_match':geometry_volume_match,
            'receipt_reports_job_created':freecad_started,
            'receipt_consistent':bool(verified_sha and verified_fp and verified_schema and
                  geometry_bounds_match and geometry_volume_match and freecad_started),
            'reported_freecad_version':str(version)[:100],
            'receipt_is_authenticated':False,'runtime_verified_by_forgetwin':False,
            'postprocessor_qualified':False,'machine_ready':False,
            'warnings':['Receipt is user-provided and UNSIGNED; matching hashes only bind the claimed setup.',
                        'FreeCAD runtime, job toolpaths, machine setup and CNC post are not verified by ForgeTwin.']}
