"""Whole-network 3D connectivity and preview continuity, without DES modifications."""
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/'src/industrial_twin/static'


def test_full_network_demo_navigation_and_truthful_labels():
    js=(STATIC/'universal_builder.js').read_text()
    html=(STATIC/'universal_builder.html').read_text()
    assert 'setShowcase302(true);' in js and 'campusOpen();' in js
    assert 'loadPlannedShowcase(' in js
    assert 'diagrammatic station-to-station conveyor links' in js
    assert 'operational belt links; other teal belts illustrate' in js
    assert 'Company network 3D · all plants' in html
    assert html.count('<script')==html.count('</script>')


def test_whole_network_belts_and_staff_without_mutating_any_project():
    script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const base='src/industrial_twin/static/';
const ctx=vm.createContext({Math,Map,Set,Object,Array,Number});
for(const f of ['living_factory_v207.js','conveyors_v300.js','worker_motion_v210.js'])vm.runInContext(fs.readFileSync(base+f,'utf8'),ctx,{filename:f});
vm.runInContext('this.LivingFactory=LivingFactory;this.Conveyors300=Conveyors300;this.WorkerMotion210=WorkerMotion210;',ctx);
const expected={
  Classic1600:{plants:11,opBelts:12,lfBelts:61,previewWorkers:47,walkers:16,previewLoads:349},
  SurveyUAV:{plants:8,opBelts:7,lfBelts:37,previewWorkers:27,walkers:9,previewLoads:163},
  PulseForge:{plants:7,opBelts:4,lfBelts:34,previewWorkers:30,walkers:13,previewLoads:150},
  PulseForge_Handling:{plants:7,opBelts:4,lfBelts:34,previewWorkers:30,walkers:13,previewLoads:150}
};
for(const [name,exp] of Object.entries(expected)){
  const j=JSON.parse(fs.readFileSync(`examples/showcases/${name}_Complete_v300.json`,'utf8'));
  const p=j.payload||j,before=JSON.stringify(p);
  ctx.p=p;
  assert.equal(p.plants.length,exp.plants);
  let count=0,operators=0,boxes=0,opBelts=0,walkers=0;
  for(const pl of p.plants){
    ctx.pl=pl;
    const a=vm.runInContext('LivingFactory.compose(p,pl,[0,0],null,new Map(),{enabled:true,box:false,time:null,showcase:true,seconds:1})',ctx);
    const b=vm.runInContext('LivingFactory.compose(p,pl,[0,0],null,new Map(),{enabled:true,box:false,time:null,showcase:true,seconds:2})',ctx);
    const c=vm.runInContext('Conveyors300.compose(p,pl,[0,0],null,null,false)',ctx);
    const w1=vm.runInContext('WorkerMotion210.compose(p,pl,[0,0],new Map(),null,false,true,1)',ctx);
    const w2=vm.runInContext('WorkerMotion210.compose(p,pl,[0,0],new Map(),null,false,true,2)',ctx);
    count+=a.stats.conveyors;
    operators+=a.stats.previewWorkers||0;
    boxes+=a.stats.previewLoads;
    opBelts+=c.stats.configured||0;
    walkers+=w1.stats.walkers||0;
    assert.equal(a.stats.conveyors,b.stats.conveyors);
    if(a.stats.conveyors)assert.notDeepEqual(a.objects,b.objects);
    if(w1.stats.walkers)assert.notDeepEqual(w1.objects,w2.objects);
  }
  assert.equal(opBelts,exp.opBelts,name+' operational conveyor belts');
  assert.equal(count,exp.lfBelts,name+' living factory supplemental belts');
  assert.equal(boxes,exp.previewLoads,name+' missing preview parcels');
  assert.equal(operators,exp.previewWorkers,name+' missing schematic staff');
  assert.equal(walkers,exp.walkers,name+' missing animated walkers');
  const audit=vm.runInContext('LivingFactory.audit(p)',ctx);
  assert.equal(audit.conveyor_visuals,exp.lfBelts);
  assert.equal(JSON.stringify(p),before);
}
"""
    result=subprocess.run(['node','-e',script],cwd=ROOT,text=True,capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr
