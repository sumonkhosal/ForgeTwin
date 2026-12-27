"""v3.0.2: preserve source-linked workcell preview visibility in all showcases."""
from pathlib import Path
from html.parser import HTMLParser
import subprocess

ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/'src/industrial_twin/static'


def test_showcase_controls_and_script_load_order():
    html=(STATIC/'universal_builder.html').read_text()
    assert html.count('<script')==html.count('</script>')
    assert html.index('/workcell_motion_v213.js')<html.index('/factory_showcase_v302.js')<html.index('/universal_builder.js')
    for id in ('showcase302Toggle','showcase302Focus','showcase302Status'):
        assert html.count(f'id="{id}"')==1
    js=(STATIC/'universal_builder.js').read_text()
    for code in ('FactoryShowcase302.compose','focusShowcase302','setShowcase302(true)','showcase302On'):
        assert code in js


def test_motion_source_preview_concrete_geometry_and_immutability():
    script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert'),base='src/industrial_twin/static/';
const ctx=vm.createContext({Math,Map,Set,Object,Array,Number});
for(const file of ['workcell_motion_v213.js','factory_showcase_v302.js'])vm.runInContext(fs.readFileSync(base+file,'utf8'),ctx,{filename:file});
const firstPlantExpected={
 Classic1600:{workers:2,previewLoads:6,cnc:1,robots:1,illustrativeArms:0},
 SurveyUAV:{workers:1,previewLoads:3,cnc:0,robots:1,illustrativeArms:0},
 PulseForge:{workers:3,previewLoads:6,cnc:0,robots:3,illustrativeArms:0},
 PulseForge_Handling:{workers:3,previewLoads:6,cnc:0,robots:3,illustrativeArms:0}
};
const totalRobotsExpected={Classic1600:19,SurveyUAV:13,PulseForge:9,PulseForge_Handling:10};
const totalRobotArmsExpected={Classic1600:61,SurveyUAV:26,PulseForge:18,PulseForge_Handling:19};
for(const name of ['Classic1600','SurveyUAV','PulseForge','PulseForge_Handling']){
 const json=JSON.parse(fs.readFileSync('examples/showcases/'+name+'_Complete_v300.json','utf8'));
 const project=json.payload||json,copy=JSON.stringify(project);
 const cell=Object.values(project.workcell_motion)[0];
 const plant=project.plants.find(p=>p.id===cell.plant);
 ctx.project=project;ctx.plant=plant;
 const idle=vm.runInContext('FactoryShowcase302.compose(project,plant,[0,0],0,true)',ctx);
 const moved=vm.runInContext('FactoryShowcase302.compose(project,plant,[0,0],1.2,true)',ctx);
 const exp=firstPlantExpected[name];
 for(const [k,v] of Object.entries(exp))assert.strictEqual(idle.stats[k],v,name+' '+k);
 assert.ok(idle.objects.length>=15);
 assert.notDeepStrictEqual(idle.objects,moved.objects);
 let totalRobots=0,totalArms=0;
 for(const pl of project.plants){
  ctx.pl=pl;
  const r=vm.runInContext('FactoryShowcase302.compose(project,pl,[0,0],0.5,true)',ctx);
  totalRobots+=r.stats.robots;
  totalArms+=r.stats.robotArms||r.stats.robots;
  assert.strictEqual(r.stats.illustrativeArms,0,name+' '+pl.id+' unexpected illustrative arm');
  const hw=pl.width/2,hd=pl.depth/2;
  for(const o of r.objects)if(o.pos){assert.ok(Math.abs(o.pos[0])<=hw+0.01&&Math.abs(o.pos[2])<=hd+0.01,name+' '+pl.id+' OOB');}
 }
 assert.strictEqual(totalRobots,totalRobotsExpected[name],name+' total robots');
 assert.strictEqual(totalArms,totalRobotArmsExpected[name],name+' total multi-slot robot arms');
 assert.strictEqual(JSON.stringify(project),copy);
}
"""
    r=subprocess.run(['node','-e',script],cwd=ROOT,capture_output=True,text=True,timeout=15)
    assert r.returncode==0,r.stderr


def test_server_serves_factory_showcase_v302():
    from industrial_twin.api.static_routes import STATIC_ROUTES
    assert STATIC_ROUTES.get('/factory_showcase_v302.js') == 'factory_showcase_v302.js'
