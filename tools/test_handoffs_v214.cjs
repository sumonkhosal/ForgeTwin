'use strict';
/* Pure JS renderer smoke with actual v2.14 portable examples; no Chromium claim. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx={console,Math,Map,Set,Object,Array,Number,JSON,Boolean};vm.createContext(ctx);
for(const f of ['lab_evidence_v209.js','workcell_motion_v213.js','handoffs_v214.js'])
 vm.runInContext(fs.readFileSync('src/industrial_twin/static/'+f,'utf8'),ctx);
const phase=vm.runInContext('Handoffs214',ctx);
const motion=vm.runInContext('WorkcellMotion213',ctx);
const lab=vm.runInContext('LabEvidence209',ctx);
for(const [file,sid] of [
 ['PulseForge_v217_Inspection_Release.json','qc_N'],
 ['SurveyUAV_v217_Assembly_Release.json','C40'],
 ['Classic1600_v217_CNC_Release.json','E10'],
 ['Compact_v217_Virtual_Release_Gates.json','make-a']]){
 const raw=JSON.parse(fs.readFileSync('examples/workcells/'+file,'utf8'));
 const project=raw.format==='forgetwin-asset-package-1'?raw.payload:raw;
 const h=project.workcell_handoffs[sid],st=project.stations.find(s=>s.id===sid),pl=project.plants.find(s=>s.id===st.plant);
 const link=project.lab_evidence?.[sid];
 const job={slot:link?.slot??0,asset:link?.asset??null,t:10,end_t:10+st.minutes+h.load_min+h.unload_min};
 const active=new Map([[sid,[job]]]);
 function at(min){return phase.compose(project,pl,[0,0],active,min,false);}
 const load=at(job.t+.5),proc=at(job.t+h.load_min+.5),unload=at(job.t+h.load_min+st.minutes+.5);
 assert.equal(load.stats.loading,1);assert.equal(proc.stats.processing,1);assert.equal(unload.stats.unloading,1);
 assert(load.objects.length>0&&proc.objects.length>0&&unload.objects.length>0);
 assert.equal(phase.compose(project,pl,[0,0],new Map(),job.t+1,false).objects.length,0);
 if(link){
  assert.equal(motion.compose(project,pl,[0,0],active,job.t+.5,false,true).objects.length,0,'Robot/CAM must not process during loading');
  assert.equal(lab.compose(project,pl,[0,0],active,job.t+.5,false).objects.length,0,'Lab overlay must not run during loading');
  const fixMin=project.workcell_sequences?.[sid]?.fixture_confirm_min||0;
  assert(motion.compose(project,pl,[0,0],active,job.t+h.load_min+fixMin+.005,false,true).objects.length>0,'motion after loading');
 }
 console.log('PASS',file,'phase counts',load.stats.loading,proc.stats.processing,unload.stats.unloading);
}
const html=fs.readFileSync('src/industrial_twin/static/universal_builder.html','utf8');
for(const id of ['v214Station','v214Preview','v214Accept','v214Remove','v214Load','v214Unload','v214Mode','v214Assumption'])
 assert(html.includes('id="'+id+'"'), 'Missing UI control: '+id);
assert(html.includes('/handoffs_v214.js'));
console.log('PASS reviewed phase UI DOM IDs and shared renderer hook');
