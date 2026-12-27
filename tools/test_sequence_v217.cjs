'use strict';
/* Browser-independent JS/DOM smoke. Not graphical browser or Windows acceptance. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const rawSeq=JSON.parse(fs.readFileSync('examples/workcells/Compact_v217_Virtual_Release_Gates.json','utf8'));
const project=rawSeq.format==='forgetwin-asset-package-1'?rawSeq.payload:rawSeq;
const ctx={console,Math,Map,Set,Object,Array,Number,JSON,Boolean,p:project};vm.createContext(ctx);
vm.runInContext(fs.readFileSync('src/industrial_twin/static/workcell_sequence_v217.js','utf8'),ctx);
const visual=vm.runInContext('WorkcellSequence217',ctx);
const events=[
 {t:0,kind:'workcell_custody',job:1,state:'loading'},
 {t:8,kind:'workcell_custody',job:1,state:'fixture_pending'},
 {t:10,kind:'workcell_custody',job:1,state:'in_fixture_processing'},
 {t:15,kind:'workcell_custody',job:1,state:'processed_pending_unload'},
 {t:16,kind:'workcell_custody',job:1,state:'unloading'},
 {t:17,kind:'workcell_custody',job:1,state:'pending_release'},
 {t:20,kind:'workcell_custody',job:1,state:'output_buffer'}];
const plant=project.plants[0],active=new Map([['make-a',[{job:1,t:0,end_t:20}]]]);
let r=visual.compose(project,plant,[0,0],active,9,false,{events});
assert.equal(r.stats.fixturePending,1);assert.equal(r.stats.releasePending,0);
assert(r.objects.length===2,'fixture stage must produce two visual objects');
r=visual.compose(project,plant,[0,0],active,18,false,{events});
assert.equal(r.stats.releasePending,1);assert.equal(r.stats.fixturePending,0);
assert(r.objects.length===2,'release stage must produce two visual objects');
assert.equal(visual.compose(project,plant,[0,0],active,18,true,{events}).objects.length,0);
assert.equal(visual.compose(project,plant,[0,0],new Map(),18,false,{events}).objects.length,0);
assert.equal(visual.compose(project,plant,[0,0],active,21,false,{events}).objects.length,0);
const html=fs.readFileSync('src/industrial_twin/static/universal_builder.html','utf8');
for(const id of ['v217Station','v217Fixture','v217Release','v217Assumption','v217Preview','v217Accept','v217Remove','v217Status','v217Rows'])assert(html.includes(`id="${id}"`));
const builder=fs.readFileSync('src/industrial_twin/static/universal_builder.js','utf8');
assert(html.includes('/workcell_sequence_v217.js') && builder.includes('WorkcellSequence217.setup()')&&builder.includes('WorkcellSequence217.compose('));
assert(html.includes('data-result="workcell_sequences"'),'simulation metric evidence tab');
assert(html.includes('data-result="custody"')&&builder.includes("resultType==='custody'"),'custody event inspector');
console.log('PASS v2.17 panel, metrics tab, source-time custody beacons, and JS module integration');
