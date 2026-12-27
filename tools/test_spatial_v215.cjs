'use strict';
/* Browser-independent JS visual/DOM smoke; no claim of browser GUI acceptance. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx={console,Math,Map,Set,Object,Array,Number,JSON,Boolean};vm.createContext(ctx);
for(const f of ['spatial_handoffs_v215.js'])vm.runInContext(fs.readFileSync('src/industrial_twin/static/'+f,'utf8'),ctx);
const spatial=vm.runInContext('SpatialHandoffs215',ctx);
for(const file of ['Compact_v217_Virtual_Release_Gates.json','PulseForge_v217_Inspection_Release.json','SurveyUAV_v217_Assembly_Release.json','Classic1600_v217_CNC_Release.json']){
 const raw=JSON.parse(fs.readFileSync('examples/workcells/'+file,'utf8'));
 const p=raw.format==='forgetwin-asset-package-1'?raw.payload:raw;
 const port=Object.values(p.workcell_ports)[0];const pl=p.plants.find(x=>x.id===port.plant);
 const station=p.stations.find(x=>x.id===port.station),h=p.workcell_handoffs[port.station];
 const active=new Map([[port.station,[{t:10}]]]);
 const idle=spatial.compose(p,pl,[0,0],new Map(),12,false);
 const loading=spatial.compose(p,pl,[0,0],active,10+h.load_min/2,false);
 const process=spatial.compose(p,pl,[0,0],active,10+h.load_min+0.1,false);
 assert.equal(loading.stats.claimed,1);
 assert.equal(process.stats.claimed,0);
 assert.equal(idle.stats.claimed,0);
 assert(loading.objects.length>=4 && loading.stats.markers>=2);
 assert(spatial.compose(p,pl,[0,0],active,10,true).objects.length===0);
 console.log('PASS',file,'visual markers',loading.stats.markers);
}
const html=fs.readFileSync('src/industrial_twin/static/universal_builder.html','utf8');
for(const id of ['v215Station','v215Group','v215PickX','v215PickZ','v215DropX','v215DropZ','v215Assumption','v215Preview','v215Accept','v215Remove'])
 assert(html.includes('id="'+id+'"'),'missing UI control '+id);
assert(html.includes('/spatial_handoffs_v215.js'));
assert(fs.readFileSync('src/industrial_twin/static/universal_builder.js','utf8').includes('SpatialHandoffs215.compose'));
console.log('PASS v2.15 UI control IDs and shared renderer hook');
