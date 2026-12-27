import unittest,json
from copy import deepcopy
from pathlib import Path
from industrial_twin.universal_detail import proposal,move_slot,capture_group,insert_group
from industrial_twin.universal_project import simulate,validate
from industrial_twin.universal_assets import unpack,pack
from test_universal_project import example

ROOT=Path(__file__).resolve().parents[1]/'src/industrial_twin/static'
def demo():
    p=example();m={'vertices':[[0,0,0],[1,0,0],[0,1,0]],'triangles':[[0,1,2]]};a={'mesh':'triangle','m':[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1],'color':[.2,.3,.4],'layer':1};r={'station':'form','slot':0,'x':0,'z':0,'idle':[a],'frames':[[deepcopy(a)] for _ in range(3)]};return p,{'schema':'forgetwin-detailed-scene-1','meshes':{'triangle':m},'plants':{'mix':{'width':20,'depth':20,'static':[],'slots':[r]}}}
class DetailTests(unittest.TestCase):
    def test_visual_only(self):
        p,s=demo();q=proposal(p,s)['project'];self.assertNotIn('detailed_scene',p);self.assertEqual(unpack(pack(q)),q);r=simulate(p);t=simulate(q);r.pop('project_hash');t.pop('project_hash');self.assertEqual(r,t)
        shifted=move_slot(q,'mix','form',0,2,3);self.assertEqual(shifted['stations'],q['stations']);a=shifted['detailed_scene']['plants']['mix']['slots'][0];self.assertEqual(a['idle'][0]['m'][12:15],[2,0,3]);self.assertEqual(a['frames'][2][0]['m'][12:15],[2,0,3]);self.assertNotEqual(shifted,q)
    def test_invalid_entities(self):
        p,s=demo()
        for change in ('index','transform','station','hall','phase','color','duplicate'):
            b=deepcopy(s);g=b['plants']['mix'];r=g['slots'][0]
            if change=='index':b['meshes']['triangle']['triangles'][0][2]=100
            if change=='transform':r['idle'][0]['m'][15]=0
            if change=='station':r['station']='glaze'
            if change=='hall':g['width']=19
            if change=='phase':r['frames'].pop()
            if change=='color':r['idle'][0]['color'][1]=-1
            if change=='duplicate':g['slots'].append(deepcopy(r))
            with self.subTest(change=change),self.assertRaises(ValueError):proposal(p,b)
    def test_reusable_group(self):
        p,s=demo();q=proposal(p,s)['project'];g=capture_group(q,'mix','form',0);r=insert_group(p,g,'finish','glaze',0,2,3)['project'];a=r['detailed_scene']['plants']['finish']['slots'][0];self.assertEqual(a['station'],'glaze');self.assertEqual(a['frames'][1][0]['m'][12:15],[2,0,3]);self.assertEqual(simulate(r)['summary'],simulate(p)['summary']);self.assertEqual(unpack(pack(r)),r)
        with self.assertRaisesRegex(ValueError,'already'):insert_group(r,g,'finish','glaze',0,0,0)
        with self.assertRaises(ValueError):insert_group(p,g,'mix','glaze',0,0,0)
    def test_source_networks(self):
        for n,slots in [('classic',90),('survey',38)]:
            with self.subTest(n=n):
                p=unpack(json.loads((ROOT/f'universal_{n}_layout.json').read_text()));validate(p)
                self.assertEqual(sum(s['positions'] for s in p['stations']),slots)
                self.assertEqual(unpack(pack(p)),p)
