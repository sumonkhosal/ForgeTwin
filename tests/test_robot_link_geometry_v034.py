"""v0.34 source-traceable articulated proxy geometry regression tests."""
import copy
import hashlib
import json
import math
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from industrial_twin.robot_link_geometry_v034 import (
    SCHEMA, articulation, compare_pose, validate_envelopes,
)
from industrial_twin.robot_safety_v029 import validate_scene,check_configuration
from industrial_twin.robot_gantry_optimizer_v033 import demo,study
from industrial_twin.robot_studio_v028 import IDENTITY
from industrial_twin.cobot_paths import DEFAULT_START, frames
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

ROOT=Path(__file__).resolve().parent.parent
EXAMPLE=json.loads((ROOT/'examples/robotics/synthetic_articulation_manifest.json').read_text())

class LinkGeometryTests(unittest.TestCase):
    def test_synthetic_manifest_is_explicit_and_not_oem(self):
        x=validate_envelopes(EXAMPLE)
        self.assertEqual(len(x['links']),6)
        self.assertEqual(x['schema'],SCHEMA)
        self.assertFalse(x['geometry_verified_against_real_robot'])
        self.assertIn('synthetic',EXAMPLE['metadata_warning'].lower() if 'synthetic' in EXAMPLE['metadata_warning'].lower() else 'synthetic generated data')

    def test_source_sha256_matches_bundled_synthetic_glbs(self):
        for l in EXAMPLE['links']:
            source=ROOT/'assets/cad/robot_links'/l['filename']
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),l['sha256'])

    def test_reject_unacknowledged_rights(self):
        p=copy.deepcopy(EXAMPLE);p['license_acknowledged']=False
        with self.assertRaisesRegex(ValueError,'rights'):validate_envelopes(p)

    def test_reject_unreviewed_joint_frame(self):
        p=copy.deepcopy(EXAMPLE);p['alignment_reviewed']=False
        with self.assertRaisesRegex(ValueError,'alignment'):validate_envelopes(p)

    def test_reject_wrong_schema_and_unknown_model(self):
        for k,v in [('schema','other'),('model','abb_irb6700')]:
            with self.subTest(k=k):
                p=copy.deepcopy(EXAMPLE);p[k]=v
                with self.assertRaises(ValueError):validate_envelopes(p)

    def test_wrong_filename_hash_and_length(self):
        for key,value in [('filename','../evil.glb'),('filename','file.gltf'),('sha256','bad'),('sha256','Z'*64)]:
            p=copy.deepcopy(EXAMPLE);p['links'][2][key]=value
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):validate_envelopes(p)
        p=copy.deepcopy(EXAMPLE);p['links'].pop()
        with self.assertRaises(ValueError):validate_envelopes(p)

    def test_reject_invalid_sphere_values(self):
        for key,value in [('radius_m',-1),('radius_m',math.inf),('radius_m',.81),('center_m',[0,0,math.nan])]:
            p=copy.deepcopy(EXAMPLE);p['links'][0]['spheres'][0][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):validate_envelopes(p)

    def test_reject_more_than_four_spheres_and_index_swaps(self):
        p=copy.deepcopy(EXAMPLE);p['links'][0]['spheres']*=5
        with self.assertRaises(ValueError):validate_envelopes(p)
        p=copy.deepcopy(EXAMPLE);p['links'][1]['index']=5
        with self.assertRaises(ValueError):validate_envelopes(p)

    def test_reject_per_link_radii_wrong_count_or_nonfinite(self):
        for v in ([.03]*5,[.03]*5+[.25],[.03]*5+[math.nan],['hi']*6):
            with self.subTest(v=v),self.assertRaises(ValueError):validate_scene({'link_radii_m':v})

    def test_six_radii_override_uniform(self):
        s={'obstacles':[{'name':'Near','min_m':[-.68,-.61,.55],'max_m':[-.64,-.57,.60]}],
           'self_collision':False,'link_radius_m':.005}
        small=check_configuration(DEFAULT_START,'ur10e',IDENTITY,IDENTITY,s)
        varied=check_configuration(DEFAULT_START,'ur10e',IDENTITY,IDENTITY,{**s,'link_radii_m':[.12]*6})
        self.assertEqual(small['geometry_mode'],'UNIFORM_CAPSULES')
        self.assertEqual(varied['geometry_mode'],'PER_LINK_CAPSULES')
        self.assertLess(varied['minimum_clearance_mm'],small['minimum_clearance_mm'])

    def test_articulation_tcp_matches_fk(self):
        r=articulation(DEFAULT_START)
        true=frames(DEFAULT_START)['transform']
        for i in range(4):
            for j in range(4):self.assertAlmostEqual(r['tcp_world'][i][j],true[i][j],places=7)
        self.assertEqual(len(r['joint_frames_world']),6)
        self.assertEqual(len(r['spheres_world']),0)
        self.assertFalse(r['geometry_safety_certified'])

    def test_link_spheres_rotate_with_joint(self):
        a=articulation(DEFAULT_START,link_geometry=EXAMPLE)
        q=list(DEFAULT_START);q[2]+=.4
        b=articulation(q,link_geometry=EXAMPLE)
        self.assertEqual(len(a['spheres_world']),6)
        visual=articulation(DEFAULT_START,link_geometry=EXAMPLE,include_visual=True)
        self.assertEqual(len(visual['preview_triangles_world']),72)
        self.assertEqual(len(visual['preview_triangles_world'][0]['vertices_world_m']),3)
        self.assertNotEqual(a['spheres_world'][4]['center_m'],b['spheres_world'][4]['center_m'])
        self.assertNotEqual(a['joint_frames_world'][4],b['joint_frames_world'][4])

    def test_base_translation_transforms_envelopes(self):
        a=articulation(DEFAULT_START,link_geometry=EXAMPLE)
        base={'translation_m':[.17,.02,.04],'rpy_deg':[0,0,0]}
        b=articulation(DEFAULT_START,base_frame=base,link_geometry=EXAMPLE)
        for p,q in zip(a['spheres_world'],b['spheres_world']):
            for i,d in enumerate([.17,.02,.04]):self.assertAlmostEqual(q['center_m'][i]-p['center_m'][i],d,places=6)

    def test_reject_link_geometry_model_mismatch(self):
        with self.assertRaisesRegex(ValueError,'different robot'):articulation(DEFAULT_START,model='ur5e',link_geometry=EXAMPLE)
        with self.assertRaisesRegex(ValueError,'different robot'):check_configuration(DEFAULT_START,'ur5e',IDENTITY,IDENTITY,{'link_geometry':EXAMPLE})

    def test_mesh_mode_contacts_fixture_placed_at_world_sphere(self):
        ref=articulation(DEFAULT_START,link_geometry=EXAMPLE)
        center=ref['spheres_world'][2]['center_m']; lo=[c-.008 for c in center];hi=[c+.008 for c in center]
        r=check_configuration(DEFAULT_START,'ur10e',IDENTITY,IDENTITY,{'link_geometry':EXAMPLE,'obstacles':[{'name':'Source sphere fixture','min_m':lo,'max_m':hi}], 'self_collision':False})
        self.assertEqual(r['geometry_mode'],'MESH_BOUNDED_SPHERES')
        self.assertEqual(r['state'],'CONTACT')
        self.assertTrue(any(c['target']=='Source sphere fixture' for c in r['contacts']))

    def test_mesh_mode_floor_contact(self):
        s={'link_geometry':EXAMPLE,'floor_z_m':.3,'self_collision':False}
        r=check_configuration(DEFAULT_START,'ur10e',IDENTITY,IDENTITY,s)
        self.assertEqual(r['state'],'CONTACT')
        self.assertTrue(any(c['target']=='Floor' for c in r['contacts']))

    def test_pose_compare_evidence_and_flags(self):
        r=compare_pose({'joints_rad':DEFAULT_START,'model':'ur10e','collision_scene':{'link_geometry':EXAMPLE,'self_collision':False}})
        self.assertEqual(len(r['geometry_source_hashes']),6)
        self.assertEqual(r['profile_clearance']['geometry_mode'],'MESH_BOUNDED_SPHERES')
        self.assertEqual(r['uniform_capsule_reference']['geometry_mode'],'UNIFORM_CAPSULES')
        self.assertFalse(r['approval'])
        self.assertFalse(r['articulation']['controller_data_calibrated'])

    def test_optimizer_source_profile_binds_to_playback(self):
        request=demo();request['collision_scene']={'link_geometry':EXAMPLE,'self_collision':False,'obstacles':[]}
        result=study(request)
        self.assertEqual(result['collision_geometry_mode'],'MESH_BOUNDED_SPHERES')
        self.assertEqual(len(result['source_link_hashes']),6)
        self.assertIsNotNone(result['optimized_schedule'])
        self.assertEqual(len(result['playback'][0]['link_spheres_world']),6)
        self.assertFalse(result['geometry_safety_certified'])

    def test_optimizer_variable_radii_no_source_hashes(self):
        r=demo();r['collision_scene']['link_radii_m']=[.03,.04,.06,.05,.04,.03]
        out=study(r)
        self.assertEqual(out['collision_geometry_mode'],'PER_LINK_CAPSULES')
        self.assertEqual(out['source_link_hashes'],[])

    def test_offline_glb_importer_mesh_encloses_every_vertex(self):
        from tools.build_link_envelopes_v034 import build
        inputs=[ROOT/'assets/cad/robot_links'/f'link{i}.glb' for i in range(1,7)]
        with self.assertRaises(ValueError):build(inputs,'m','ur10e',False,True)
        with self.assertRaises(ValueError):build(inputs[:5],'m','ur10e',True,True)
        output=build(inputs,'m','ur10e',True,True)
        self.assertEqual(output['schema'],SCHEMA)
        import trimesh
        for source,link in zip(inputs,output['links']):
            self.assertLessEqual(len(link['preview_triangles_local_m']),24)
            mesh=trimesh.load(source,force='scene',process=False).to_mesh()
            sph=link['spheres'][0]
            for vertex in mesh.vertices:
                self.assertLessEqual(math.dist(vertex,sph['center_m']),sph['radius_m']+1e-7)

    def test_local_http_endpoints_and_no_hardware_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime=Runtime(str(Path(tmp)/'data.sqlite3'),auto_start=False)
            http=TwinHTTPServer(('127.0.0.1',0),runtime,None)
            thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
            base=f'http://127.0.0.1:{http.server_address[1]}'
            try:
                with urlopen(base+'/api/v1/robot-geometry/metadata',timeout=10) as response:
                    meta=json.load(response)
                self.assertFalse(meta['manufacturer_meshes_included'])
                post={'model':'ur10e','joints_rad':list(DEFAULT_START),'collision_scene':{'link_geometry':EXAMPLE}}
                req=Request(base+'/api/v1/robot-geometry/pose',data=json.dumps(post).encode(),headers={'Content-Type':'application/json'},method='POST')
                with urlopen(req,timeout=10) as response:answer=json.load(response)
                self.assertEqual(answer['articulation']['model'],'ur10e')
                self.assertFalse(answer['simulation_only'] is False)
                bad=copy.deepcopy(post);bad['collision_scene']['link_geometry']['license_acknowledged']=False
                request=Request(base+'/api/v1/robot-geometry/pose',data=json.dumps(bad).encode(),headers={'Content-Type':'application/json'},method='POST')
                with self.assertRaises(HTTPError) as e:urlopen(request,timeout=10)
                self.assertEqual(e.exception.code,400)
                with urlopen(base+'/gantry-optimizer',timeout=10) as response:html=response.read().decode()
                self.assertIn('geometryMode',html)
            finally:
                http.shutdown();http.server_close();runtime.close();thread.join(timeout=3)

if __name__=='__main__':unittest.main()
