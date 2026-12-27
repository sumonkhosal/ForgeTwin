"""Automotive factory is a standalone synthetic example; these are model/interface tests."""
import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from industrial_twin.automotive_factory_v049 import AutomotiveWorkspace, DEFAULT, STATIONS, analyze, validate
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer

class AutomotivePlantTests(unittest.TestCase):
 def test_station_layout_and_quantities(self):
  doc=analyze(time_s=1510)
  self.assertEqual(len(doc['stations']),13)
  self.assertEqual(sum(x['robots'] for x in doc['stations']),24)
  self.assertEqual(doc['production']['conveyor_segments'],14)
  self.assertEqual(doc['production']['virtual_fixtures'],18)
  self.assertTrue(doc['production']['cars_completed_model']>=1)
 def test_bottleneck_and_cycle_comparison(self):
  baseline=analyze()
  self.assertEqual(baseline['production']['nominal_takt_s'],144)
  self.assertEqual(baseline['production']['bottleneck_station_ids'],['PT-20'])
  altered=copy.deepcopy(DEFAULT);altered['station_cycle_s']['PT-20']=82.
  result=analyze(altered)
  self.assertGreater(result['production']['available_vehicles_per_hour'],baseline['production']['available_vehicles_per_hour'])
  self.assertEqual(result['production']['bottleneck_station_ids'],['GA-40'])
 def test_invalid_data(self):
  invalid=[{'line_speed_mps':float('nan')},{'station_cycle_s':{}},{'availability_pct':120},{'paint_enabled':0},{'vehicles_in_view':50}]
  for update in invalid:
   with self.subTest(update=update):
    c=copy.deepcopy(DEFAULT);c.update(update)
    with self.assertRaises(ValueError):validate(c)
 def test_paint_disabled_zero_throughput(self):
  c=copy.deepcopy(DEFAULT);c['paint_enabled']=False
  report=analyze(c)
  self.assertEqual(report['production']['available_vehicles_per_hour'],0)
  self.assertTrue(any('Paint shop disabled' in s for s in report['warnings']))
 def test_revision_persistence(self):
  with tempfile.TemporaryDirectory() as td:
   p=str(Path(td)/'plant.sqlite3');w=AutomotiveWorkspace(p);c=copy.deepcopy(DEFAULT);c['line_speed_mps']=0.4
   w.save(c,1)
   self.assertEqual(AutomotiveWorkspace(p).scene()['config']['line_speed_mps'],0.4)
   with self.assertRaises(ValueError):w.save(c,1)
   self.assertEqual(w.reset(2)['config']['line_speed_mps'],DEFAULT['line_speed_mps'])

class AutomotiveHTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory()
  cls.rt=Runtime(str(Path(cls.tmp.name)/'plant.sqlite3'),auto_start=False)
  cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None)
  cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
  cls.base=f'http://127.0.0.1:{cls.server.server_port}'
 @classmethod
 def tearDownClass(cls):
  cls.server.shutdown();cls.server.server_close();cls.thread.join(4);cls.rt.close();cls.tmp.cleanup()
 def req(self,path,body=None):
  r=Request(self.base+path,data=json.dumps(body).encode('utf-8') if body is not None else None,headers={'Content-Type':'application/json'} if body is not None else {},method='POST' if body is not None else 'GET')
  with urlopen(r,timeout=7) as response:return response.status,response.read()
 def test_page_and_assets(self):
  for path,marker in [('/automotive',b'auto3d'),('/automotive.js',b'carBody'),('/automotive.css',b'.viewport-container')]:
   status,content=self.req(path)
   self.assertEqual(status,200)
   self.assertIn(marker,content)
 def test_synthetic_plant_get(self):
  _,b=self.req('/api/v1/automotive?time_s=1510');d=json.loads(b)
  self.assertEqual(d['schema_version'],'forgetwin-automotive-example-v1')
  self.assertEqual(d['production']['robots'],24)
 def test_evaluate_and_save(self):
  _,b=self.req('/api/v1/automotive');d=json.loads(b);c=copy.deepcopy(d['config']);c['station_cycle_s']['PT-20']=70
  _,b=self.req('/api/v1/automotive/evaluate',{'config':c,'time_s':1700});alt=json.loads(b)
  self.assertGreater(alt['production']['nominal_vehicles_per_hour'],d['production']['nominal_vehicles_per_hour'])
  _,b=self.req('/api/v1/automotive');self.assertEqual(json.loads(b)['config']['station_cycle_s']['PT-20'],144)
  _,b=self.req('/api/v1/automotive/save',{'config':c,'expected_revision':d['revision']})
  self.assertEqual(json.loads(b)['revision'],d['revision']+1)
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/automotive/save',{'config':c,'expected_revision':d['revision']})
  self.assertEqual(cm.exception.code,400)
 def test_invalid_and_no_hardware_output(self):
  _,b=self.req('/api/v1/automotive');c=json.loads(b)['config'];c['line_speed_mps']=-1
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/automotive/evaluate',{'config':c})
  self.assertEqual(cm.exception.code,400)
  with self.assertRaises(HTTPError) as cm:self.req('/api/v1/automotive/plc-activate',{'start':True})
  self.assertEqual(cm.exception.code,404)

if __name__=='__main__':unittest.main()
