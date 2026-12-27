/* ForgeTwin v2.07 — Living Factory presentation prototype.
 * This module NEVER writes to the manufacturing project, predicts labor allocation,
 * or changes recorded job/transport events. Human poses, carts and conveyor deck
 * are illustrative. The source events and operations remain authoritative.
 */
const LivingFactory = (() => {
 'use strict';
 const transportAssets=new Set(['wall','roof_panel','column','fence','aisle_marker','loading_dock']);
 const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
 const dims=a=>[Math.max(.2,Number(a?.params?.width||a?.width||2)),Math.max(.2,Number(a?.params?.depth||a?.depth||2))];
 const mapPlant=(p,pl)=>new Map((p.geometry?.[pl.id]?.assets||[]).map(a=>[a.id,a]));
 function machineSlots(p,pl){const assets=mapPlant(p,pl),out=[];for(const st of p.stations.filter(q=>q.plant===pl.id)){
   const slots=p.machine_slots?.[st.id]||[];
   for(let i=0;i<st.positions;i++){
    const a=assets.get(slots[i]?.asset)||(i===0?assets.get(p.geometry?.[pl.id]?.bindings?.[st.id]):null);
    if(a)out.push({station:st,slot:i,asset:a});
   }
  }return out;}
 function workloads(p,pl,snap,active,time){return machineSlots(p,pl).map(row=>{
  const running=time===null?!!snap?.busy_slots?.[row.station.id]?.includes(row.slot):!!active.get(row.station.id)?.some(job=>job.slot===row.slot);
  const job=running&&time!==null?active.get(row.station.id)?.find(job=>job.slot===row.slot):null;
  const progress=job?clamp((time-job.t)/Math.max(.0001,job.end_t-job.t),0,1):0;
  return {...row,running,progress,job};
 });}
 function add(objects,origin,yaw,shape,x,z,base,w,d,h,color,rot=null){if(w<=0||d<=0||h<=0)return;objects.push({origin,yaw,shape,x,y:base+h/2,z,w,d,h,color,rot,layer:2});}
 function operator(objects,origin,x,z,busy,time,phase,index,inspector=false,moveAxis=[1,0]){
  const active=(busy&&time!==null);
  const t=active?time*.22+index*1.3:0;
  // Combine station-side pacing along clear apron with active dual-arm work motion.
  const patrol=active?.55*Math.sin(t*.45):0;
  const walkSpeed=active?Math.cos(t*.45):0;
  const stepPhase=t*2.6;
  const legStride=active?Math.sin(stepPhase)*Math.min(1,Math.abs(walkSpeed)*2+.25)*.16:0;
  const workPulse=active?Math.max(0,Math.cos(t*1.4)):0;
  const px=x+patrol*moveAxis[0],pz=z+patrol*moveAxis[1];
  const anchor=[origin[0]+px,origin[1]+pz];
  const yaw=phase;const pants='#334c5b',shirt=inspector?'#528b9c':busy?'#e3a83e':'#688999';
  add(objects,anchor,yaw,'cylinder',0,0,.92,.35,.27,.59,shirt);
  add(objects,anchor,yaw,'sphere',0,0,1.45,.25,.25,.25,'#e9c3a1');
  add(objects,anchor,yaw,'box',-.10, legStride,.28,.12,.14,.56,pants,[-legStride*2.1,0,0]);
  add(objects,anchor,yaw,'box', .10,-legStride,.28,.12,.14,.56,pants,[legStride*2.1,0,0]);
  const armReach=active?(.16+.14*workPulse):0;
  add(objects,anchor,yaw,'box',-.27, armReach,.94,.10,.12,.48,shirt,[-armReach*2.2,0,0]);
  add(objects,anchor,yaw,'box', .27, armReach,.94,.10,.12,.48,shirt,[-armReach*1.8,0,0]);
  if(active)add(objects,anchor,yaw,'box',0,armReach+.22,1.04,.22,.16,.13,inspector?'#9edbc6':'#ecc36d');
  add(objects,anchor,yaw,'box',0,.05,1.61,.29,.32,.08,inspector?'#e5eef0':'#d8c04d');
 }
 function cart(objects,origin,x,z,yaw,load=false,matId=null,project=null,detail=true){
   const o=[origin[0]+x,origin[1]+z],frame='#526b7c';
   add(objects,o,yaw,'box',0,0,.28,1.22,.70,.16,frame);
   for(const sx of [-.45,.45])for(const sz of [-.30,.30])add(objects,o,yaw,'cylinderLow',sx,sz,.12,.16,.16,.18,'#293d46');
   add(objects,o,yaw,'box',-.50,0,.80,.10,.70,.92,'#7e9bab');
   const emitted=project&&matId&&typeof ProductVisuals303!=='undefined'&&ProductVisuals303.emit(objects,[o[0]+Math.cos(yaw)*.18,o[1]+Math.sin(yaw)*.18],yaw,.36,matId,project,{span:.64,detail});
   if(!emitted)add(objects,o,yaw,'box',.20,0,.48,.64,.50,.42,load?'#c8a879':'#b4c2c6');
   add(objects,o,yaw,'box',-.17,-.27,.98,.16,.09,.14,'#e0b54b');
 }
 function freeSideSpot(a,assetsMap,pl,preferX=0,offsetDist=.82){
  const [w,d]=dims(a),all=[...assetsMap.values()];
  const cands=[
   [a.x+preferX,a.z+d/2+offsetDist,Math.PI,[1,0]],
   [a.x+preferX,a.z-d/2-offsetDist,0,[1,0]],
   [a.x-w/2-offsetDist,a.z+preferX,-Math.PI/2,[0,1]],
   [a.x+w/2+offsetDist,a.z+preferX,Math.PI/2,[0,1]],
  ];
  for(const [cx,cz,yaw,axis] of cands){
   if(Math.abs(cx)>pl.width/2-.9||Math.abs(cz)>pl.depth/2-.9)continue;
   const hit=all.some(b=>{
    if(b.id===a.id||b.type==='roof_panel')return false;
    const [bw,bd]=dims(b);
    return Math.abs(cx-b.x)<bw/2+.55 && Math.abs(cz-b.z)<bd/2+.55;
   });
   if(!hit)return {x:cx,z:cz,yaw,axis};
  }
  return {x:clamp(a.x+preferX,-pl.width/2+1,pl.width/2-1),z:clamp(a.z+d/2+offsetDist,-pl.depth/2+1,pl.depth/2-1),yaw:Math.PI,axis:[1,0]};
 }
 // v3.0.3 full-connectivity conveyors & manifold trunking across all parallel lanes and docks.
 function previewConveyors(p,pl,origin,objects,slots,overview,opts={}){
   const output=new Map(),stationSlots=new Map(),assetsMap=mapPlant(p,pl);
   const bufMat=new Map((p.buffers||[]).map(b=>[b.id,b.material]));
   for(const row of slots){
    if(!output.has(row.station.output))output.set(row.station.output,row.station);
    if(!stationSlots.has(row.station.id))stationSlots.set(row.station.id,[]);
    stationSlots.get(row.station.id).push(row.asset);
   }
   const operational=(p.conveyor_lines||[]).filter(row=>row.plant===pl.id);
   const links=new Set(),allLegs=[];let count=0,previewLoads=0;
   const hw=pl.width/2-1.0,hd=pl.depth/2-1.0;

   function emitRoute(points,matId,hint,isFluid=false){
    const clean=[points[0]];
    for(const pt of points.slice(1)){
     const cx=clamp(pt[0],-hw,hw),cz=clamp(pt[1],-hd,hd);
     if(Math.hypot(cx-clean.at(-1)[0],cz-clean.at(-1)[1])>.20)clean.push([cx,cz]);
    }
    const legs=[];
    for(let k=1;k<clean.length;k++){
     const u=clean[k-1],v=clean[k],vx=v[0]-u[0],vz=v[1]-u[1],len=Math.hypot(vx,vz);
     if(len<.22)continue;
     legs.push({u,v,len,matId,hint,isFluid});
     const yaw=Math.atan2(vz,vx),o=[origin[0]+(u[0]+v[0])/2,origin[1]+(u[1]+v[1])/2];
     if(isFluid){
      add(objects,o,yaw,'cylinderLow',0,0,1.55,len,.22,.22,'#8da6b4');
      for(const f of [-.42,.42])if(len>1.8)add(objects,o,yaw,'box',f*len,0,0,.10,.16,1.55,'#57707e');
     }else{
      add(objects,o,yaw,'box',0,0,.55,len,.78,.16,'#4d6f7e');
      for(const z of [-.37,.37])add(objects,o,yaw,'box',0,z,.67,len,.06,.17,'#c9d6da');
      const rolls=clamp(Math.round(len/1.15),2,18);
      for(let j=0;j<rolls;j++)add(objects,o,yaw,'cylinderLow',((j+.5)/rolls-.5)*len,0,.715,.10,.60,.08,'#a9bec5');
      for(const f of [-.42,0,.42])if(len>2.2||f!==0)add(objects,o,yaw,'box',f*len,0,.22,.08,.52,.42,'#5e7583');
     }
    }
    if(legs.length)allLegs.push(legs);
    return legs.length>0;
   }

   const plantStations=p.stations.filter(q=>q.plant===pl.id);
   for(const st of plantStations)for(const buffer of Object.keys(st.inputs||{})){
    const prev=output.get(buffer);if(!prev||prev.id===st.id)continue;
    const key=prev.id+'|'+st.id;if(links.has(key))continue;links.add(key);
    const hasOp=operational.some(r=>r.source===prev.output&&(r.destination===buffer||buffer===prev.output+'-belt'));
    const saList=stationSlots.get(prev.id)||[],sbList=stationSlots.get(st.id)||[];
    if(!saList.length||!sbList.length)continue;
    const matId=bufMat.get(prev.output),isFluid=/tank|carb|blend|water|syrup/i.test(prev.kind+' '+prev.name+' '+(matId||''));

    if(saList.length===1&&sbList.length===1){
     if(hasOp)continue;
     const a=saList[0],b=sbList[0],[wa,da]=dims(a),[wb,db]=dims(b),dx=b.x-a.x,dz=b.z-a.z;
     if(Math.hypot(dx,dz)<1)continue;
     const horiz=Math.abs(dx)>=Math.abs(dz),sx=Math.sign(dx)||1,sz=Math.sign(dz)||1;
     const sPt=horiz?[a.x+sx*(wa/2+.32),a.z]:[a.x,a.z+sz*(da/2+.32)];
     const ePt=horiz?[b.x-sx*(wb/2+.32),b.z]:[b.x,b.z-sz*(db/2+.32)];
     const pts=[sPt];
     if(Math.abs(sPt[0]-ePt[0])>.5&&Math.abs(sPt[1]-ePt[1])>.5)pts.push(horiz?[ePt[0],sPt[1]]:[sPt[0],ePt[1]]);
     pts.push(ePt);
     if(emitRoute(pts,matId,prev.id,isFluid))count++;
     continue;
    }

    // Orthogonal Collector + Transfer Spine + Distributor across EVERY upstream & downstream machine bay (no lane cap).
    const maxAx=Math.max(...saList.map(a=>a.x+dims(a)[0]/2)),minBx=Math.min(...sbList.map(b=>b.x-dims(b)[0]/2));
    const minAx=Math.min(...saList.map(a=>a.x-dims(a)[0]/2)),maxBx=Math.max(...sbList.map(b=>b.x+dims(b)[0]/2));
    const forward=minBx-maxAx>1.0,backward=minAx-maxBx>1.0;
    const midX=forward?(maxAx+minBx)/2:backward?(maxBx+minAx)/2:(saList[0].x+sbList[0].x)/2;
    const dirA=forward?1:backward?-1:(midX>=saList[0].x?1:-1);
    const dirB=forward?-1:backward?1:(midX<=sbList[0].x?-1:1);
    const allZs=[...saList,...sbList].map(m=>m.z);
    const minZ=Math.min(...allZs),maxZ=Math.max(...allZs);
    let addedHere=false;
    for(let i=0;i<saList.length;i++){
     if(hasOp&&i===0&&saList.length<=1)continue;
     const a=saList[i],[wa]=dims(a),sx=a.x+dirA*(wa/2+.30);
     if(Math.abs(midX-sx)>.25&&emitRoute([[sx,a.z],[midX,a.z]],matId,prev.id,isFluid))addedHere=true;
    }
    if(maxZ-minZ>.35&&emitRoute([[midX,minZ],[midX,maxZ]],matId,prev.id,isFluid))addedHere=true;
    for(let j=0;j<sbList.length;j++){
     if(hasOp&&j===0&&sbList.length===1)continue;
     const b=sbList[j],[wb]=dims(b),ex=b.x+dirB*(wb/2+.30);
     if(Math.abs(ex-midX)>.25&&emitRoute([[midX,b.z],[ex,b.z]],matId,prev.id,isFluid))addedHere=true;
    }
    if(addedHere)count++;
   }

   // Connect Receiving Input Storage Docks -> Consumer Machine Lanes, and Terminal Machine Lanes -> Outbound Storage Docks.
   const consumedInPlant=new Set();
   for(const st of plantStations)for(const ib of Object.keys(st.inputs||{}))consumedInPlant.add(ib);
   for(const st of plantStations){
    const sList=stationSlots.get(st.id)||[];if(!sList.length)continue;
    for(const ib of Object.keys(st.inputs||{})){
     if(output.has(ib))continue;
     const dock=assetsMap.get(p.buffer_access?.[ib]?.asset);if(!dock)continue;
     const [,dd]=dims(dock),matId=bufMat.get(ib),spineZ=sList[0].z;
     const minStX=Math.min(...sList.map(a=>a.x-dims(a)[0]/2));
     const feedX=clamp(minStX-1.65,-hw,hw);
     const dStart=[dock.x,dock.z+(dock.z<spineZ?dd/2+.30:-dd/2-.30)];
     const headerZ=dock.z+(dock.z<spineZ?dd/2+1.25:-dd/2-1.25);
     if(emitRoute([dStart,[dock.x,headerZ],[feedX,headerZ],[feedX,spineZ]],matId,st.id,false))count++;
     const zs=sList.map(m=>m.z),loZ=Math.min(...zs),hiZ=Math.max(...zs);
     if(hiZ-loZ>.35)emitRoute([[feedX,loZ],[feedX,hiZ]],matId,st.id,false);
     for(const m of sList){const [mw]=dims(m);emitRoute([[feedX,m.z],[m.x-mw/2-.28,m.z]],matId,st.id,false);}
    }
    if(!consumedInPlant.has(st.output)){
     const dock=assetsMap.get(p.buffer_access?.[st.output]?.asset);if(!dock)continue;
     const [,dd]=dims(dock),matId=bufMat.get(st.output);
     const maxStX=Math.max(...sList.map(a=>a.x+dims(a)[0]/2));
     const outX=clamp(maxStX+1.65,-hw,hw),zs=sList.map(m=>m.z),loZ=Math.min(...zs),hiZ=Math.max(...zs);
     const headerZ=dock.z+(dock.z>hiZ?-dd/2-1.25:dd/2+1.25);
     const dEnd=[dock.x,dock.z+(dock.z>hiZ?-dd/2-.30:dd/2+.30)];
     for(const m of sList){const [mw]=dims(m);emitRoute([[m.x+mw/2+.28,m.z],[outX,m.z]],matId,st.id,false);}
     if(hiZ-loZ>.35)emitRoute([[outX,loZ],[outX,hiZ]],matId,st.id,false);
     if(emitRoute([[outX,sList[0].z],[outX,headerZ],[dock.x,headerZ],dEnd],matId,st.id,false))count++;
    }
   }

   if(opts.showcase){
    const pBudget={tris:overview?0:10000};
    for(let li=0;li<allLegs.length;li++){
     const legs=allLegs[li],total=legs.reduce((sum,x)=>sum+x.len,0);
     if(total<.4)continue;
     const position=((opts.seconds*.85+(count+li)*2.1)%total+total)%total;
     let remaining=position;
     for(const leg of legs){if(remaining>leg.len){remaining-=leg.len;continue;}
      const f=remaining/leg.len,x=leg.u[0]+(leg.v[0]-leg.u[0])*f,z=leg.u[1]+(leg.v[1]-leg.u[1])*f;
      const yaw=Math.atan2(leg.v[1]-leg.u[1],leg.v[0]-leg.u[0]);
      if(!leg.isFluid){
       const emitted=typeof ProductVisuals303!=='undefined'&&ProductVisuals303.emit(objects,[origin[0]+x,origin[1]+z],yaw,.76,leg.matId,p,{span:.78,hint:leg.hint,detail:!overview,budget:pBudget});
       if(!emitted)add(objects,origin,0,'box',x,z,.77,.38,.34,.26,'#ecc36d');
      }else add(objects,origin,0,'sphere',x,z,1.55,.22,.22,.22,'#5cc4dc');
      previewLoads++;break;
     }
    }
   }
   return {count,previewLoads};
 }
 // Conservative footprint warning. It is NOT a safety, ergonomics, or traffic analysis.
 function audit(p){let mapped=0,workers=0,handling=0,conveyors=0;const perPlant=[];
  for(const pl of p.plants){const slots=machineSlots(p,pl),assets=mapPlant(p,pl),areas=[];
   for(const row of slots){mapped++;workers+=Math.max(0,row.station.workers||0);}
   for(const [id,a] of assets)if(!transportAssets.has(a.type)&&a.type!=='storage_zone')areas.push(a);
   const warnings=[];
   for(let i=0;i<areas.length;i++)for(let j=0;j<i;j++){
    const a=areas[i],b=areas[j],[aw,ad]=dims(a),[bw,bd]=dims(b);
    const gapX=Math.abs(a.x-b.x)-(aw+bw)/2,gapZ=Math.abs(a.z-b.z)-(ad+bd)/2;
    const separation=Math.hypot(Math.max(0,gapX),Math.max(0,gapZ));
    if(separation>.05&&separation<.9&&warnings.length<8)warnings.push(`${a.id} ↔ ${b.id}: approximately ${separation.toFixed(2)} m footprint gap`);
   }
   const stores=[...assets.values()].filter(a=>a.type==='storage_zone');handling+=Math.min(2,stores.length);
   const conveyorCount=previewConveyors(p,pl,[0,0],[],slots,true).count;conveyors+=conveyorCount;
   perPlant.push({plant:pl.id,mapped:slots.length,operator_cues:slots.filter(x=>x.station.workers>0).length,parked_carts:Math.min(2,stores.length),conveyor_visuals:conveyorCount,clearance_advisories:warnings});
  }
  return {slots:mapped,staffing_tokens:workers,parked_carts:handling,conveyor_visuals:conveyors,plants:perPlant,limitations:[
   'Base operators are illustrative poses; optional v2.08 named worker rosters constrain recorded assignments, while v2.10 path walking remains a view-only within-job animation. No fatigue model.',
   'Decorative carts are not dispatched vehicles; configured v2.08 carriers are separate recorded material-transfer resources without dynamic vehicle collision checks.',
   'Conveyors are derived from nearby declared process links, not measured or checked transport systems.',
   'Footprint-gap advisories and v2.10 reviewed access zones are non-regulatory approximations; neither validates machine safety, robot separation or legal aisle width.',
   'v2.09 source-bound simulated robot TCP/CNC CAM evidence is available, but live controller-linked motion, collision qualification and real machining are not implemented.'
  ]};}
 function compose(p,pl,origin,snap,active,opts){
   const objects=[],stats={operators:0,working:0,idle:0,carts:0,conveyors:0};if(!opts?.enabled||opts?.box)return {objects,stats};
   const slots=workloads(p,pl,snap,active,opts.time);const max=26;
   const demo=!!opts.showcase&&opts.time===null;const assetsMap=mapPlant(p,pl);const seenStation=new Set();let displayed=0;
   for(const row of slots){if(displayed>=max)break;if(!(row.station.workers>0))continue;
    if(demo&&seenStation.has(row.station.id)&&row.slot>1)continue;seenStation.add(row.station.id);
    const a=row.asset,spot=freeSideSpot(a,assetsMap,pl,0,.85);
    const busy=row.running,inspector=/inspect|test|quality|aoi|qa/i.test(row.station.kind+' '+row.station.name);
    if(p.worker_rosters?.[pl.id]&&opts.time!==null){
      const workers=row.job?.worker_ids||[];
      for(let k=0;k<workers.length&&displayed<max;k++){
        if(typeof WorkerMotion210!=='undefined'&&WorkerMotion210.moving(p,workers[k],row.station.id,{...row.job,plant:pl.id},opts.time))continue;
        operator(objects,origin,spot.x+k*.55*spot.axis[0],spot.z+k*.55*spot.axis[1],true,opts.time,spot.yaw,row.slot*10+k,inspector,spot.axis);
        displayed++;stats.operators++;stats.working++;stats.named=(stats.named||0)+1;
      }
    }else{
      operator(objects,origin,spot.x,spot.z,busy||demo,demo?opts.seconds*8:opts.time,spot.yaw,row.slot,inspector,spot.axis);
      displayed++;stats.operators++;if(demo){stats.previewWorkers=(stats.previewWorkers||0)+1;}else if(busy)stats.working++;else stats.idle++;
    }
   }
   const stores=[...assetsMap.values()].filter(a=>a.type==='storage_zone');
   const storeMatByAsset=new Map();
   for(const b of p.buffers||[])if(b.plant===pl.id&&p.buffer_access?.[b.id]?.asset)storeMatByAsset.set(p.buffer_access[b.id].asset,b.material);
   for(const a of stores.slice(0,2)){
    const spot=freeSideSpot(a,assetsMap,pl,0,.95);
    if(Math.abs(spot.x)>pl.width/2-1.2||Math.abs(spot.z)>pl.depth/2-1.2)continue;
    const cMat=storeMatByAsset.get(a.id)||null;
    cart(objects,origin,spot.x,spot.z,spot.yaw,!!cMat,cMat,p,!opts.overview);stats.carts++;
   }
   const guide=previewConveyors(p,pl,origin,objects,slots,opts.overview,{showcase:demo,seconds:opts.seconds||0});
   stats.conveyors=guide.count;stats.previewLoads=guide.previewLoads;
   return {objects,stats};
 }
 return Object.freeze({compose,audit,machineSlots,workloads});
})();
