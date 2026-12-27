"""Traceable, manual-review FreeCAD CAM handoff; never silently posts NC code.

FreeCAD is a separate application and intentionally remains responsible for
CAM Job creation, simulation, controller-specific post selection and checks.
"""
from __future__ import annotations
import base64
import hashlib
import io
import json
import zipfile
from .cad_assist import _read
from .toolpath import run_cam
from .verify3d import load_step_single_solid

FREECAD_MACRO = '''# ForgeTwin v0.23 STEP/stock handoff — reference geometry only.
# Run as a macro inside FreeCAD GUI, from the extracted package folder.
# Does NOT create CAM Job, toolpaths, postprocessor output or machine code.
import json
import os
import FreeCAD as App
import FreeCADGui as Gui
import Part
import Import

base = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(base, "setup.json"), "r", encoding="utf-8") as fh:
    setup = json.load(fh)
model_path = os.path.join(base, "model.step")
import hashlib
with open(model_path,"rb") as fh:
    actual = hashlib.sha256(fh.read()).hexdigest()
if actual != setup["source_sha256"]:
    raise RuntimeError("STEP SHA256 mismatch; aborting FreeCAD handoff")
doc = App.newDocument("ForgeTwin_CAM_Review")
before = set(o.Name for o in doc.Objects)
Import.insert(model_path, doc.Name)
imported = [o for o in doc.Objects if o.Name not in before]
if not imported:
    raise RuntimeError("STEP import returned no objects")
stock = setup["stock_mm"]
origin = setup["cad_bbox_min_mm"]
stock_obj = doc.addObject("Part::Feature", "ReferenceStock")
stock_obj.Label = "Reference rectangular stock — NOT fixture setup"
stock_obj.Shape = Part.makeBox(*stock, App.Vector(*origin))
stock_obj.ViewObject.Visibility = False
# Keep evidence as document properties; no machine control or post-process.
stock_obj.addProperty("App::PropertyString", "ForgeTwinCADSHA256", "Provenance")
stock_obj.ForgeTwinCADSHA256 = actual
stock_obj.addProperty("App::PropertyString", "ForgeTwinMachineStatus", "Provenance")
stock_obj.ForgeTwinMachineStatus = "UNVERIFIED — MANUAL CAM SETUP REQUIRED"
stock_obj.addProperty("App::PropertyString", "ForgeTwinSetupJSON", "Provenance")
stock_obj.ForgeTwinSetupJSON = json.dumps(setup, sort_keys=True)
doc.recompute()
Gui.activeDocument().activeView().viewAxonometric()
Gui.activeDocument().activeView().fitAll()
App.Console.PrintWarning("ForgeTwin: STEP and hidden reference stock imported. Create/check FreeCAD CAM Job, Tool Controllers, Operations, fixtures and a verified post MANUALLY. No NC created.\\n")
'''

README = '''ForgeTwin v0.23.0 — FreeCAD CAM MANUAL HANDOFF

Contains the EXACT uploaded STEP source (SHA256 recorded), reference stock,
current ForgeTwin operation metadata and a FreeCAD GUI macro. The macro loads
STEP + a hidden stock box; it DOES NOT build FreeCAD CAM operations, validate a
machine, select a postprocessor, generate or send G-code.

1. Extract this ZIP to a trusted local folder. Install FreeCAD separately.
2. In FreeCAD: Macro -> Macros, locate open_in_freecad.FCMacro and execute it.
3. Inspect geometry, work origin, model orientation, stock envelope, material,
   workholding, real tool geometry, holder, fixture and machine setup.
4. Switch to CAM workbench, create a CAM Job from the imported geometry, then
   define stock / Tool Controllers and reconstruct operation plans manually.
5. Use FreeCAD CAM simulator and external machine/controller verification,
   select a qualified machine-specific post, review the generated NC program,
   carry out dry run and independent process approval before any physical cut.

IMPORTANT: ForgeTwin's reference NC is NOT a qualified controller program.
Do not blindly import it into a machine, or treat its syntax checks as proof
of safety. This integration is a traceable HANDOFF, not certified interoperability.

Documentation: https://freecad.github.io/SourceDoc/ (CAM/Path module)
FreeCAD CAM user documentation: https://github.com/FreeCAD/FreeCAD-documentation
'''


def export_handoff(request):
    if not isinstance(request,dict) or not isinstance(request.get('job'),dict):
        raise ValueError('A current CAM job is required')
    if request.get('operator_review_confirmed') is not True:
        raise ValueError('Explicit CAD/setup operator review is required for FreeCAD handoff')
    kind,raw=_read(request.get('cad'))
    if kind!='step':raise ValueError('FreeCAD CAM handoff requires STEP source')
    digest=hashlib.sha256(raw).hexdigest()
    if request.get('cad_sha256') is not None and request['cad_sha256']!=digest:
        raise ValueError('CAD fingerprint differs from inspected source')
    _,bbox=load_step_single_solid(raw)
    result=run_cam(request['job'])
    stock=result['stock_mm']
    if any(abs(bbox[i+3]-bbox[i]-stock[i])>.08 for i in range(3)):
        raise ValueError('STEP envelope and job stock disagree; FreeCAD setup must be reconstructed manually')
    setup={
        'schema_version':'forgetwin-freecad-manual-handoff-v023',
        'source_sha256':digest,'source_format':'STEP','stock_mm':stock,
        'cad_bbox_min_mm':[round(v,5) for v in bbox[:3]],
        'cad_bbox_max_mm':[round(v,5) for v in bbox[3:]],
        'reference_origin':'STEP bounding box min XY; CAM top Z is bbox maximum Z',
        'current_unverified_job':request['job'],
        'freecad_job_created':False,'postprocessor_selected':False,
        'controller_validated':False,'machine_ready':False,
        'workflow':'IMPORT_STEP_AND_STOCK_ONLY__RECREATE_CAM_OPERATIONS_AND_POST_IN_FREECAD'
    }
    data=json.dumps(setup,sort_keys=True,indent=2).encode()
    files={'model.step':raw,'setup.json':data,'open_in_freecad.FCMacro':FREECAD_MACRO.encode(),
           'README_FIRST.txt':README.encode()}
    checks=''.join(f'{hashlib.sha256(content).hexdigest()}  {name}\n' for name,content in sorted(files.items()))
    files['SHA256SUMS.txt']=checks.encode()
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,content in files.items():
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,content)
    binary=archive.getvalue()
    return {'schema_version':'forgetwin-freecad-handoff-v023',
            'filename':'ForgeTwin_FreeCAD_Review_Handoff.zip',
            'content_b64':base64.b64encode(binary).decode(),
            'size_bytes':len(binary),'source_sha256':digest,
            'postprocess_supported':False,'machine_ready':False,
            'notes':'Extract ZIP and open FCMacro in FreeCAD GUI; manually create and verify all CAM operations, post and workholding.'}
