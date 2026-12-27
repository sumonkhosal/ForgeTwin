'use strict';
/* Browser-independent JS/HTML smoke; NOT graphical browser acceptance. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const rawCoord=JSON.parse(fs.readFileSync('examples/workcells/Compact_v217_Bidirectional_Only.json','utf8'));
const p=rawCoord.format==='forgetwin-asset-package-1'?rawCoord.payload:rawCoord;
const ctx={console,Math,Map,Set,Object,Array,Number,JSON,Boolean,p};vm.createContext(ctx);
for(const file of ['workcell_coordination_v216.js'])vm.runInContext(fs.readFileSync('src/industrial_twin/static/'+file,'utf8'),ctx);
const layer=vm.runInContext('Coordination216',ctx);
const events=[
 {t:0,kind:'workcell_state',station:'make-a',job:1,state:'loading'},
 {t:8,kind:'workcell_state',station:'make-a',job:1,state:'processing'},
 {t:13,kind:'workcell_state',station:'make-a',job:1,state:'waiting_for_unload'},
 {t:16,kind:'workcell_state',station:'make-a',job:1,state:'unloading'},
 {t:17,kind:'workcell_state',station:'make-a',job:1,state:'completed'},
];
const pl=p.plants[0],active=new Map([['make-a',[{job:1,t:0,end_t:17}]]]);
let r=layer.compose(p,pl,[0,0],active,14,false,{events});
assert.equal(r.stats.waiting,1);assert.equal(r.stats.unloading,0);assert(r.objects.length>=2);
r=layer.compose(p,pl,[0,0],active,16.5,false,{events});
assert.equal(r.stats.waiting,0);assert.equal(r.stats.unloading,1);
assert.equal(layer.compose(p,pl,[0,0],active,14,true,{events}).objects.length,0);
const builder=fs.readFileSync('src/industrial_twin/static/universal_builder.js','utf8');
const start=builder.indexOf('function upperTime('),end=builder.indexOf('function snapshotAt(',start);
assert(start>=0&&end>start);
vm.runInContext(builder.slice(start,end),ctx);
const index=vm.runInContext('indexPlayback',ctx), jobs=vm.runInContext('jobsAt',ctx);
const playback=index({events:[{kind:'start',station:'make-a',job:1,t:0,end_t:14},
 {kind:'finish',station:'make-a',job:1,t:17}]});
ctx.playbackIndex=playback;
assert.equal(jobs(15,'hall').get('make-a')[0].end_t,17,'actual end must supersede nominal end');
assert.equal(jobs(18,'hall').size,0);
const html=fs.readFileSync('src/industrial_twin/static/universal_builder.html','utf8');
for(const id of ['v216Station','v216Assumption','v216Preview','v216Accept','v216Remove','v216Status','v216Rows'])assert(html.includes(`id="${id}"`));
assert(html.includes('/workcell_coordination_v216.js'));
assert(builder.includes('Coordination216.setup()')&&builder.includes('Coordination216.compose('));
console.log('PASS v2.16 DOM controls, inferred job duration, and DES-state-based 3D beacons');
