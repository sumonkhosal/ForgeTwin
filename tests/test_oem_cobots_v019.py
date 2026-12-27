import base64
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error

import trimesh

from industrial_twin.oem_cobots_v019 import COBOTS, MODELS, ModelStore, validate_glb
from industrial_twin.world3d import validate_asset
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


def sample_glb():
    scene=trimesh.Scene()
    scene.add_geometry(trimesh.creation.box(extents=[.3,.6,.2]))
    return scene.export(file_type='glb')


class CobotOEMV019Tests(unittest.TestCase):
    def setUp(self):
        self.glb=sample_glb()

    def test_eight_different_references_and_genuine_url(self):
        self.assertEqual(len(COBOTS),8)
        self.assertEqual(len(MODELS),8)
        for m in COBOTS:
            self.assertTrue(m['source'].startswith('https://'))
            self.assertTrue(m['description'].startswith('https://'))
            self.assertIn(m['axes'],(6,7))

    def test_geometry_validation(self):
        data=validate_glb(self.glb)
        self.assertGreater(data['triangles'],0)
        self.assertGreater(data['nodes'],0)
        self.assertIn('Static geometry',data['warning'])

    def test_reject_invalid_and_unapproved(self):
        for blob in (b'', b'12345',self.glb[:-1]):
            with self.assertRaises(ValueError):validate_glb(blob)
        with self.assertRaises(ValueError):ModelStore(':memory:').import_glb('franka_fr3',self.glb,label='my file',license_acknowledged=False)
        with self.assertRaises(ValueError):ModelStore(':memory:').import_glb('../traversal',self.glb,label='my file',license_acknowledged=True)

    def test_memory_store_and_b64(self):
        store=ModelStore(':memory:')
        uploaded=store.import_b64({'model_id':'ur10e','source_label':'local sample glb','legal_use_confirmed':True,'glb_b64':base64.b64encode(self.glb).decode()})
        self.assertFalse(uploaded['manufacturer_verified'])
        self.assertTrue(store.catalog()['models'][0]['imported'])
        self.assertEqual(self.glb,store.model_bytes('ur10e'))
        self.assertIsNone(store.model_bytes('franka_fr3'))

    def test_persistent_store(self):
        with tempfile.TemporaryDirectory() as temp:
            db=str(Path(temp)/'pilot.sqlite3')
            ModelStore(db).import_glb('ur10e',self.glb,label='local sample geometry',license_acknowledged=True)
            self.assertEqual(ModelStore(db).model_bytes('ur10e'),self.glb)
            self.assertIsNotNone(ModelStore(db).metadata('ur10e'))

    def test_world3d_can_place_original_model_without_faking_motion(self):
        a={'id':'original-fr3-01','type':'cobot_oem','name':'Franka Research 3',
           'x':7,'z':-5,'yaw':0,'params':{'oem_model_id':'franka_fr3','base_height':0.0,'speed_pct':55}}
        self.assertEqual(validate_asset(a)['type'],'cobot_oem')
        a['params']['oem_model_id']='not_a_real_model'
        with self.assertRaises(ValueError):validate_asset(a)

    def test_http_catalog_import_and_retrieve_original_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            runtime=Runtime(str(Path(temp)/'pilot.sqlite3'),auto_start=False)
            http=TwinHTTPServer(('127.0.0.1',0),runtime,None)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{http.server_address[1]}'
            def get(p):return urllib.request.urlopen(base+p,timeout=5)
            def post(p,body):
                return urllib.request.urlopen(urllib.request.Request(base+p, data=json.dumps(body).encode(),headers={'Content-Type':'application/json'},method='POST'),timeout=5)
            try:
                self.assertIn('Original Cobot CAD',get('/oem-cobots').read().decode())
                catalog=json.load(get('/api/v1/cobots/catalog'))
                self.assertEqual(len(catalog['models']),8)
                self.assertFalse(catalog['models'][0]['imported'])
                try:get('/api/v1/cobots/model?id=ur10e')
                except urllib.error.HTTPError as err:self.assertEqual(err.code,404)
                else:self.fail('missing CAD must not be claimed installed')
                imported=json.load(post('/api/v1/cobots/import',{
                    'model_id':'franka_fr3','source_label':'User-owned demo GLB',
                    'legal_use_confirmed':True,'glb_b64':base64.b64encode(self.glb).decode()}))
                self.assertFalse(imported['manufacturer_verified'])
                self.assertEqual(get('/api/v1/cobots/model?id=franka_fr3').read(),self.glb)
                self.assertTrue(any(m['id']=='franka_fr3' and m['imported'] for m in json.load(get('/api/v1/cobots/catalog'))['models']))
                self.assertEqual(json.load(get('/api/v1/health'))['healthy'],True)
            finally:
                http.shutdown();http.server_close();runtime.close();thread.join(timeout=3)


if __name__=='__main__':unittest.main()
