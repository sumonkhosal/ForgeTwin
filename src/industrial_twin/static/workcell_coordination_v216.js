/* ForgeTwin v2.16: DES-only shared load/unload dock status, never real safety interlocks. */
const Coordination216=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 let draft=null;
 const reset=()=>{draft=null;$('v216Accept').disabled=true;};
 function refresh(){if(!p||!$('v216Station'))return;
  const pid=$('plant').value,old=$('v216Station').value;
  const eligible=p.stations.filter(st=>st.plant===pid&&p.workcell_ports?.[st.id]);
  $('v216Station').replaceChildren(...eligible.map(st=>new Option(`${st.id} · ${st.name}`,st.id)));
  if(eligible.some(st=>st.id===old))$('v216Station').value=old;
  const sid=$('v216Station').value,rec=p.workcell_coordination?.[sid];
  $('v216Preview').disabled=!sid;$('v216Remove').disabled=!rec;
  if(sid)$('v216Assumption').value=rec?.assumption||'Declared shared dock for loading/unloading; no measured motion, robot interlocks, or safety validation.';
  const rows=Object.values(p.workcell_coordination||{}).filter(r=>r.plant===pid);
  if(rows.length)table($('v216Rows'),rows.map(r=>({station:r.station,mode:r.mode,staging:p.workcell_ports?.[r.station]?.shared_staging_id||'stale'})),['station','mode','staging']);
  else $('v216Rows').textContent='No bidirectional staging in this hall. v2.15 loading-only behavior is retained.';
  $('v216Status').textContent=rec?`Accepted coordinated unloading at ${sid}. Run the simulation and inspect workcell_coordination for wait metrics.`:'Choose a reviewed v2.15 staging record; loading-only behavior is the default.';
 }
 function setup(){
  $('v216Station').addEventListener('change',()=>{reset();refresh();});
  $('plant').addEventListener('change',()=>{reset();refresh();});
  $('v216Assumption').addEventListener('input',reset);
  $('v216Preview').onclick=guard(async()=>{
   reset();const before=portableText(p),sid=$('v216Station').value;
   const r=await api('universal/coordination-preview',{project:p,station:sid,assumption:$('v216Assumption').value});
   if(before!==portableText(p)||sid!==$('v216Station').value)throw Error('Project changed; preview again.');
   draft={before,station:sid,candidate:r.candidate};$('v216Accept').disabled=false;
   $('v216Status').textContent=`PREVIEW: ${r.summary.shared_staging_id}, ${r.summary.load_min} min LOAD and ${r.summary.unload_min} min UNLOAD. ${r.warning}`;
  });
  $('v216Accept').onclick=guard(async()=>{
   if(!draft||draft.before!==portableText(p)||draft.station!==$('v216Station').value)throw Error('Review is stale.');
   const next=await api('universal/coordination-apply',{project:p,candidate:draft.candidate});
   if(draft.before!==portableText(p))throw Error('Project edited while accepting.');
   const pid=$('plant').value;restore(next);$('plant').value=pid;reset();refresh();status('Bidirectional dock locking accepted; rerun simulation to generate actual unloading waits.');
  });
  $('v216Remove').onclick=guard(async()=>{
   const before=portableText(p),sid=$('v216Station').value,pid=$('plant').value;
   const next=await api('universal/coordination-remove',{project:p,station:sid});
   if(before!==portableText(p))throw Error('Project edited while removing.');
   restore(next);$('plant').value=pid;reset();refresh();status('Coordination disabled; v2.15 pickup/loading constraints remain.');
  });refresh();
 }
 function statesAt(simulation,time){
  const states=new Map();
  if(time===null)return states;
  for(const e of simulation?.events||[]){if(e.t>time)break;
   if(e.kind==='workcell_state')states.set(e.job,e.state);}
  return states;
 }
 function compose(project,pl,origin,active,time,boxMode,simulation){
  const objects=[],stats={waiting:0,unloading:0,processing:0,loading:0};
  if(boxMode||time===null||!active?.size)return {objects,stats};
  const states=statesAt(simulation,time);
  for(const [sid,policy] of Object.entries(project.workcell_coordination||{})){
   if(policy.plant!==pl.id)continue;
   const port=project.workcell_ports?.[sid];if(!port)continue;
   for(const job of (active.get(sid)||[]).slice(0,12)){
    const state=states.get(job.job);if(state==='waiting_for_unload')stats.waiting++;
    else if(Object.prototype.hasOwnProperty.call(stats,state))stats[state]++;
    else continue;
    if(state!=='waiting_for_unload'&&state!=='unloading')continue;
    const color=state==='waiting_for_unload'?'#ed7a35':'#8a65cb';
    const [x,z]=port.dropoff_xy;
    objects.push({origin,yaw:0,shape:'cylinder',x,y:.43,z,w:.70,d:.70,h:.24,color,layer:3});
    objects.push({origin,yaw:0,shape:'box',x,y:.70,z,w:.20,d:.20,h:.27,color,layer:3});
   }
  }
  return {objects,stats};
 }
 return Object.freeze({setup,refresh,compose,statesAt});
})();
