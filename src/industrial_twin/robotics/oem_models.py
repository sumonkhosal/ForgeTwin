"""Bring-your-own OEM robot appearance pipeline for ForgeTwin.

This module DOES NOT distribute copyrighted OEM CAD. Exact visual similarity is
possible only to the extent of a locally supplied, lawfully obtained model.
Imported GLB is a STATIC presentation model, not an articulated robot.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import tempfile
import threading

MAX_UPLOAD_BYTES = 18 * 1024 * 1024
MAX_GLTF_NODES = 6000
MAX_GLTF_VERTICES = 2_500_000

COBOTS = (
    dict(id='ur10e', vendor='Universal Robots', model='UR10e', axes=6,
         source='https://www.universal-robots.com/download/mechanical-e-series/ur10eur12e/robot-step-file-ur10eur12e-e-series/',
         description='https://github.com/UniversalRobots/Universal_Robots_ROS2_Description',
         notes='OEM STEP requires account and is governed by graphical-documentation terms.'),
    dict(id='fanuc_crx10ia', vendor='FANUC', model='CRX-10iA', axes=6,
         source='https://github.com/FANUC-CORPORATION/fanuc_description',
         description='https://fanuc-corporation.github.io/fanuc_driver_doc/main/docs/fanuc_description/fanuc_description_overview.html',
         notes='Official FANUC ROS meshes available; check repo and individual asset reuse terms.'),
    dict(id='abb_gofa', vendor='ABB', model='GoFa CRB 15000-5/0.95', axes=6,
         source='https://new.abb.com/products/robotics/roboter/kollaborative-roboter/crb-15000',
         description='https://github.com/ros-industrial/abb',
         notes='Check ABB CAD terms and exact 5/0.95 variant; ROS-Industrial geometry not OEM-calibrated.'),
    dict(id='kuka_iiwa14', vendor='KUKA', model='LBR iiwa 14 R820', axes=7,
         source='https://my.kuka.com/s/category/robots/cobots/lbr-iiwa/lbr-iiwa/0ZG1i000000XalkGAC?language=en_US',
         description='https://github.com/kuka-ros/kuka_robot_descriptions',
         notes='Manufacturer STEP offered through my.KUKA; check login and licensing.'),
    dict(id='yaskawa_hc20dtp', vendor='Yaskawa Motoman', model='HC20DTP', axes=6,
         source='https://www.yaskawa.de/produkte/roboter/kollaborativ/productdetail/product/hc20dtp_17026',
         description='https://www.e-mechatronics.com/product/robot/assembly/lineup/hc20dt/cad.html',
         notes='Manufacturer 3D CAD/CAE resource; verify exact SKU and download conditions.'),
    dict(id='doosan_m1013', vendor='Doosan Robotics', model='M1013', axes=6,
         source='https://www.doosanrobotics.com/en/product-solutions/product/m-series/m1013/',
         description='https://github.com/DoosanRobotics/doosan-robot2',
         notes='Doosan ROS 2 descriptions exist; review repository license and package details.'),
    dict(id='techman_tm12', vendor='Techman Robot', model='TM12', axes=6,
         source='https://github.com/TechmanRobotInc/earlier-descriptions',
         description='https://github.com/orgs/TechmanRobotInc/repositories',
         notes='Archived TM12 descriptions are deprecated; check model generation and nominal calibration.'),
    dict(id='franka_fr3', vendor='Franka Robotics', model='Franka Research 3', axes=7,
         source='https://franka.de/models-and-simulation',
         description='https://github.com/frankarobotics/franka_description',
         notes='Official description repository is Apache-2.0; retain copyright and license notices.'),
)
MODELS = {m['id']: m for m in COBOTS}


def validate_glb(blob: bytes) -> dict:
    """Structural GLB v2 inspection; reject external asset fetches and huge primitives.

    Does not assert that geometry is correctly scaled, calibrated, or authentic.
    """
    if not isinstance(blob, bytes) or not 100 <= len(blob) <= MAX_UPLOAD_BYTES:
        raise ValueError('GLB must be 100 bytes to 18 MiB')
    if blob[:4] != b'glTF' or struct.unpack_from('<II', blob, 4)[0] != 2:
        raise ValueError('Only GLB v2 is supported')
    if struct.unpack_from('<I', blob, 8)[0] != len(blob):
        raise ValueError('Invalid GLB byte length')
    at = 12
    chunks = []
    while at < len(blob):
        if at + 8 > len(blob):
            raise ValueError('Incomplete GLB chunk')
        size, kind = struct.unpack_from('<II', blob, at)
        at += 8
        if size % 4 or at + size > len(blob):
            raise ValueError('Invalid GLB chunk alignment/length')
        chunks.append((kind, blob[at:at + size]))
        at += size
    if not chunks or chunks[0][0] != 0x4E4F534A:
        raise ValueError('GLB JSON chunk missing')
    try:
        gltf = json.loads(chunks[0][1].decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid GLB JSON') from exc
    if gltf.get('asset', {}).get('version') != '2.0':
        raise ValueError('GLTF 2.0 required')
    if any('uri' in b for b in gltf.get('buffers', [])) or gltf.get('images'):
        raise ValueError('External buffers / textures not allowed; export a geometry-only GLB')
    if gltf.get('extensionsRequired'):
        raise ValueError('GLB with required extensions not supported in ForgeTwin WebGL importer')
    nodes = gltf.get('nodes', [])
    meshes = gltf.get('meshes', [])
    accessors = gltf.get('accessors', [])
    if not meshes or len(nodes) > MAX_GLTF_NODES or len(meshes) > 2500:
        raise ValueError('Model must contain a supported finite mesh graph')
    if not gltf.get('scenes'):
        raise ValueError('GLB must have an explicit scene')
    if not any(k == 0x004E4942 for k, _ in chunks[1:]):
        raise ValueError('GLB binary geometry chunk missing')
    for node in nodes:
        for key in ('translation', 'rotation', 'scale', 'matrix'):
            if key in node and (not isinstance(node[key], list) or
                                not all(type(x) in (int, float) and math.isfinite(x) for x in node[key])):
                raise ValueError('Non-finite node transform')
    positions = 0
    triangles = 0
    for mesh in meshes:
        for p in mesh.get('primitives', []):
            if p.get('mode', 4) != 4:
                raise ValueError('Only triangle-list geometry supported')
            idx = p.get('attributes', {}).get('POSITION')
            if type(idx) is not int or not 0 <= idx < len(accessors):
                raise ValueError('Missing POSITION accessor')
            a = accessors[idx]
            if a.get('type') != 'VEC3' or a.get('componentType') != 5126:
                raise ValueError('POSITION must be float32 VEC3')
            positions += a.get('count', 0)
            i = p.get('indices')
            if i is not None and (type(i) is not int or not 0 <= i < len(accessors)):
                raise ValueError('Invalid triangle index accessor')
            count = accessors[i]['count'] if i is not None else a.get('count', 0)
            if type(count) is not int or count < 3 or count % 3:
                raise ValueError('Invalid triangle count')
            triangles += count // 3
    if positions > MAX_GLTF_VERTICES or triangles > 750_000:
        raise ValueError('Model too detailed for current factory renderer; decimate locally')
    # trimesh-created GLBs are a useful compatibility baseline; geometry validity
    # is checked again by the browser, which does not support all glTF extensions.
    return {'bytes': len(blob), 'nodes': len(nodes), 'meshes': len(meshes),
            'vertices': positions, 'triangles': triangles,
            'warning': 'Static geometry only; world units, frame alignment, exact variant and joint rigging are NOT verified'}


class ModelStore:
    def __init__(self, db_path):
        self.folder = None if str(db_path) == ':memory:' else Path(str(db_path) + '.oem_cobots')
        self.lock = threading.RLock()
        self.mem = {}

    def _paths(self, model_id):
        if model_id not in MODELS:
            raise ValueError('Unknown cobot model identifier')
        return self.folder / (model_id + '.glb'), self.folder / (model_id + '.json')

    def metadata(self, model_id):
        if model_id not in MODELS:
            raise ValueError('Unknown cobot model identifier')
        with self.lock:
            if self.folder is None:
                return self.mem.get(model_id, (None, None))[1]
            _, meta = self._paths(model_id)
            if meta.exists():
                return json.loads(meta.read_text('utf-8'))
            return None

    def catalog(self):
        result = []
        for model in COBOTS:
            current = self.metadata(model['id'])
            result.append({**model, 'imported': current is not None,
                           'visual_status': 'USER_SUPPLIED_GEOMETRY_UNVERIFIED' if current else 'OEM_CAD_NOT_INCLUDED',
                           'import': current})
        return {'schema': 'forge-cobot-oem-catalog-v019', 'models': result,
                'manufacturer_files_bundled': False,
                'message': 'Upload a lawful, original manufacturer GLB to display that geometry in the browser factory. No CAD accuracy, calibration, joint articulation, or safety is certified.'}

    def model_bytes(self, model_id):
        if model_id not in MODELS:
            raise ValueError('Unknown cobot model identifier')
        with self.lock:
            if self.folder is None:
                entry = self.mem.get(model_id)
                return entry[0] if entry else None
            p, _ = self._paths(model_id)
            return p.read_bytes() if p.exists() else None

    def import_glb(self, model_id, blob, *, label, license_acknowledged, provenance='USER_SUPPLIED'):
        if model_id not in MODELS:
            raise ValueError('Unknown cobot model identifier')
        if license_acknowledged is not True:
            raise ValueError('Confirm that you have the legal right to use this model')
        if not isinstance(label, str) or not 3 <= len(label) <= 180 or any(ord(c) < 32 for c in label):
            raise ValueError('Provide a short readable source / file label')
        info = validate_glb(blob)
        doc = {'model_id': model_id, 'model': MODELS[model_id]['model'],
               'source_label': label, 'sha256': hashlib.sha256(blob).hexdigest(),
               'geometry': info, 'legal_use_confirmed_by_importer': True,
               'provenance': provenance, 'manufacturer_verified': False,
               'articulated': False, 'usable_for_motion_safety': False,
               'note': 'User-supplied geometry is NOT manufacturer certified by ForgeTwin; check scale and axes in your CAD tool.'}
        with self.lock:
            if self.folder is None:
                self.mem[model_id] = (blob, doc)
            else:
                self.folder.mkdir(parents=True, exist_ok=True)
                target, meta = self._paths(model_id)
                for out, content in ((target, blob), (meta, json.dumps(doc, indent=2).encode('utf-8'))):
                    fd, temp = tempfile.mkstemp(dir=self.folder, prefix='.oem-import-', suffix='.tmp')
                    try:
                        with os.fdopen(fd, 'wb') as stream:
                            stream.write(content)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(temp, out)
                    finally:
                        if os.path.exists(temp):
                            os.unlink(temp)
        return doc

    def import_b64(self, request):
        if not isinstance(request, dict):
            raise ValueError('Expected import request')
        b64 = request.get('glb_b64')
        if not isinstance(b64, str) or len(b64) > (MAX_UPLOAD_BYTES * 4 // 3 + 200):
            raise ValueError('GLB base64 content missing or exceeds 18 MiB')
        try:
            blob = base64.b64decode(b64, validate=True)
        except Exception as exc:
            raise ValueError('Invalid base64 model') from exc
        return self.import_glb(request.get('model_id'), blob, label=request.get('source_label'),
                               license_acknowledged=request.get('legal_use_confirmed'))
