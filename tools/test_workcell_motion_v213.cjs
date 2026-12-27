'use strict';
/* Node-only source-bound viewer smoke, not Chromium acceptance or safety proof. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx={console,Math,Map,Set,Object,Array,Number,JSON,Boolean};vm.createContext(ctx);
for(const f of ['lab_evidence_v209.js','workcell_motion_v213.js'])
 vm.runInContext(fs.readFileSync('src/industrial_twin/static/'+f,'utf8'),ctx);
const lib=vm.runInContext('WorkcellMotion213',ctx);
for(const [name,sid,kind] of [
 ['PulseForge_v217_Inspection_Release.json','qc_N','robot'],
 ['SurveyUAV_v217_Assembly_Release.json','C40','robot'],
 ['Classic1600_v217_CNC_Release.json','E10','cnc']]){
 const raw=JSON.parse(fs.readFileSync('examples/workcells/'+name,'utf8'));
 const project=raw.format==='forgetwin-asset-package-1'?raw.payload:raw;
 const link=project.lab_evidence[sid],row=project.workcell_motion[sid],pl=project.plants.find(p=>p.id===link.plant);
 const loadMin=project.workcell_handoffs?.[sid]?.load_min||0;
 const fixMin=project.workcell_sequences?.[sid]?.fixture_confirm_min||0;
 const job={slot:link.slot,asset:link.asset,t:10,end_t:10+loadMin+fixMin+Math.max(1,Math.ceil(link.duration_s/60))};
 const active=new Map([[sid,[job]]]);
 const render=lib.compose(project,pl,[0,0],active,10+loadMin+fixMin+Math.min(1,link.duration_s/2)/60,false,true);
 assert(render.objects.length>0, name+' no objects');
 if(kind==='robot'){
  assert(render.stats.articulated===1);
  assert(render.objects.filter(x=>x.shape==='cylinder'&&Array.isArray(x.rot)).length===6);
  // Educational FK projection ends at the accepted recorded TCP within the 2 mm source tolerance.
  const samples=link.payload.samples;
  const arm=lib.fk(samples[0].slice(4,10),row.payload.model);
  assert(arm.length===7);
  const end=arm.at(-1).map((n,i)=>n+row.payload.base_xyz_m[i]);
  assert(Math.hypot(...end.map((n,i)=>n-samples[0][i+1]))<.002);
 }else{
  assert(render.stats.camPrograms===1);
  assert(render.stats.cutMoves>0&&render.stats.rapidMoves>0);
 }
 assert(lib.compose(project,pl,[0,0],active,10,false,false).objects.length===0);
 assert(lib.compose(project,pl,[0,0],active,10,true,true).objects.length===0);
 assert(lib.compose(project,pl,[0,0],new Map(),10,false,true).objects.length===0);
 console.log('PASS',name,render.objects.length+' primitives');
}
