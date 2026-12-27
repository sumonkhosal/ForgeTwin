/* ForgeTwin 3.0.2 | Explicit engineering-preview layer.
 * This renderer makes source-linked equipment visible between jobs and permits
 * inspection of motion samples without implying that a simulated job occurred.
 * Preview workers, displaced arm stands and belt markers are schematic only.
 * It never modifies project, DES, inventory, or provenance records.
 */
const FactoryShowcase302=(()=>{
 'use strict';
 function add(objects,origin,yaw,shape,x,z,base,w,d,h,color,rot=null){
  objects.push({origin,yaw,shape,x,y:base+h/2,z,w,d,h,color,rot,layer:2});
 }
 function sphere(objects,origin,p,r,color){
  objects.push({origin,yaw:0,shape:'sphere',x:p[0],y:p[2],z:p[1],w:r,d:r,h:r,color,layer:2});
 }
 function tube(objects,origin,a,b,width,color){
  const v=[b[0]-a[0],b[2]-a[2],b[1]-a[1]],len=Math.hypot(...v);
  if(len<1e-5)return;
  const phi=Math.atan2(v[2],v[1]),theta=-Math.atan2(v[0],Math.hypot(v[1],v[2]));
  objects.push({origin,yaw:0,shape:'cylinder',x:(a[0]+b[0])/2,y:(a[2]+b[2])/2,z:(a[1]+b[1])/2,w:width,d:width,h:len,rot:[phi,0,theta],color,layer:2});
 }
 function worker(objects,origin,x,z,seconds,i,kind,faceZ=-1){
  const phase=seconds*2.8+i*1.3,cycle=Math.sin(phase),patrol=.38*Math.sin(seconds*1.1+i);
  const stride=Math.cos(seconds*4.4+i)*Math.min(1,Math.abs(Math.cos(seconds*1.1+i))+.25)*.14;
  const wx=x+patrol,reach=Math.max(0,cycle)*.24,dir=faceZ<0?-1:1;
  // Active operator stepping beside workcell & reaching with inspected tool/part.
  add(objects,origin,0,'cylinder',wx,z,.88,.35,.25,.60,kind==='cnc'?'#e6a244':'#53a7b7');
  add(objects,origin,0,'sphere',wx,z,1.48,.25,.25,.25,'#dfb38d');
  add(objects,origin,0,'box',wx,z+.05*dir,1.62,.32,.30,.10,'#e9c34e');
  add(objects,origin,0,'box',wx-.11,z+stride,.28,.12,.14,.56,'#314657',[-stride*1.8,0,0]);
  add(objects,origin,0,'box',wx+.11,z-stride,.28,.12,.14,.56,'#314657',[stride*1.8,0,0]);
  const shoulder=[wx+.19,z,1.25],elbow=[wx+.28,z+.14*dir,1.08+reach*.4],hand=[wx+.22,z+(.34+reach*.45)*dir,1.04+reach*.6];
  tube(objects,origin,shoulder,elbow,.11,kind==='cnc'?'#e6a244':'#53a7b7');
  tube(objects,origin,elbow,hand,.10,'#dfb38d');
  const lshoulder=[wx-.19,z,1.25],lhand=[wx-.26,z+.24*dir,1.06+Math.max(0,-cycle)*.16];
  tube(objects,origin,lshoulder,lhand,.10,kind==='cnc'?'#e6a244':'#53a7b7');
  add(objects,origin,0,'box',hand[0],hand[1],hand[2]-.04,.20,.14,.14,kind==='cnc'?'#d6dfeb':'#9edbc6');
 }
 function freeStand(asset,assetsList,plant){
  const w=Number(asset.params?.width||4),d=Number(asset.params?.depth||3);
  const cands=[
   [asset.x, asset.z+d*.5+1.15, -1],
   [asset.x+w*.5+1.15, asset.z, -1],
   [asset.x, asset.z-d*.5-1.15, 1],
   [asset.x-w*.5-1.15, asset.z, -1],
  ];
  for(const [cx,cz,faceZ] of cands){
   if(Math.abs(cx)>plant.width/2-1.8||Math.abs(cz)>plant.depth/2-1.8)continue;
   const hit=assetsList.some(a=>{
    if(a.id===asset.id||a.type==='wall'||a.type==='roof_panel')return false;
    const aw=Number(a.params?.width||2),ad=Number(a.params?.depth||2);
    return Math.abs(cx-a.x)<aw/2+1.0 && Math.abs(cz-a.z)<ad/2+1.0;
   });
   if(!hit)return [cx,cz,faceZ];
  }
  return [asset.x, asset.z+d*.5+1.05, -1];
 }
 function polylineAt(points,f){
  const segments=points.slice(1).map((p,i)=>Math.hypot(p[0]-points[i][0],p[1]-points[i][1]));
  let remaining=f*segments.reduce((a,b)=>a+b,0);
  for(let i=0;i<segments.length;i++){
   if(remaining<=segments[i]||i===segments.length-1){const t=segments[i]?Math.max(0,Math.min(1,remaining/segments[i])):0;
    return [points[i][0]+(points[i+1][0]-points[i][0])*t,points[i][1]+(points[i+1][1]-points[i][1])*t];}
   remaining-=segments[i];
  }
  return points[0];
 }
 function compose(project,plant,origin,seconds,enabled=true){
  const objects=[],stats={robots:0,robotArms:0,cnc:0,workers:0,previewLoads:0,illustrativeArms:0};
  if(!enabled)return {objects,stats};
  const assetsList=project.geometry?.[plant.id]?.assets||[],assets=new Map(assetsList.map(a=>[a.id,a]));
  const stationsById=new Map((project.stations||[]).map(s=>[s.id,s]));
  const drawRobotAt=(asset,samples,span,model,phaseOffset,isPaint,isWeld)=>{
   const [x,z,faceZ]=freeStand(asset,assetsList,plant);
   add(objects,origin,0,'box',x,z,0,.92,.92,.18,'#385b68');
   add(objects,origin,0,'box',x,z,.18,.70,.68,.12,'#d4b45d');
   const t=(seconds+phaseOffset)%span;
   const q=WorkcellMotion213.at(samples,t),pts=WorkcellMotion213.fk(q,model);
   if(pts.length===7){
    const armCol=isPaint?'#45a3b8':isWeld?'#e08934':'#eab749';
    const tipCol=isPaint?'#78e6f5':isWeld?'#fff078':'#ffda61';
    const world=pts.map(pt=>[x+pt[0],z+pt[1],.30+pt[2]]);
    for(let i=1;i<world.length;i++)tube(objects,origin,world[i-1],world[i],i<4?.19:.12,armCol);
    world.forEach((pt,i)=>sphere(objects,origin,pt,i===0?.30:.17,i===world.length-1?tipCol:'#32495a'));
    stats.robotArms++;
   }
   return [x,z,faceZ];
  };
  const pBudget={tris:12000};
  const bufMat=new Map((project.buffers||[]).map(b=>[b.id,b.material]));
  const emitSlotProduct=(slotAsset,stObj,robotStand)=>{
   if(!stObj||typeof ProductVisuals303==='undefined')return;
   const matId=bufMat.get(stObj.output);
   const aw=Number(slotAsset.params?.width||2.2),ad=Number(slotAsset.params?.depth||2.0);
   let px=slotAsset.x,pz=slotAsset.z;
   if(robotStand){
    const dx=robotStand[0]-slotAsset.x,dz=robotStand[1]-slotAsset.z,d=Math.hypot(dx,dz)||1;
    const halfD=Math.abs(dx)>=Math.abs(dz)?aw*.5:ad*.5;
    const dist=Math.min(d*.58,halfD+.52);
    px=slotAsset.x+(dx/d)*dist;pz=slotAsset.z+(dz/d)*dist;
   }
   if(Math.abs(px)>plant.width/2-.9||Math.abs(pz)>plant.depth/2-.9)return;
   add(objects,origin,0,'box',px,pz,0,.78,.78,.54,'#3e5361');
   ProductVisuals303.emit(objects,[origin[0]+px,origin[1]+pz],0,.55,matId,project,{span:.82,hint:stObj.id,detail:true,budget:pBudget});
  };
  for(const [station,row] of Object.entries(project.workcell_motion||{})){
   if(row.plant!==plant.id)continue;
   const asset=assets.get(row.asset),lab=project.lab_evidence?.[station];
   if(!asset||!lab||lab.evidence_sha256!==row.lab_evidence_sha256)continue;
   const stObj=stationsById.get(station),stKind=String(stObj?.kind||'').toLowerCase();
   const isPaint=stKind==='paint'||/paint|coat|wash|treat/i.test(stObj?.name||''),isWeld=stKind==='weld'||/weld/i.test(stObj?.name||'');
   const isMultiArm=isPaint||isWeld||['press','assemble','assembly','bench','pack','packaging_cell','test','cnc','lathe'].includes(stKind);
   let standPos;
   if(row.kind==='robot'&&row.payload?.model){
    const samples=lab.payload?.samples||[],span=Math.max(.001,Number(lab.duration_s)||1);
    standPos=drawRobotAt(asset,samples,span,row.payload.model,0,isPaint,isWeld);
    stats.robots++;
    emitSlotProduct(asset,stObj,standPos);
    if(isMultiArm){
     const slots=project.machine_slots?.[station]||[];
     for(let si=1;si<slots.length;si++){
      const sib=assets.get(slots[si]?.asset);
      if(sib&&sib.id!==asset.id){
       const sibStand=drawRobotAt(sib,samples,span,row.payload.model,si*0.65,isPaint,isWeld);
       if(si<4)emitSlotProduct(sib,stObj,sibStand);
      }
     }
    }
   }else if(row.kind==='cnc'){
    standPos=freeStand(asset,assetsList,plant);
    const [x,z]=standPos;
    add(objects,origin,0,'box',x,z,0,.92,.92,.18,'#385b68');
    add(objects,origin,0,'box',x,z,.18,.70,.68,.12,'#d4b45d');
    const moves=row.payload?.moves||[],span=Math.max(.001,Number(lab.duration_s)||1),t=seconds%span;
    let move=moves.at(-1);
    for(const m of moves)if(t<=m[1]){move=m;break;}
    if(move){const f=Math.max(0,Math.min(1,(t-move[0])/Math.max(.001,move[1]-move[0])));
      const dx=(move[2]*(1-f)+move[5]*f)*.60,dz=(move[3]*(1-f)+move[6]*f)*.60;
      add(objects,origin,0,'box',x,z,.40,.72,.70,.12,'#a5b8c2');
      add(objects,origin,0,'cylinder',x+Math.max(-.38,Math.min(.38,dx)),z+Math.max(-.38,Math.min(.38,dz)),.62,.13,.13,.38,'#e4ab47');
      stats.cnc++;
    }
    emitSlotProduct(asset,stObj,standPos);
   }
   if(standPos){
    worker(objects,origin,standPos[0]+1.10,standPos[1]+.15,seconds,stats.workers,row.kind,standPos[2]);
    stats.workers++;
   }
  }
  const sourceRobot=Object.values(project.workcell_motion||{}).some(r=>r.plant===plant.id&&r.kind==='robot');
  if(!sourceRobot&&!/dealer|port/i.test(plant.id)){
   const station=(project.stations||[]).find(st=>st.plant===plant.id&&
    /(assembl|pack|machin|weld|form|make|process)/i.test((st.kind||'')+' '+(st.name||'')) &&
    (project.machine_slots?.[st.id]||[]).some(slot=>assets.has(slot.asset)));
   const visual=station&&assets.get((project.machine_slots[station.id]||[])[0]?.asset);
   if(visual){
    const [x,z]=freeStand(visual,assetsList,plant);
    const q=[.3+.17*Math.sin(seconds*.9),-1.15+.14*Math.cos(seconds*.8),1.32,-1.22,.58,-.25];
    const chain=WorkcellMotion213.fk(q,'ur10e').map(pt=>[x+pt[0],z+pt[1],.33+pt[2]]);
    if(chain.length===7){
     add(objects,origin,0,'box',x,z,0,.86,.86,.25,'#4c566b');
     for(let i=1;i<chain.length;i++)tube(objects,origin,chain[i-1],chain[i],i<4?.16:.11,'#8d93d1');
     chain.forEach((p,i)=>sphere(objects,origin,p,.17,i===6?'#c8b7ee':'#3a4a71'));
     stats.illustrativeArms++;
    }
   }
  }
  // Belt packages here are a preview of motion only. Real material transfers
  // continue to be drawn separately from DES conveyor_departure events.
  for(const line of (project.conveyor_lines||[]).filter(r=>r.plant===plant.id)){
    if(!Array.isArray(line.waypoints)||line.waypoints.length<2)continue;
    const matId=bufMat.get(line.source);
    for(let i=0;i<3;i++){
      const f=((seconds*0.12+i/3)%1+1)%1,[x,z]=polylineAt(line.waypoints,f);
      const seg=Math.max(0,Math.min(line.waypoints.length-2,Math.floor(f*Math.max(1,line.waypoints.length-1))));
      const a=line.waypoints[seg]||[0,0],b=line.waypoints[seg+1]||a,yaw=Math.atan2(b[1]-a[1],b[0]-a[0]);
      const emitted=typeof ProductVisuals303!=='undefined'&&ProductVisuals303.emit(objects,[origin[0]+x,origin[1]+z],yaw,.76,matId,project,{span:.80,hint:line.id,detail:true,budget:pBudget});
      if(!emitted)add(objects,origin,0,'box',x,z,.79,.42,.40,.33,'#f3bd62');
      stats.previewLoads++;
    }
  }
  return {objects,stats};
 }
 return Object.freeze({compose});
})();
