/* v2.12 user-authored shared resource crossings (not safety validated). */
const MixedCrossings212=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 function refresh(){if(!p||!$('v212CrossingRows'))return;
  const pid=$('plant').value,rows=p.mixed_crossings?.[pid]||[];
  $('v212CrossingRows').value=rows.map(r=>[r.id,r.pedestrian_path,r.vehicle_path,r.headway_min,...r.marker].join(', ')).join('\n');
  $('v212CrossingClear').disabled=!rows.length;
  $('v212CrossingStatus').textContent=`${pid}: ${rows.length} reviewed crossing definition(s). ${rows.length?'Worker and vehicle wait times now affect DES scheduling when crossing paths are used.':'Disabled: v2.11 behavior retained.'}`;
 }
 async function commit(q,message){await api('universal/validate',{project:q});
  const pid=$('plant').value;q.detail_playback=true;restore(q);$('plant').value=pid;refresh();status(message);
 }
 function setup(){
  $('v212CrossingSave').onclick=guard(async()=>{
   const pid=$('plant').value,rows=[],ids=new Set();
   const lines=$('v212CrossingRows').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
   if(!lines.length)throw Error('Enter at least one pedestrian–vehicle crossing');
   for(const line of lines){const cells=line.split(',').map(s=>s.trim());
    if(cells.length!==6||cells.slice(0,3).some(s=>!s)||cells.slice(3).some(s=>!s))throw Error('Use: ID, pedestrian path, vehicle path, headway, X, Z');
    const [id,pedestrian_path,vehicle_path]=cells;
    if(ids.has(id))throw Error('Duplicate crossing ID: '+id);ids.add(id);
    if(cells.slice(3).some(s=>!Number.isFinite(Number(s))))throw Error('Crossing headway and X/Z must be finite numbers');
    rows.push({id,pedestrian_path,vehicle_path,headway_min:Number(cells[3]),marker:[Number(cells[4]),Number(cells[5])]});
   }
   const q=clone(p);q.mixed_crossings??={};q.mixed_crossings[pid]=rows;
   await commit(q,'v2.12 shared crossing reservations enabled. Run simulation to inspect waiting and capacity effects.');
  });
  $('v212CrossingClear').onclick=guard(async()=>{
   const pid=$('plant').value,q=clone(p);delete q.mixed_crossings?.[pid];
   if(q.mixed_crossings&&!Object.keys(q.mixed_crossings).length)delete q.mixed_crossings;
   await commit(q,'v2.12 crossing reservations removed. Previous operational routing behavior restored.');
  });refresh();
 }
 function compose(project,pl,origin,time,report,box){const objects=[],stats={crossings:0,pedestrian_occupied:0,vehicle_occupied:0};
  if(box)return {objects,stats};
  const rows=project.mixed_crossings?.[pl.id]||[];if(!rows.length)return {objects,stats};
  const events=report?.events||[];
  // Compute active occupancy from recorded event intervals; no inferred future events.
  const active=new Map();
  if(time!==null&&report){for(const ev of events){if(ev.plant!==pl.id||ev.t>time||ev.until<=time)continue;
    if(ev.kind==='pedestrian_crossing_reserved')active.set(ev.crossing_id,'pedestrian');
    if(ev.kind==='traffic_reserved')for(const key of ev.resources||[]){
      const prefix=`mixed:${pl.id}:`;if(key.startsWith(prefix))active.set(key.slice(prefix.length),'vehicle');
    }
   }}
  for(const c of rows){stats.crossings++;
   const state=active.get(c.id),color=state==='vehicle'?'#d68c38':state==='pedestrian'?'#3f9fbc':'#7e8896';
   if(state==='vehicle')stats.vehicle_occupied++;if(state==='pedestrian')stats.pedestrian_occupied++;
   const anchor=[origin[0]+c.marker[0],origin[1]+c.marker[1]];
   objects.push({origin:anchor,yaw:0,shape:'box',x:0,y:.035,z:0,w:1.25,d:1.25,h:.05,color,layer:1});
   objects.push({origin:anchor,yaw:0,shape:'box',x:0,y:.12,z:0,w:.22,d:.22,h:.15,color:'#f4f1d8',layer:2});
  }
  return {objects,stats};
 }
 return Object.freeze({refresh,setup,compose});
})();
