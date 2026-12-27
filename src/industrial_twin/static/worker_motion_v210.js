/* v2.10: worker-motion visualization gated by DES job start and named worker ID.
 * A route and apparent visual walking duration are USER-AUTHORED. This adds no
 * new staffing time, safety validation, task routing, or fatigue modeling.
 */
const WorkerMotion210=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 const add=(objects,origin,yaw,shape,x,z,base,w,d,h,color,rot=null)=>objects.push({origin,yaw,shape,x,y:base+h/2,z,w,d,h,color,rot,layer:2});
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 function moving(project,worker,station,job,time){
  const binding=project.worker_walk_visuals?.[worker];
  return !!(binding&&binding.station===station&&binding.plant===job?.plant
    &&job?.worker_ids?.includes(worker)&&time!==null&&time>=job.t&&time<job.t+binding.duration_min);
 }
 function pointAlong(path,f){const legs=path.slice(1).map((b,i)=>Math.hypot(b[0]-path[i][0],b[1]-path[i][1]));const sum=legs.reduce((a,b)=>a+b,0);
  let left=clamp(f,0,1)*sum;if(!sum)return path[0];for(let i=0;i<legs.length;i++){
   if(left<=legs[i]||i===legs.length-1){const k=legs[i]?left/legs[i]:0;return [path[i][0]+(path[i+1][0]-path[i][0])*k,path[i][1]+(path[i+1][1]-path[i][1])*k];}left-=legs[i];}
  return path.at(-1);
 }
 function drawWalker(objects,base,yaw,phase,shirt,hat){
  const swing=Math.sin(phase),step=swing*.19,arm=swing*.22;
  add(objects,base,yaw,'cylinder',0,0,.92,.30,.27,.62,shirt);
  add(objects,base,yaw,'sphere',0,0,1.45,.25,.25,.24,'#e5c0a2');
  add(objects,base,yaw,'box',0,.05,1.61,.30,.30,.08,hat);
  add(objects,base,yaw,'box',-.23, arm,.96,.11,.13,.46,shirt,[-swing*.35,0,0]);
  add(objects,base,yaw,'box', .23,-arm,.96,.11,.13,.46,shirt,[swing*.35,0,0]);
  add(objects,base,yaw,'box',-.10, step,.28,.12,.14,.56,'#314b5b',[-swing*.45,0,0]);
  add(objects,base,yaw,'box', .10,-step,.28,.12,.14,.56,'#314b5b',[swing*.45,0,0]);
 }
 function compose(project,plant,origin,active,time,box,showcase=false,seconds=0){const objects=[],stats={walkers:0,visualRoutes:0,ignored:0};
  if(box)return {objects,stats};
  const paths=new Map((project.layout_paths||[]).filter(q=>q.plant===plant.id&&q.kind==='pedestrian').map(p=>[p.id,p]));
  if(time===null){
   if(!showcase||!paths.size)return {objects,stats};
   const pedList=[...paths.values()],roster=project.worker_rosters?.[plant.id]||[];
   pedList.forEach((path,idx)=>{
    const wkr=roster[idx];const isInsp=wkr?.role==='inspector';
    const cycle=(((seconds*.11+idx*.29)%2)+2)%2,f=cycle<=1?cycle:2-cycle,dir=cycle<=1?1:-1;
    const q=pointAlong(path.waypoints,f),a=pointAlong(path.waypoints,clamp(f-.01*dir,0,1)),c=pointAlong(path.waypoints,clamp(f+.01*dir,0,1));
    const yaw=Math.atan2(a[0]-c[0],c[1]-a[1]),base=[origin[0]+q[0],origin[1]+q[1]];
    drawWalker(objects,base,yaw,seconds*4.5+idx*1.7,isInsp?'#4ca2b5':'#f3ad48',isInsp?'#e5eef0':'#d9c05c');
    stats.walkers++;stats.visualRoutes++;
   });
   return {objects,stats};
  }
  if(!project.worker_walk_visuals)return {objects,stats};
  for(const [wid,binding] of Object.entries(project.worker_walk_visuals)){
   if(binding.plant!==plant.id)continue;
   const path=paths.get(binding.path_id);if(!path){stats.ignored++;continue;}
   const jobs=(active.get(binding.station)||[]).filter(j=>j.worker_ids?.includes(wid)&&time>=j.t&&time<j.t+binding.duration_min);
   if(!jobs.length)continue;const job=jobs[0],f=clamp((time-job.t)/binding.duration_min,0,1),q=pointAlong(path.waypoints,f),
   a=pointAlong(path.waypoints,Math.max(0,f-.001)),c=pointAlong(path.waypoints,Math.min(1,f+.001)),
   yaw=Math.atan2(a[0]-c[0],c[1]-a[1]),base=[origin[0]+q[0],origin[1]+q[1]];
   drawWalker(objects,base,yaw,f*path.waypoints.length*14,'#f3ad48','#d9c05c');
   stats.walkers++;stats.visualRoutes++;
  }
  return {objects,stats};
 }
 function refresh(){if(!$('walk210Worker')||!p)return;
  const pid=$('plant').value,wsel=$('walk210Worker'),ss=$('walk210Station'),rs=$('walk210Path');
  const workers=p.worker_rosters?.[pid]||[],old=wsel.value,oldStation=ss.value,oldPath=rs.value;
  wsel.replaceChildren(new Option('Select named worker…',''));
  for(const w of workers)wsel.append(new Option(w.id+' · '+w.role,w.id));
  if(workers.some(w=>w.id===old))wsel.value=old;
  const stations=p.stations.filter(s=>s.plant===pid);ss.replaceChildren(new Option('Select operation…',''));
  for(const s of stations)ss.append(new Option(s.id+' · '+s.name,s.id));
  if(stations.some(s=>s.id===oldStation))ss.value=oldStation;
  rs.replaceChildren(new Option('Select reviewed pedestrian corridor…',''));
  for(const r of p.layout_paths||[])if(r.plant===pid&&r.kind==='pedestrian')rs.append(new Option(r.id,r.id));
  if([...rs.options].some(q=>q.value===oldPath))rs.value=oldPath;
  const rows=Object.entries(p.worker_walk_visuals||{}).filter(([id,r])=>r.plant===pid)
     .map(([id,r])=>({worker:id,station:r.station,path:r.path_id,visual_minutes:r.duration_min,status:'user-authored visual only'}));
  table($('walk210Rows'),rows,['worker','station','path','visual_minutes','status']);
 }
 function setup(){
  $('walk210Bind').onclick=guard(async()=>{
   const pid=$('plant').value,wid=$('walk210Worker').value,station=$('walk210Station').value,path_id=$('walk210Path').value,duration_min=Number($('walk210Duration').value);
   if(!wid||!station||!path_id||!Number.isFinite(duration_min))throw Error('Choose named worker, operation, reviewed pedestrian corridor and duration.');
   const q=clone(p);q.worker_walk_visuals={...(q.worker_walk_visuals||{}),[wid]:{plant:pid,station,path_id,duration_min}};
   await api('universal/validate',{project:q});
   if(!confirm(`Attach ${wid} to ${path_id} during recorded ${station} jobs as an illustrative within-job walk? This does not add travel time or change production.`))return;
   restore(q);$('plant').value=pid;refresh();status('Recorded-assignment-linked visual walking enabled; scheduling and physical safety remain unchanged.');});
  $('walk210Unbind').onclick=guard(()=>{const wid=$('walk210Worker').value;if(!wid||!p.worker_walk_visuals?.[wid])throw Error('Select a worker with a saved motion binding.');
   if(!confirm('Remove visual route for '+wid+'?'))return;const pid=$('plant').value,q=clone(p);delete q.worker_walk_visuals[wid];if(!Object.keys(q.worker_walk_visuals).length)delete q.worker_walk_visuals;
   restore(q);$('plant').value=pid;refresh();status('Removed visual walk for '+wid);});
  refresh();
 }
 return Object.freeze({compose,moving,refresh,setup,pointAlong});
})();
