import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from industrial_twin.analytics_studio_v014 import example_graph, run_graph, validate_graph, WorkflowLibrary, SCHEMA
from industrial_twin.runtime import Runtime
from industrial_twin.server import TwinHTTPServer


def make_graph(kinds):
    return {'schema_version':SCHEMA,'name':'Engineering study',
            'nodes':[{'id':f'node{i}','type':k,'x':i*120,'y':70,'params':({
                'target':'cycle_time_s','features':['belt_speed_mps','motor_current_a','temperature_c']} if k=='features' else {})} for i,k in enumerate(kinds)],
            'edges':[{'from':f'node{i}','to':f'node{i+1}'} for i in range(len(kinds)-1)]}

class GraphValidationTests(unittest.TestCase):
    def test_demo_graph(self):self.assertEqual(len(validate_graph(example_graph())[2]),10)
    def test_repeatable(self):self.assertEqual(run_graph(example_graph()),run_graph(example_graph()))
    def test_regression_metrics(self):
        result=run_graph(example_graph())
        self.assertGreater(result['metrics']['n7']['metrics']['r2'],0.2)
        self.assertEqual(result['source_origin'],'SYNTHETIC_DEMO')
    def test_cycle_rejected(self):
        g=make_graph(['source','filter','filter','features','split','ridge','evaluate'])
        g['edges'].append({'from':'node2','to':'node1'})
        with self.assertRaisesRegex(ValueError,'requires exactly one input|cycle'):validate_graph(g)
    def test_incompatible_edge(self):
        g=make_graph(['source','features','split','ridge','evaluate'])
        g['edges'][0]['to']='node3'
        with self.assertRaisesRegex(ValueError,'Incompatible'):validate_graph(g)
    def test_duplicate_id_rejected(self):
        g=example_graph();g['nodes'][1]['id']=g['nodes'][0]['id']
        with self.assertRaisesRegex(ValueError,'Duplicate'):validate_graph(g)
    def test_unknown_node_rejected(self):
        g=example_graph();g['nodes'][1]['type']='python_eval'
        with self.assertRaisesRegex(ValueError,'Unsupported'):validate_graph(g)
    def test_feature_target_leakage(self):
        g=make_graph(['source','features','split','ridge','evaluate'])
        g['nodes'][1]['params']['features']=['cycle_time_s']
        with self.assertRaises(ValueError):run_graph(g)
    def test_impute_training_only(self):
        g=make_graph(['source','features','split','impute','scale','ridge','evaluate'])
        rows=[]
        for i in range(65):
            rows.append({'timestamp_s':i,'cycle_time_s':40+i*.2,'belt_speed_mps':None if i%7==0 else .4+i*.001,'motor_current_a':4+i*.002,'temperature_c':41+i*.01})
        res=run_graph(g,rows=rows);self.assertIn('impute_training_only',res['metrics']['node6']['preprocessing_stats'])
        self.assertEqual(res['metrics']['node6']['train_count'],48)
    def test_missing_without_imputation_rejected(self):
        g=make_graph(['source','features','split','ridge','evaluate'])
        rows=[{'timestamp_s':i,'cycle_time_s':float(i),'belt_speed_mps':None if i==1 else float(i),'motor_current_a':4.,'temperature_c':41.} for i in range(50)]
        with self.assertRaisesRegex(ValueError,'impute'):run_graph(g,rows=rows)
    def test_time_unsorted_rejected(self):
        g=make_graph(['source','features','split','ridge','evaluate'])
        rows=[{'timestamp_s':50-i,'cycle_time_s':float(i),'belt_speed_mps':float(i),'motor_current_a':4.,'temperature_c':41.} for i in range(50)]
        with self.assertRaisesRegex(ValueError,'ascending'):run_graph(g,rows=rows)
    def test_custom_knn_model(self):
        g=make_graph(['source','features','split','impute','scale','knn','evaluate'])
        g['nodes'][5]['params']={'neighbors':3}
        result=run_graph(g)
        self.assertEqual(result['metrics']['node6']['model'],'knn')
        self.assertGreaterEqual(result['metrics']['node6']['metrics']['mae'],0)
    def test_two_parallel_models(self):
        g=make_graph(['source','features','split','ridge','evaluate'])
        g['nodes'].extend([{'id':'knn1','type':'knn','x':400,'y':250,'params':{'neighbors':3}}, {'id':'eval2','type':'evaluate','x':580,'y':250,'params':{}}])
        g['edges'].extend([{'from':'node2','to':'knn1'},{'from':'knn1','to':'eval2'}])
        r=run_graph(g)
        self.assertEqual(len(r['metrics']),2)
    def test_csv_source(self):
        lines=['timestamp_s,cycle_time_s,belt_speed_mps,motor_current_a,temperature_c']
        lines += [f'{i},{40+i*.1},{.5+i*.001},4,42' for i in range(60)]
        g=make_graph(['source','features','split','ridge','evaluate'])
        r=run_graph(g,csv_text='\n'.join(lines))
        self.assertEqual(r['source_origin'],'EXTERNAL_DATASET')
    def test_benchmark_provenance(self):
        r=run_graph(example_graph());self.assertEqual(r['reports']['n8']['reference_type'],'USER_DEFINED_NOT_INDUSTRY_BENCHMARK')
    def test_size_limits(self):
        g=example_graph();g['nodes']*=6
        with self.assertRaises(ValueError):validate_graph(g)

