/* ForgeTwin v2.10 — reviewed layout assumptions, advisory routes, 2D/3D overlay.
 * The module is not a worker/vehicle simulator, legal clearance checker, or
 * machine/robot safety model. Drafts have to be explicitly accepted and exported.
 */
const LayoutReview210=(()=>{
 'use strict';
 const DEF={pedestrian_m:.9,vehicle_m:2.4,service_m:1,wall_m:.6,zones:{}};
 const read=x=>JSON.parse(JSON.stringify(x));
 let draft=null,preview=null,routeDraft=null,reviewKey=null,pick=null;
 const num=id=>Number(document.getElementById(id).value);
 const elem=id=>document.getElementById(id);
 const ids=['layout210Ped','layout210Veh','layout210Service','layout210Wall'];
 function saved(pid){return read(p.layout_policies?.[pid]||DEF);}
 function clear(message='Change detected. Preview the current layout again.'){
   preview=null;routeDraft=null;reviewKey=null;
   elem('layout210Apply').disabled=true;elem('layout210RouteApply').disabled=true;
   if(elem('layout210Status'))elem('layout210Status').textContent=message;
 }
 function reset(){draft=null;pick=null;clear('Set assumptions, preview the layout, then explicitly accept.');}
 function refresh(){if(!elem('layout210Asset')||!p)return;
  const pid=elem('plant').value;
  if(!p.plants.some(x=>x.id===pid)){elem('layout210Asset').replaceChildren();return;}
  draft=saved(pid);
  for(const [k,v] of [['layout210Ped','pedestrian_m'],['layout210Veh','vehicle_m'],['layout210Service','service_m'],['layout210Wall','wall_m']])elem(k).value=draft[v];
  const assets=p.geometry?.[pid]?.assets||[],sel=elem('layout210Asset'),old=sel.value;
  sel.replaceChildren(new Option('Select a placed machine…',''));
  for(const a of assets){if(['roof_panel','aisle_marker','camera','rfid','wall','fence','forklift'].includes(a.type))continue;sel.append(new Option(a.name+' ['+a.id+']',a.id));}
  if(assets.some(a=>a.id===old))sel.value=old;
  const paths=elem('layout210Existing'),oldPath=paths.value;
  paths.replaceChildren(new Option('Select saved corridor…',''));
  for(const r of p.layout_paths||[])if(r.plant===pid)paths.append(new Option(r.id+' · '+r.kind,r.id));
  if([...paths.options].some(o=>o.value===oldPath))paths.value=oldPath;
  renderZones();clear('Selected hall changed or project refreshed. Preview before accepting.');
 }
 function renderZones(){
  const root=elem('layout210Zones');root.replaceChildren();
  for(const [aid,row] of Object.entries(draft?.zones||{})){
   const item=document.createElement('p');item.textContent=`${aid}: ${row.side} / ${row.depth_m.toFixed(2)} m`;
   root.append(item);
  }
  if(!root.childElementCount)root.textContent='No service-side rectangles declared for this plant.';
 }
 function getPolicy(){const q=read(draft||saved(elem('plant').value));
  q.pedestrian_m=num('layout210Ped');q.vehicle_m=num('layout210Veh');
  q.service_m=num('layout210Service');q.wall_m=num('layout210Wall');return q;
 }
 function previewPolicy(){return {plant:elem('plant').value,policy:getPolicy(),project:p};}
 function drawRows(res){
  elem('layout210Summary').textContent=`${res.plant_name} · ${res.boxes_checked} equipment envelopes · ${res.score.conflicts} conflicts · ${res.score.review} review items · ${res.score.info} vehicle-gap advisories. ${res.zones.length} service areas declared. ${res.paths.filter(x=>x.stale).length} stale corridors. ${res.truncated?'Showing first 400 advisories. ':''}${res.limits}`;
  table(elem('layout210Rows'),res.advisories.slice(0,120),['severity','kind','first','second','actual_m','assumption_m','advisory']);
  if(res.advisories.length>120){const note=document.createElement('p');note.textContent=`Showing 120 of ${res.advisories.length} issues; export report for full review.`;elem('layout210Rows').prepend(note);}
 }
 function readRouteInputs(){return {plant:elem('plant').value,kind:elem('layout210Kind').value,
  start:[num('layout210X1'),num('layout210Z1')],end:[num('layout210X2'),num('layout210Z2')],
  width_m:num('layout210Width'),grid_m:num('layout210Grid'),project:p};}
 function routeRows(){const root=elem('layout210PathRows');root.replaceChildren();const pid=elem('plant').value;
  const paths=(p.layout_paths||[]).filter(q=>q.plant===pid);
  if(!paths.length){root.textContent='No reviewed route corridors yet.';return;}
  const rows=paths.map(q=>({id:q.id,kind:q.kind,width_m:q.width_m,waypoints:q.waypoints.length,provenance:q.source_geometry_sha256.slice(0,12)+'…',review:q.review_state}));
  table(root,rows,['id','kind','width_m','waypoints','provenance','review']);
 }
 function setup(){
  for(const id of ids)elem(id).addEventListener('input',()=>clear('Dimensions changed; rerun layout preview.'));
  for(const id of ['layout210X1','layout210Z1','layout210X2','layout210Z2','layout210Width','layout210Grid','layout210Kind','layout210RouteID'])elem(id).addEventListener('input',()=>{routeDraft=null;elem('layout210RouteApply').disabled=true;});
  elem('layout210Asset').addEventListener('change',()=>{const q=draft?.zones?.[elem('layout210Asset').value];if(q){elem('layout210Side').value=q.side;elem('layout210Depth').value=q.depth_m;}else elem('layout210Depth').value=getPolicy().service_m;});
  elem('layout210SetSide').onclick=()=>{const aid=elem('layout210Asset').value;
    if(!aid){status('Choose an equipment asset to define a service side.',true);return;}
    const depth=num('layout210Depth');if(!Number.isFinite(depth)||depth<.1||depth>8){status('Service depth must be 0.1–8 m.',true);return;}
    draft=getPolicy();draft.zones[aid]={side:elem('layout210Side').value,depth_m:depth};renderZones();clear('Service-side draft changed; preview again.');};
  elem('layout210RemoveSide').onclick=()=>{const aid=elem('layout210Asset').value;
    draft=getPolicy();delete draft.zones[aid];renderZones();clear('Service-side draft changed; preview again.');};
  elem('layout210Preview').onclick=guard(async()=>{
    const key=portableText(p),req=previewPolicy();const result=await api('universal/layout-v210-audit',req);
    if(portableText(p)!==key||req.plant!==elem('plant').value)throw Error('Project or selected hall changed during review');
    preview=result;reviewKey=key;drawRows(result);elem('layout210Apply').disabled=false;
    elem('layout210Status').textContent='Draft review generated; inspect warnings before accepting. This preview has not changed production or the saved layout.';
    queueDraw();});
  elem('layout210Apply').onclick=guard(async()=>{
    if(!preview||reviewKey!==portableText(p)||preview.plant!==elem('plant').value)throw Error('Preview expired; preview again.');
    if(!confirm('Save your explicitly reviewed layout assumptions and service sides to the portable project? They are advisory, not legal clearances. Export your project to retain a backup.'))return;
    const q=clone(p);q.layout_policies={...(q.layout_policies||{}),[preview.plant]:preview.policy};
    await api('universal/validate',{project:q});if(reviewKey!==portableText(p))throw Error('Project changed; preview again.');
    const pid=preview.plant;restore(q);elem('plant').value=pid;refresh();status('Reviewed layout assumptions saved locally. Export project for a portable copy. Simulation behavior is unchanged.');});
  elem('layout210RoutePreview').onclick=guard(async()=>{
    const key=portableText(p),req=readRouteInputs(),res=await api('universal/layout-v210-route',req);
    if(key!==portableText(p)||req.plant!==elem('plant').value)throw Error('Project changed; preview route again.');
    routeDraft={...res,reviewKey:key};elem('layout210RouteApply').disabled=false;
    elem('layout210RouteStatus').textContent=`Draft ${res.kind}: ${res.distance_m.toFixed(2)} m, ${res.waypoints.length} waypoints, requested full width ${res.width_m} m. ${res.limits} ${res.policy}`;
    queueDraw();});
  elem('layout210RouteApply').onclick=guard(async()=>{
    if(!routeDraft||routeDraft.reviewKey!==portableText(p)||routeDraft.plant!==elem('plant').value)throw Error('Route preview expired');
    const id=elem('layout210RouteID').value.trim();if(!/^[A-Za-z0-9_.-]{1,64}$/.test(id))throw Error('Route ID needs 1–64 letters/numbers/._-');
    if((p.layout_paths||[]).some(x=>x.id===id))throw Error('Route ID already exists. Remove it before replacing.');
    const {plant,kind,waypoints,width_m,grid_m,source_geometry_sha256}=routeDraft;
    if(!confirm(`Save ${kind} corridor ${id} (${waypoints.length} waypoints) as user-reviewed planning evidence only? This does NOT reserve or dispatch a vehicle.`))return;
    const q=clone(p);q.layout_paths=[...(q.layout_paths||[]),{id,plant,kind,waypoints,width_m,grid_m,source_geometry_sha256,review_state:'user_reviewed_layout_only'}];
    await api('universal/validate',{project:q});if(routeDraft.reviewKey!==portableText(p))throw Error('Project changed; route preview again.');
    restore(q);elem('plant').value=plant;refresh();routeRows();status(`Reviewed planning route ${id} saved; not an operational worker/vehicle trajectory.`);});
  elem('layout210RemoveRoute').onclick=guard(()=>{const id=elem('layout210Existing').value;if(!id)throw Error('Select saved route to remove');
    if(!confirm('Delete route '+id+' from project and any dependent worker visual-motion binding? Export a backup if needed.'))return;
    const pid=elem('plant').value,q=clone(p);q.layout_paths=q.layout_paths.filter(x=>x.id!==id);
    const linked=Object.keys(q.worker_walk_visuals||{}).filter(w=>q.worker_walk_visuals[w].path_id===id);for(const w of linked)delete q.worker_walk_visuals[w];
    if(q.worker_walk_visuals&&!Object.keys(q.worker_walk_visuals).length)delete q.worker_walk_visuals;
    restore(q);elem('plant').value=pid;refresh();routeRows();if(typeof WorkerMotion210!=='undefined')WorkerMotion210.refresh();status('Removed reviewed planning corridor '+id+(linked.length?' and '+linked.length+' dependent worker visual bindings':'') );});
  elem('layout210Show').onchange=()=>queueDraw();
  elem('layout210PickStart').onclick=()=>{pick='start';elem('planMode').click();elem('layout210RouteStatus').textContent='Click a free point in the 2D floor plan to select route START (hall-centred metres).';};
  elem('layout210PickEnd').onclick=()=>{pick='end';elem('planMode').click();elem('layout210RouteStatus').textContent='Click a free point in the 2D floor plan to select route END (hall-centred metres).';};
  elem('layout210ExportAudit').onclick=guard(()=>{if(!preview)throw Error('Run layout preview before export');download(preview,'forgetwin-layout-audit-v210.json');});
  refresh();routeRows();
 }
 function clickPoint(plant,x,z){if(!pick)return false;const q=pick==='start'?['layout210X1','layout210Z1']:['layout210X2','layout210Z2'];
  elem(q[0]).value=x.toFixed(2);elem(q[1]).value=z.toFixed(2);elem('layout210RouteStatus').textContent=`${pick} at (${x.toFixed(2)}, ${z.toFixed(2)}) m selected. Preview route to check static equipment obstacles.`;
  pick=null;routeDraft=null;elem('layout210RouteApply').disabled=true;return true;}
 function assetBounds(a){let w,d;if(a.params?.width&&a.params?.depth){w=a.params.width;d=a.params.depth;}
  else if(typeof planDims==='function'){[w,d]=planDims(a);}else [w,d]=[2,2];
  const t=a.yaw*Math.PI/180,c=Math.abs(Math.cos(t)),s=Math.abs(Math.sin(t));
  return {x:a.x-(c*w+s*d)/2,z:a.z-(s*w+c*d)/2,width:c*w+s*d,depth:s*w+c*d};}
 function serviceZones(project,pl){const zones=project.layout_policies?.[pl.id]?.zones||{},assets=new Map((project.geometry?.[pl.id]?.assets||[]).map(a=>[a.id,a]));
  return Object.entries(zones).flatMap(([id,v])=>{const a=assets.get(id);if(!a)return [];const b=assetBounds(a),depth=v.depth_m;
   const r=v.side==='north'?{x:b.x,z:b.z-depth,width:b.width,depth}:v.side==='south'?{x:b.x,z:b.z+b.depth,width:b.width,depth}:v.side==='west'?{x:b.x-depth,z:b.z,width:depth,depth:b.depth}:{x:b.x+b.width,z:b.z,width:depth,depth:b.depth};return [r];});}
 function collect(project,pl){const paths=(project.layout_paths||[]).filter(r=>r.plant===pl.id);
  // User-reviewed imported routes are render-only. Transient preview is separate.
  if(routeDraft?.plant===pl.id)paths.push(routeDraft);
  return {zones:serviceZones(project,pl),paths};}
 function compose(project,pl,origin,visible=true){const objects=[],stats={serviceZones:0,corridors:0};
  if(!visible)return {objects,stats};const src=collect(project,pl),add=(x,z,y,w,d,h,yaw,color)=>objects.push({origin,yaw,shape:'box',x,y:y+h/2,z,w,d,h,color,layer:1});
  for(const z of src.zones.slice(0,100)){if(z.width<=0||z.depth<=0)continue;
   add(z.x+z.width/2,z.z+z.depth/2,.04,z.width,z.depth,.025,0,'#55b8bc');stats.serviceZones++;}
  for(const route of src.paths.slice(0,30)){let segments=0;for(let i=1;i<route.waypoints.length&&segments<100;i++){
    const a=route.waypoints[i-1],b=route.waypoints[i],dx=b[0]-a[0],dz=b[1]-a[1],length=Math.hypot(dx,dz);if(length<1e-4)continue;
    const color=route.review_state==='candidate_only'?'#e5af61':route.kind==='pedestrian'?'#42a89e':'#599bc1';
    const elev=route.kind==='pedestrian'?.075:.06;
    add((a[0]+b[0])/2,(a[1]+b[1])/2,elev,length,Math.min(route.width_m,5),.022,Math.atan2(dz,dx),color);segments++;}
   stats.corridors++;}
  return {objects,stats};
 }
 function draw2D(g,pl,projection,project){if(!elem('layout210Show')?.checked)return;const {s,pt}=projection,src=collect(project,pl);
  for(const z of src.zones){const [x,y]=pt(z.x,z.z);g.fillStyle='rgba(23,153,170,.24)';g.strokeStyle='#148d98';g.lineWidth=1.5;g.fillRect(x,y,z.width*s,z.depth*s);g.strokeRect(x,y,z.width*s,z.depth*s);}
  for(const path of src.paths){g.beginPath();g.lineCap='round';g.lineJoin='round';g.strokeStyle=path.review_state==='candidate_only'?'#c07b16':'#1975af';g.lineWidth=Math.max(2,path.width_m*s);path.waypoints.forEach((q,i)=>{const point=pt(q[0],q[1]);if(i)g.lineTo(...point);else g.moveTo(...point);});g.globalAlpha=.38;g.stroke();g.globalAlpha=1;}
 }
 return Object.freeze({setup,refresh,reset,clickPoint,compose,draw2D,routeRows});
})();
