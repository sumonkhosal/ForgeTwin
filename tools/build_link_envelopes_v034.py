#!/usr/bin/env python3
"""Offline, user-supplied six-link GLB -> conservatively enclosing sphere manifest.

Requires: pip install trimesh numpy. No network, no OEM assets bundled.
Each input GLB must already be in the model's *post-joint DH* local link frame.
This tool cannot check that the user's coordinate frames are correct.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path


def build(inputs, units, model, acknowledged, reviewed):
    if not acknowledged or not reviewed:
        raise ValueError('Explicit license acknowledgment AND link-frame alignment review are required')
    if model not in ('ur5e','ur10e','ur16e'):raise ValueError('Six-axis UR-class model required')
    if len(inputs)!=6:raise ValueError('Exactly six input GLBs (link 1..6) are required')
    if units not in ('m','mm'):raise ValueError('Specify input GLB units: m or mm')
    import numpy as np
    import trimesh
    from industrial_twin.oem_cobots_v019 import validate_glb
    factor=0.001 if units=='mm' else 1.
    links=[]
    for i,filename in enumerate(inputs):
        p=Path(filename)
        if not p.is_file() or p.suffix.lower()!='.glb':raise ValueError(f'Link {i+1}: GLB file missing')
        if p.stat().st_size>18*1024*1024:raise ValueError('GLB larger than 18 MiB per link')
        raw=p.read_bytes();validate_glb(raw)
        loaded=trimesh.load(p,force='scene',process=False)
        mesh=loaded.to_mesh()
        if not isinstance(mesh,trimesh.Trimesh) or not len(mesh.vertices) or not len(mesh.faces):
            raise ValueError(f'Link {i+1}: no usable triangle mesh')
        vertices=np.asarray(mesh.vertices,dtype=np.float64)*factor
        if not np.all(np.isfinite(vertices)):raise ValueError('Nonfinite mesh positions')
        extent=np.max(vertices,axis=0)-np.min(vertices,axis=0)
        if max(extent)>2.0 or max(np.max(np.abs(vertices),axis=0))>3.0:
            raise ValueError(f'Link {i+1}: implausible metric bounds; inspect units and local origins')
        # Any straight triangle lies in the convex ball enclosing its vertices.
        # The single sphere is conservative and can produce false positives.
        center=(np.max(vertices,axis=0)+np.min(vertices,axis=0))*.5
        radius=float(np.max(np.linalg.norm(vertices-center,axis=1)))+0.002
        if not .001<=radius<=.75:raise ValueError(f'Link {i+1}: radius outside model bounds')
        triangles=np.asarray(mesh.triangles,dtype=np.float64)*factor
        selected=np.linspace(0,len(triangles)-1,min(24,len(triangles)),dtype=int)
        preview=[[[round(float(v),6) for v in vertex] for vertex in triangles[int(k)]] for k in selected]
        links.append({'index':i+1,'filename':p.name,'sha256':hashlib.sha256(raw).hexdigest(),
                      'spheres':[{'center_m':[round(float(v),8) for v in center],
                                  'radius_m':round(radius,8)}],
                      'preview_triangles_local_m':preview})
    return {'schema':'forgetwin-link-geometry-v034-1',
            'kind':'USER_SUPPLIED_BOUNDING_SPHERES','model':model,
            'frame_convention':'POST_JOINT_DH_FRAME_M_Z_UP',
            'license_acknowledged':True,'alignment_reviewed':True,'links':links,
            'metadata_warning':'Source geometry identity, alignment, rights, material, calibration and physical clearances not independently authenticated. Enclosing spheres are deliberately coarse.'}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--model',choices=['ur5e','ur10e','ur16e'],required=True)
    ap.add_argument('--link',action='append',required=True,help='Repeat six times in order: link 1 to link 6')
    ap.add_argument('--units',required=True,choices=['m','mm'])
    ap.add_argument('--acknowledge-license',action='store_true')
    ap.add_argument('--review-alignment',action='store_true')
    ap.add_argument('--output',required=True)
    args=ap.parse_args()
    result=build(args.link,args.units,args.model,args.acknowledge_license,args.review_alignment)
    out=Path(args.output)
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print('Wrote '+str(out)+'; proxy only, not machine clearance approval')

if __name__=='__main__':main()
