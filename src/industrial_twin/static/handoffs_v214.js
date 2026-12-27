/* ForgeTwin v2.14 — opt-in DES station load/process/unload phases.
 * All phases are user DECLARATIONS, not interpreted robot grabs/CNC interlocks.
 */
const Handoffs214=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 let draft=null;
 function reset(){draft=null;$('v214Accept').disabled=true;}
 function refresh(){if(!p||!$('v214Station'))return;
  const pid=$('plant').value, prior=$('v214Station').value;
  const slots=p.stations.filter(s=>s.plant===pid);
  $('v214Station').replaceChildren(...slots.map(s=>new Option(`${s.id} · ${s.name}`,s.id)));
  if(slots.some(s=>s.id===prior))$('v214Station').value=prior;
  const sid=$('v214Station').value,h=p.workcell_handoffs?.[sid];
  $('v214Remove').disabled=!h;
  $('v214Mode').value=h?.mode||'manual';
  $('v214Load').value=String(h?.load_min??1);$('v214Unload').value=String(h?.unload_min??1);
  $('v214Assumption').value=h?.assumption||'Planning assumption: operator loads and unloads a unit (not physically measured).';
  const available=Object.values(p.workcell_handoffs||{}).filter(x=>x.plant===pid);
  if(available.length)table($('v214Rows'),available.map(h=>({station:h.station,mode:h.mode,load_min:h.load_min,unload_min:h.unload_min,
    total_cycle_min:p.stations.find(s=>s.id===h.station).minutes+h.load_min+h.unload_min})),['station','mode','load_min','unload_min','total_cycle_min']);
  else $('v214Rows').textContent='No reviewed load/unload policies. Legacy simulation behavior is unchanged.';
  $('v214Status').textContent=h?`Accepted ${sid} ${h.mode}: load ${h.load_min} min, unload ${h.unload_min} min. The next simulation will use this extended cycle.`:
    `No handoff policy for ${sid||'the selected plant'}. Review an assumption to opt in.`;
 }
 function setup(){
  $('v214Station').addEventListener('change',()=>{reset();refresh();});
  $('plant').addEventListener('change',()=>{reset();refresh();});
  for(const id of ['v214Mode','v214Load','v214Unload','v214Assumption'])$(id).addEventListener('input',reset);
  $('v214Preview').onclick=guard(async()=>{
   reset();const before=portableText(p),sid=$('v214Station').value;
   const reply=await api('universal/handoff-preview',{project:p,station:sid,mode:$('v214Mode').value,
    load_min:Number($('v214Load').value),unload_min:Number($('v214Unload').value),assumption:$('v214Assumption').value});
   if(before!==portableText(p)||sid!==$('v214Station').value)throw Error('Project/selection changed; preview again.');
   draft={before,station:sid,candidate:reply.candidate};$('v214Accept').disabled=false;
   $('v214Status').textContent=`PREVIEW: ${sid} ${reply.summary.mode}: ${reply.summary.production_min} + ${reply.summary.load_min} + ${reply.summary.unload_min} = ${reply.summary.effective_cycle_min} total minutes. ${reply.warning}`;
   status('v2.14 handoff review ready; not yet applied. Confirm extra minutes are not already included in nominal station time.');
  });
  $('v214Accept').onclick=guard(async()=>{
   if(!draft||draft.before!==portableText(p)||draft.station!==$('v214Station').value)throw Error('Stale handoff review. Preview again.');
   const next=await api('universal/handoff-apply',{project:p,candidate:draft.candidate});
   if(draft.before!==portableText(p))throw Error('Project changed while applying.');
   const pid=$('plant').value,sid=draft.station;restore(next);$('plant').value=pid;
   reset();refresh();status(`v2.14 ${sid} handoff activated. Rerun simulation; compare throughput, job events and ledger.`);
  });
  $('v214Remove').onclick=guard(async()=>{
   const before=portableText(p),sid=$('v214Station').value;
   const next=await api('universal/handoff-remove',{project:p,station:sid});
   if(before!==portableText(p))throw Error('Project changed while removing.');
   const pid=$('plant').value;restore(next);$('plant').value=pid;
   reset();refresh();status('Reviewed handoff removed. Original station cycle restored on next simulation.');
  });refresh();
 }
 function compose(project,pl,origin,active,time,boxMode,simulation){
  const objects=[],stats={loading:0,processing:0,unloading:0,waiting_for_unload:0};
  const reviewedStates=typeof Coordination216!=='undefined'?Coordination216.statesAt(simulation,time):new Map();
  if(boxMode||time===null||!active?.size)return {objects,stats};
  const stations=new Map(project.stations.map(s=>[s.id,s]));
  const assets=new Map((project.geometry?.[pl.id]?.assets||[]).map(a=>[a.id,a]));
  for(const [sid,h] of Object.entries(project.workcell_handoffs||{})){
   if(h.plant!==pl.id)continue;
   const jobs=active.get(sid)||[],st=stations.get(sid);
   if(!jobs.length||!st)continue;
   for(const job of jobs.slice(0,12)){
    const age=time-job.t;if(age<0)continue;
    const phase=reviewedStates.get(job.job)|| (age<h.load_min?'loading':age<h.load_min+st.minutes?'processing':'unloading');
    stats[phase]++;
    const asset=assets.get(project.machine_slots?.[sid]?.[job.slot]?.asset);
    const x=asset?.x??(st.x+st.width/2-pl.width/2);
    const z=asset?.z??(st.z+st.depth/2-pl.depth/2);
    const y=Math.max(1.6,asset?.params?.height||st.height||2)+.3;
    const color={loading:'#dca451',processing:'#338da3',unloading:'#846cc4',waiting_for_unload:'#e87834'}[phase];
    objects.push({origin,yaw:0,shape:'box',x,y,z,w:.55,d:.55,h:.17,color,layer:3});
    objects.push({origin,yaw:0,shape:'cylinder',x,y:y+.22,z,w:.22,d:.22,h:.25,color,layer:3});
   }
  }return {objects,stats};
 }
 return Object.freeze({setup,refresh,compose});
})();
