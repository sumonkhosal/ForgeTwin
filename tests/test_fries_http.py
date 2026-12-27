import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class FriesHTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  cls.rt=Runtime(str(Path(cls.tmp.name)/'fries.sqlite3'),auto_start=False)
  cls.sv=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.th=threading.Thread(target=cls.sv.serve_forever,daemon=True);cls.th.start()
  cls.base='http://127.0.0.1:'+str(cls.sv.server_port)
 @classmethod
 def tearDownClass(cls):
  cls.sv.shutdown();cls.sv.server_close();cls.th.join(timeout=3);cls.rt.close();cls.tmp.cleanup()
 def req(self,path,body=None):
  req=Request(self.base+path,data=json.dumps(body).encode('utf-8') if body is not None else None,headers={'Content-Type':'application/json'} if body is not None else {},method='POST' if body is not None else 'GET')
  with urlopen(req,timeout=5) as res:return res.status,res.read()
 def test_page_files(self):
  for path,fragment in [('/fries',b'plant3d'),('/fries.js',b'WebGL'),('/fries.css',b'.viewport')]:
   status,text=self.req(path);self.assertEqual(status,200);self.assertIn(fragment,text)
 def test_get(self):
  _,body=self.req('/api/v1/fries?time_s=900');doc=json.loads(body);self.assertEqual(len(doc['stages']),18)
 def test_evaluate_does_not_save(self):
  _,body=self.req('/api/v1/fries');doc=json.loads(body);config=copy.deepcopy(doc['config']);config['raw_input_kg_h']=1700
  _,body=self.req('/api/v1/fries/evaluate',{'config':config});self.assertEqual(json.loads(body)['summary']['raw_kg_h'],1700)
  _,body=self.req('/api/v1/fries');self.assertNotEqual(json.loads(body)['config']['raw_input_kg_h'],1700)
 def test_save_revision_and_reset(self):
  _,body=self.req('/api/v1/fries');doc=json.loads(body);conf=copy.deepcopy(doc['config']);conf['raw_input_kg_h']=3600
  _,body=self.req('/api/v1/fries/save',{'config':conf,'expected_revision':doc['revision']})
  self.assertEqual(json.loads(body)['revision'],doc['revision']+1)
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/fries/save',{'config':conf,'expected_revision':doc['revision']})
  self.assertEqual(cm.exception.code,400)
  _,body=self.req('/api/v1/fries/reset',{'expected_revision':doc['revision']+1});self.assertEqual(json.loads(body)['config']['raw_input_kg_h'],3200)
 def test_staffing_and_compare(self):
  _,body=self.req('/api/v1/fries');c=json.loads(body)['config']
  _,body=self.req('/api/v1/fries/compare',{'config':c});self.assertEqual(len(json.loads(body)),5)
  _,body=self.req('/api/v1/fries/staffing',{'config':c,'budget':2});self.assertIn('recommended_workers',json.loads(body))
 def test_invalid_returns_400(self):
  _,body=self.req('/api/v1/fries');c=json.loads(body)['config'];c['targets_c']['blanch']=-200
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/fries/evaluate',{'config':c});self.assertEqual(cm.exception.code,400)
 def test_no_physical_control_endpoint(self):
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/fries/actuate',{'motor_id':'fryer','start':True});self.assertEqual(cm.exception.code,404)

if __name__=='__main__':unittest.main()
