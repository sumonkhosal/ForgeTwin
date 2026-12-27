/* ForgeTwin v2.15 reviewed points + DES-only shared LOAD reservation. NOT safety motion. */
const SpatialHandoffs215=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 let draft=null;
 const reset=()=>{draft=null;$('v215Accept').disabled=true;};
 function refresh(){if(!p||!$('v215Station'))return;
  const pid=$('plant').value,old=$('v215Station').value;
  const ss=p.stations.filter(s=>s.plant===pid&&p.workcell_handoffs?.[s.id]);
  $('v215Station').replaceChildren(...ss.map(s=>new Option(`${s.id} · ${s.name}`,s.id)));
  if(ss.some(s=>s.id===old))$('v215Station').value=old;
  const sid=$('v215Station').value, st=ss.find(s=>s.id===sid),pl=p.plants.find(x=>x.id===pid);
  const rec=p.workcell_ports?.[sid];$('v215Remove').disabled=!rec;
  $('v215Preview').disabled=!st;
  if(st){const x=+(st.x+st.width/2-pl.width/2).toFixed(2),z=+(st.z+st.depth/2-pl.depth/2).toFixed(2);
   $('v215PickX').value=rec?.pickup_xy[0]??x;$('v215PickZ').value=rec?.pickup_xy[1]??z;
   $('v215DropX').value=rec?.dropoff_xy[0]??x;$('v215DropZ').value=rec?.dropoff_xy[1]??z;
   $('v215Group').value=rec?.shared_staging_id||`${pid}-staging`;
   $('v215Assumption').value=rec?.assumption||'Declared pickup/dropoff staging positions; not measured or safety verified.';
  }
  const rows=Object.values(p.workcell_ports||{}).filter(r=>r.plant===pid);
  if(rows.length)table($('v215Rows'),rows.map(r=>({station:r.station,staging:r.shared_staging_id,pickup:r.pickup_xy.join(', '),dropoff:r.dropoff_xy.join(', ')})),['station','staging','pickup','dropoff']);
  else $('v215Rows').textContent='No spatial staging policies in this plant. v2.14 behavior is unchanged.';
  $('v215Status').textContent=rec?`Accepted ${sid}: ${rec.shared_staging_id}. Shared loading windows serialize when jobs are scheduled.`:'Review an existing v2.14 handoff to enable a shared loading position.';
 }
 function setup(){
  $('v215Station').addEventListener('change',()=>{reset();refresh();});
  $('plant').addEventListener('change',()=>{reset();refresh();});
  for(const id of ['v215PickX','v215PickZ','v215DropX','v215DropZ','v215Group','v215Assumption'])$(id).addEventListener('input',reset);
  $('v215Preview').onclick=guard(async()=>{
   reset();const before=portableText(p),sid=$('v215Station').value;
   const reply=await api('universal/spatial-handoff-preview',{project:p,station:sid,
    pickup_xy:[Number($('v215PickX').value),Number($('v215PickZ').value)],
    dropoff_xy:[Number($('v215DropX').value),Number($('v215DropZ').value)],
    shared_staging_id:$('v215Group').value,assumption:$('v215Assumption').value});
   if(before!==portableText(p)||sid!==$('v215Station').value)throw Error('Project changed; preview again.');
   draft={before,station:sid,candidate:reply.candidate};$('v215Accept').disabled=false;
   $('v215Status').textContent=`PREVIEW: ${sid} shares staging '${reply.summary.shared_staging_id}' for ${reply.summary.load_reservation_min} min per start. ${reply.warning}`;
  });
  $('v215Accept').onclick=guard(async()=>{
   if(!draft||draft.before!==portableText(p)||draft.station!==$('v215Station').value)throw Error('Preview is stale. Review again.');
   const next=await api('universal/spatial-handoff-apply',{project:p,candidate:draft.candidate});
   if(draft.before!==portableText(p))throw Error('Project modified during review.');
   const pid=$('plant').value;restore(next);$('plant').value=pid;reset();refresh();status('v2.15 shared loading staging activated. Re-run simulation to inspect spatial_pickup_claim events, staging_busy idle minutes and delivery impact.');
  });
  $('v215Remove').onclick=guard(async()=>{
   const before=portableText(p),sid=$('v215Station').value,pid=$('plant').value;
   const next=await api('universal/spatial-handoff-remove',{project:p,station:sid});
   if(before!==portableText(p))throw Error('Project modified during removal.');
   restore(next);$('plant').value=pid;reset();refresh();status('Spatial staging removed. Reviewed v2.14 handoff timing remains in force.');
  });refresh();
 }
 function compose(project,pl,origin,active,time,boxMode){
  const objects=[];let markers=0,claimed=0;
  if(boxMode)return {objects,stats:{markers,claimed}};
  for(const [sid,port] of Object.entries(project.workcell_ports||{})){
   if(port.plant!==pl.id)continue;
   const h=project.workcell_handoffs?.[sid],jobs=active?.get(sid)||[];
   const loading=Boolean(h&&time!==null&&jobs.some(job=>time>=job.t&&time<job.t+h.load_min));
   const base=[origin[0],origin[1]];
   for(const [kind,xy,color] of [['pickup',port.pickup_xy,loading?'#f8b23c':'#52c5a1'],['dropoff',port.dropoff_xy,'#5c86f2']]){
    objects.push({origin:base,yaw:0,shape:'cylinder',x:xy[0],y:.16,z:xy[1],w:.60,d:.60,h:.20,color,layer:2});
    objects.push({origin:base,yaw:0,shape:'box',x:xy[0],y:.42,z:xy[1],w:.13,d:.13,h:.32,color,layer:2});
    markers++;if(kind==='pickup'&&loading)claimed++;
   }
  }
  return {objects,stats:{markers,claimed}};
 }
 return Object.freeze({setup,refresh,compose});
})();
