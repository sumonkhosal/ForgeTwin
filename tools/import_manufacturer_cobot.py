#!/usr/bin/env python3
"""Offline original CAD import helper (user supplied). No OEM models included.

Examples:
  python tools/import_manufacturer_cobot.py --db ~/.industrial_twin/pilot.sqlite3 --model franka_fr3 --input /path/to/franka.glb --source 'Franka source / license'
  python tools/import_manufacturer_cobot.py --db ~/.industrial_twin/pilot.sqlite3 --model ur10e --input /path/to/ur10e.step --source 'Official UR STEP obtained under license' --input-units mm --up-axis z

Install for STEP conversion: pip install cadquery trimesh numpy
Run with --acknowledge-license to attest you may use the input.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import sys
import math
import json

# Usable from the extracted project checkout without pip-installing the wheel.
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'src'))
from industrial_twin.oem_cobots_v019 import ModelStore, MODELS


def step_to_glb(path: Path, unit_factor: float, up_axis: str, tolerance: float):
    try:
        import cadquery as cq
        import numpy as np
        import trimesh
    except ImportError as exc:
        raise RuntimeError('Converting STEP requires cadquery, numpy and trimesh: pip install cadquery trimesh numpy') from exc
    assembly = cq.importers.importStep(str(path))
    solids = assembly.solids().vals()
    if not 1 <= len(solids) <= 700:
        raise ValueError('STEP must contain 1..700 supported solids')
    scene = trimesh.Scene()
    count = 0
    for i, solid in enumerate(solids):
        verts, faces = solid.tessellate(tolerance)
        if not faces: continue
        xyz = np.array([[p.x, p.y, p.z] for p in verts], dtype=np.float64) * unit_factor
        if up_axis == 'z':
            # CAD Z-up to GLB / ForgeTwin world Y-up.
            xyz = xyz[:, [0, 2, 1]] * np.array([1, 1, -1])
        mesh = trimesh.Trimesh(vertices=xyz, faces=faces, process=False)
        if not np.all(np.isfinite(xyz)) or max(abs(xyz.min()), abs(xyz.max())) > 1000:
            raise ValueError('Unreasonable STEP dimensions / unit mismatch')
        mesh.visual.face_colors = [180, 185, 189, 255]
        scene.add_geometry(mesh, node_name='source_part_'+str(i))
        count += 1
    if not count:
        raise ValueError('STEP contained no tessellatable geometry')
    return scene.export(file_type='glb')


def main(argv=None):
    ap = argparse.ArgumentParser(description='ForgeTwin original-cobot visual CAD importer')
    ap.add_argument('--model', required=True, choices=sorted(MODELS))
    ap.add_argument('--input', required=True, type=Path, help='Your licensed STEP or GLB')
    ap.add_argument('--db', default=str(Path.home()/'.industrial_twin'/'pilot.sqlite3'))
    ap.add_argument('--source', required=True, help='Identify the original file and permission source')
    ap.add_argument('--copy-to-godot', action='store_true', help='Also copy your lawful GLB into the bundled Godot library as a static visual asset')
    ap.add_argument('--acknowledge-license', action='store_true', help='Confirm that you may legally use the file')
    ap.add_argument('--input-units', choices=['mm','m'], default='mm', help='STEP length units')
    ap.add_argument('--up-axis', choices=['z','y'], default='z', help='STEP coordinate system')
    ap.add_argument('--tolerance', type=float, default=.8, help='STEP tessellation tolerance in input units')
    args=ap.parse_args(argv)
    if not args.acknowledge_license:
        ap.error('Explicit --acknowledge-license is required')
    if not args.input.is_file():
        ap.error('CAD file not found')
    if args.input.suffix.lower() in ('.stp','.step'):
        if not math.isfinite(args.tolerance) or not .05 <= args.tolerance <= 8:
            ap.error('Tessellation tolerance must be .05..8')
        data=step_to_glb(args.input, .001 if args.input_units=='mm' else 1, args.up_axis, args.tolerance)
    elif args.input.suffix.lower()=='.glb':
        data=args.input.read_bytes()
        print('WARNING: GLB assumed to be Y-up, coordinates in metres; align/check in a CAD tool.')
    else:
        ap.error('Only .step, .stp and .glb are supported')
    saved=ModelStore(args.db).import_glb(args.model,data,label=args.source,
        license_acknowledged=True,provenance='LOCAL_FILE_ORIGINAL_SOURCE_UNVERIFIED')
    if args.copy_to_godot:
        assets=PROJECT/'godot_factory'/'assets'/'oem_cobots_v019'
        assets.mkdir(parents=True,exist_ok=True)
        (assets/(args.model+'.glb')).write_bytes(data)
        catalog=PROJECT/'godot_factory'/'data'/'oem_cobots_v019.json'
        doc=json.loads(catalog.read_text('utf-8')) if catalog.is_file() else {'schema':'forge-oem-cobots-godot-v019','assets':[]}
        info=MODELS[args.model]
        entry={'id':'oem_'+args.model, 'name':info['vendor']+' '+info['model'],
               'category':'OEM Cobots', 'footprint_m':[1.2,1.2], 'nominal_height_m':1.6,
               'model_path':'res://assets/oem_cobots_v019/'+args.model+'.glb',
               'geometry_accuracy':'USER_SUPPLIED_ORIGINAL_FILE_UNVERIFIED',
               'source_label':args.source, 'static_only':True, 'licensed_by_user':True}
        doc['assets']=[a for a in doc['assets'] if a['id']!=entry['id']]+[entry]
        catalog.write_text(json.dumps(doc,indent=2),encoding='utf-8')
        print('GODOT IMPORT:',entry['model_path'],'(static visual, not joint-rigged)')
    print('IMPORTED:',saved['model_id'],saved['sha256'],'faces:',saved['geometry']['triangles'])
    print('Open /oem-cobots and /world3d. No OEM kinematic accuracy or collision safety implied.')
    return saved

if __name__=='__main__':
    main()