class LibraryTests(unittest.TestCase):
    def test_persistence_and_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            path=str(Path(d)/'pilot.sqlite3');lib=WorkflowLibrary(path)
            a=lib.save(example_graph())
            self.assertEqual(a['revision'],1)
            self.assertEqual(lib.get(a['id'])['graph']['name'],example_graph()['name'])
            rev=lib.save(example_graph(),a['id'],1)
            self.assertEqual(rev['revision'],2)
            with self.assertRaisesRegex(ValueError,'revision conflict'):lib.save(example_graph(),a['id'],1)
            self.assertEqual(WorkflowLibrary(path).list()['workflows'][0]['revision'],2)
            self.assertEqual(lib.delete(a['id'],2),{'deleted':a['id']})
    def test_path_rejects_invalid_id(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):WorkflowLibrary(str(Path(d)/'db.sqlite3')).get('../../etc/passwd')

class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.rt=Runtime(str(Path(cls.temp.name)/'pilot.sqlite3'),auto_start=False)
        cls.server=TwinHTTPServer(('127.0.0.1',0),cls.rt,None);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=2);cls.rt.close();cls.temp.cleanup()
    def req(self,path,payload=None):
        data=json.dumps(payload).encode() if payload is not None else None
        req=Request(self.base+path,data=data,headers={'Content-Type':'application/json'} if data else {})
        with urlopen(req,timeout=30) as r:return r.status,r.read()
    def test_all_module_pages(self):
        for path in ['/workbench','/','/world3d','/robotpaths','/manufacturing','/fries','/engineering','/analytics-studio']:
            with self.subTest(path=path):self.assertEqual(self.req(path)[0],200)
    def test_new_scripts_and_theme(self):
        for path in ['/analytics_studio.js','/analytics_studio.css','/industrial-shell.js','/industrial-shell.css','/workbench.js']:
            with self.subTest(path=path):self.assertGreater(len(self.req(path)[1]),100)
    def test_node_catalog(self):
        data=json.loads(self.req('/api/v1/analytics/studio/types')[1]);self.assertIn('knn',data['node_types'])
    def test_execute(self):
        data=json.loads(self.req('/api/v1/analytics/studio/execute',{'graph':example_graph()})[1]);self.assertTrue(data['metrics'])
    def test_saved_graph(self):
        entry=json.loads(self.req('/api/v1/analytics/studio/library/save',{'graph':example_graph()})[1]);self.assertEqual(entry['revision'],1)
        self.assertEqual(json.loads(self.req('/api/v1/analytics/studio/library/get?id='+entry['id'])[1])['graph']['name'],example_graph()['name'])
        self.assertIn(entry['id'],self.req('/api/v1/analytics/studio/library')[1].decode())
    def test_reject_unknown_code_node(self):
        g=example_graph();g['nodes'][1]['type']='exec_python'
        with self.assertRaises(HTTPError) as e:self.req('/api/v1/analytics/studio/execute',{'graph':g})
        self.assertEqual(e.exception.code,400)

if __name__=='__main__':unittest.main()
