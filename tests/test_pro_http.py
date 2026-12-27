"""HTTP conformance for the professional offline workbench endpoints."""
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class ProfessionalHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.rt=Runtime(str(Path(cls.temp.name)/'pilot.db'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3)
        cls.rt.close();cls.temp.cleanup()

    def req(self,path,body=None,raw=False):
        payload=json.dumps(body).encode() if body is not None else None
        headers={'Content-Type':'application/json'} if body is not None else {}
        request=Request(self.base+path,data=payload,headers=headers,method='POST' if payload is not None else 'GET')
        with urlopen(request,timeout=15) as resp:
            data=resp.read()
            return data if raw else json.loads(data)

    def test_frontend_pro_script_exists(self):
        script=self.req('/pro.js',raw=True)
        self.assertIn(b'Facility layout workbench',script)

    def test_get_layout(self):
        result=self.req('/api/v1/layout')
        self.assertEqual(len(result['positions']),7)
        self.assertEqual(result['model'],'DRAWING_ONLY')

    def test_layout_post_and_current_metadata(self):
        existing=self.req('/api/v1/layout')
        updated=self.req('/api/v1/layout/save',{'positions':existing['positions'],'expected_revision':existing['revision']})
        self.assertEqual(updated['revision'],existing['revision']+1)
        self.assertEqual(self.req('/api/v1/metadata')['layout_revision'],updated['revision'])

    def test_layout_rejects_revision_collision(self):
        with self.assertRaises(HTTPError) as ctx:
            self.req('/api/v1/layout/save',{'positions':self.req('/api/v1/layout')['positions'],'expected_revision':0})
        self.assertEqual(ctx.exception.code,400)

    def test_template_save_read_delete(self):
        s=self.req('/api/v1/state')['scenario']
        new=self.req('/api/v1/scenarios/library/save',{'name':'Design A','description':'Trial','configuration':s})
        self.assertEqual(new['name'],'Design A')
        library=self.req('/api/v1/scenarios/library')['templates']
        self.assertTrue(any(t['template_id']==new['template_id'] for t in library))
        self.req('/api/v1/scenarios/library/delete',{'template_id':new['template_id']})
        self.assertNotIn(new['template_id'],[t['template_id'] for t in self.req('/api/v1/scenarios/library')['templates']])

    def test_study_evaluates_draft(self):
        result=self.req('/api/v1/scenarios/study',{'horizon_s':240,'overrides':{'cnc_process_s':20}})
        self.assertEqual(result['results'][0]['configuration']['cnc_process_s'],20)
        self.assertEqual(len(result['results']),5)

    def test_notes_roundtrip(self):
        run_id=self.req('/api/v1/state')['run_id']
        added=self.req('/api/v1/notes/add',{'run_id':run_id,'severity':'warning','note':'Inspect downstream sensor'})
        self.assertEqual(added['severity'],'warning')
        self.assertIn(added['note_id'],[x['note_id'] for x in self.req('/api/v1/notes?run_id='+run_id)['notes']])
        self.req('/api/v1/notes/delete',{'run_id':run_id,'note_id':added['note_id']})
        self.assertNotIn(added['note_id'],[x['note_id'] for x in self.req('/api/v1/notes?run_id='+run_id)['notes']])

    def test_invalid_note_severity_rejected(self):
        with self.assertRaises(HTTPError) as ctx:
            self.req('/api/v1/notes/add',{'severity':'dangerous','note':'foo'})
        self.assertEqual(ctx.exception.code,400)

    def test_comparison_endpoint(self):
        a=self.req('/api/v1/state')['run_id']
        self.req('/api/v1/simulation/action',{'action':'reset'})
        b=self.req('/api/v1/state')['run_id']
        result=self.req('/api/v1/runs/compare?ids='+a+','+b)
        self.assertEqual(len(result['runs']),2)

    def test_evidence_zip_endpoint(self):
        archive=self.req('/api/v1/evidence.zip',raw=True)
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            manifest=json.loads(z.read('manifest.json'))
            self.assertFalse(manifest['physical_evidence'])
            self.assertIn('run_report.json',manifest['files'])

    def test_reject_giant_json_request(self):
        huge='x'*20000
        with self.assertRaises(HTTPError) as ctx:
            self.req('/api/v1/notes/add',{'note':huge})
        self.assertEqual(ctx.exception.code,400)

if __name__=='__main__':unittest.main()
