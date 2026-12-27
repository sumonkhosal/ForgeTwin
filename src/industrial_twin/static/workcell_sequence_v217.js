/* ForgeTwin v2.17: optional virtual fixture and release check, never equipment/safety commands. */
const WorkcellSequence217=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 let draft=null;
 const reset=()=>{draft=null;$('v217Accept').disabled=true;};
 function refresh(){if(!p||!$('v217Station'))return;
  const pid=$('plant').value,old=$('v217Station').value;
  const available=p.stations.filter(st=>st.plant===pid&&p.workcell_coordination?.[st.id]);
  $('v217Station').replaceChildren(...available.map(st=>new Option(`${st.name} [${st.id}]`,st.id)));
  if(available.some(st=>st.id===old))$('v217Station').value=old;
  const sid=$('v217Station').value,rec=p.workcell_sequences?.[sid];
  $('v217Preview').disabled=!sid;$('v217Remove').disabled=!rec;
  if(rec){$('v217Fixture').value=rec.fixture_confirm_min;$('v217Release').value=rec.release_check_min;
   $('v217Assumption').value=rec.assumption;}
  const rows=Object.values(p.workcell_sequences||{}).filter(r=>r.plant===pid);
  if(rows.length)table($('v217Rows'),rows.map(r=>({station:r.station,fixture_min:r.fixture_confirm_min,release_min:r.release_check_min,mode:r.mode})),['station','fixture_min','release_min','mode']);
  else $('v217Rows').textContent='No virtual confirmation/release sequence configured for this hall.';
  $('v217Status').textContent=rec?'Accepted virtual fixture/release timing. Rerun to inspect workcell_sequences and workcell_custody events.':'Requires an accepted v2.16 dock coordination policy; no unreviewed delays are added.';
 }
 function setup(){
  $('v217Station').addEventListener('change',()=>{reset();refresh();});
  $('plant').addEventListener('change',()=>{reset();refresh();});
  for(const id of ['v217Fixture','v217Release','v217Assumption'])$(id).addEventListener('input',reset);
  $('v217Preview').onclick=guard(async()=>{
   reset();const before=portableText(p),sid=$('v217Station').value;
   const r=await api('universal/sequence-preview',{project:p,station:sid,
    fixture_confirm_min:Number($('v217Fixture').value),release_check_min:Number($('v217Release').value),
    assumption:$('v217Assumption').value});
   if(before!==portableText(p)||sid!==$('v217Station').value)throw Error('Project changed; preview again.');
   draft={before,station:sid,candidate:r.candidate};$('v217Accept').disabled=false;
   $('v217Status').textContent=`PREVIEW ${r.summary.nominal_cycle_min} min nominal cycle. ${r.warning}`;
  });
  $('v217Accept').onclick=guard(async()=>{
   if(!draft||draft.before!==portableText(p)||draft.station!==$('v217Station').value)throw Error('Review is stale.');
   const next=await api('universal/sequence-apply',{project:p,candidate:draft.candidate});
   if(draft.before!==portableText(p))throw Error('Project edited while accepting.');
   const pid=$('plant').value;restore(next);$('plant').value=pid;reset();refresh();
   status('v2.17 reviewed virtual fixture and output-release time enabled. Rerun simulation.');
  });
  $('v217Remove').onclick=guard(async()=>{
   const before=portableText(p),pid=$('plant').value,sid=$('v217Station').value;
   const next=await api('universal/sequence-remove',{project:p,station:sid});
   if(before!==portableText(p))throw Error('Project edited while removing.');
   restore(next);$('plant').value=pid;reset();refresh();status('v2.17 virtual gates removed; v2.16 coordination retained.');
  });
  refresh();
 }
 function statesAt(events,time){
  const states=new Map();if(!Array.isArray(events)||time===null)return states;
  for(const e of events){if(e.t>time)break;if(e.kind==='workcell_custody')states.set(e.job,e.state);}
  return states;
 }
 function compose(project,plant,origin,active,time,boxMode,simulation){
  const objects=[],stats={fixturePending:0,processing:0,releasePending:0,unloading:0};
  if(boxMode||time===null||!active?.size)return {objects,stats};
  const states=statesAt(simulation?.events,time);
  for(const [sid,policy] of Object.entries(project.workcell_sequences||{})){
   if(policy.plant!==plant.id)continue;
   const port=project.workcell_ports?.[sid];if(!port)continue;
   for(const job of (active.get(sid)||[]).slice(0,10)){
    const state=states.get(job.job);
    const [x,z]=state==='pending_release'?port.dropoff_xy:port.pickup_xy;
    let color;
    if(state==='fixture_pending'){stats.fixturePending++;color='#e3a83f';}
    else if(state==='pending_release'){stats.releasePending++;color='#a272db';}
    else if(state==='in_fixture_processing'){stats.processing++;continue;}
    else if(state==='unloading'){stats.unloading++;continue;}
    else continue;
    objects.push({origin,shape:'cylinder',x,y:.55,z,w:.52,d:.52,h:.2,color,layer:3});
    objects.push({origin,shape:'box',x,y:.84,z,w:.12,d:.12,h:.35,color,layer:3});
   }
  }
  return {objects,stats};
 }
 return Object.freeze({setup,refresh,compose,statesAt});
})();
