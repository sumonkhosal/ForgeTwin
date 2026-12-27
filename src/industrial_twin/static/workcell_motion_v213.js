/* ForgeTwin v2.13 | reviewed, source-bound workcell motion overlays.
   No robot commands, OEM calibration, safety system, spindle actuation or DES changes. */
const WorkcellMotion213 = (() => {
 'use strict';
 const DH={
  ur5e:{a:[0,-.425,-.3922,0,0,0],d:[.1625,0,0,.1333,.0997,.0996]},
  ur10e:{a:[0,-.6127,-.57155,0,0,0],d:[.1807,0,0,.17415,.11985,.11655]},
  ur16e:{a:[0,-.4784,-.36,0,0,0],d:[.1807,0,0,.17415,.11985,.11655]}
 };
 const alpha=[Math.PI/2,0,0,Math.PI/2,-Math.PI/2,0];
 function mul(A,B){return A.map((row,i)=>row.map((_,j)=>A[i].reduce((sum,x,k)=>sum+x*B[k][j],0)));}
 function fk(joints,model){
  const {a,d}=DH[model]||{};if(!a||!Array.isArray(joints)||joints.length!==6)return [];
  let M=[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],pts=[[0,0,0]];
  for(let k=0;k<6;k++){
   const c=Math.cos(joints[k]),s=Math.sin(joints[k]),ca=Math.cos(alpha[k]),sa=Math.sin(alpha[k]);
   M=mul(M,[[c,-s*ca,s*sa,a[k]*c],[s,c*ca,-c*sa,a[k]*s],[0,sa,ca,d[k]],[0,0,0,1]]);
   pts.push([M[0][3],M[1][3],M[2][3]]);
  }return pts;
 }
 function at(rows,seconds){
  if(!rows?.length)return null;
  if(seconds<=rows[0][0])return rows[0].slice(4,10);
  if(seconds>=rows.at(-1)[0])return rows.at(-1).slice(4,10);
  let lo=0,hi=rows.length-1;while(lo+1<hi){const mid=(lo+hi)>>1;if(rows[mid][0]<=seconds)lo=mid;else hi=mid;}
  const a=rows[lo],b=rows[hi],f=Math.max(0,Math.min(1,(seconds-a[0])/(b[0]-a[0])));
  return Array.from({length:6},(_,k)=>a[k+4]*(1-f)+b[k+4]*f);
 }
 function tube(objects,origin,a,b,width,color){
  const v=[b[0]-a[0],b[2]-a[2],b[1]-a[1]],length=Math.hypot(...v);if(length<.00001)return;
  const phi=Math.atan2(v[2],v[1]),theta=-Math.atan2(v[0],Math.hypot(v[1],v[2]));
  objects.push({origin,yaw:0,shape:'cylinder',x:(a[0]+b[0])/2,y:(a[2]+b[2])/2,z:(a[1]+b[1])/2,w:width,d:width,h:length,
   rot:[phi,0,theta],color,layer:2});
 }
 function sphere(objects,origin,a,size,color){objects.push({origin,yaw:0,shape:'sphere',x:a[0],y:a[2],z:a[1],w:size,d:size,h:size,color,layer:2});}
 function box(objects,origin,a,w,d,h,color){objects.push({origin,yaw:0,shape:'box',x:a[0],y:a[2]+h/2,z:a[1],w,d,h,color,layer:2});}
 function compose(project,plant,origin,active,time,boxMode=false,enabled=true){
  const objects=[],stats={articulated:0,camPrograms:0,cutMoves:0,rapidMoves:0,stale:0};
  if(!enabled||boxMode||time===null||!active?.size)return {objects,stats};
  const assets=new Map((project.geometry?.[plant.id]?.assets||[]).map(a=>[a.id,a]));
  for(const [station,row] of Object.entries(project.workcell_motion||{})){
   if(row.plant!==plant.id)continue;
   const lab=project.lab_evidence?.[station],asset=assets.get(row.asset),jobs=active.get(station)||[];
   if(!lab||lab.evidence_sha256!==row.lab_evidence_sha256||!asset){stats.stale++;continue;}
   const job=jobs.find(j=>j.slot===row.slot&&j.asset===row.asset);if(!job)continue;
   const load=project.workcell_handoffs?.[station]?.load_min||0;
   const fixture=project.workcell_sequences?.[station]?.fixture_confirm_min||0;
   if(time<job.t+load+fixture)continue; // Never show active machine motion during declared load or v2.17 virtual fixture confirmation.
   const processMin=project.stations.find(s=>s.id===station)?.minutes||0;
   const seconds=Math.max(0,Math.min((time-job.t-load-fixture)*60,processMin*60)),T=(p)=>LabEvidence209.transform(p,asset,lab.yaw_deg,lab.base_height_m);
   if(row.kind==='robot'){
    const pay=row.payload,q=at(lab.payload.samples,seconds),arm=fk(q,pay.model);
    if(arm.length!==7)continue;
    const base=pay.base_xyz_m;
    const pts=arm.map(v=>T(v.map((n,i)=>n+base[i])));
    for(let i=1;i<pts.length;i++)tube(objects,origin,pts[i-1],pts[i],i<4?.14:.09,i<4?'#e4ab3f':'#769aae');
    pts.slice(0,-1).forEach((pt,i)=>sphere(objects,origin,pt,i===0?.22:.14,'#304c5f'));
    sphere(objects,origin,pts.at(-1),.20,seconds>lab.duration_s?'#98a7b4':'#f0b150');stats.articulated++;
   }else if(row.kind==='cnc'){
    const pay=row.payload,moves=pay.moves;
    const height=Math.max(.2,Math.min(3,Number(asset.params?.height||2)*.55));
    const off=[-pay.stock_m[0]/2,-pay.stock_m[1]/2,height];
    const tr=v=>T([v[0]+off[0],v[1]+off[1],v[2]+off[2]]);
    const stock=tr([pay.stock_m[0]/2,pay.stock_m[1]/2,-pay.stock_m[2]]);
    box(objects,origin,stock,Math.min(.5,pay.stock_m[0]),Math.min(.5,pay.stock_m[1]),.04,'#8195a0');
    const stride=Math.max(1,Math.ceil(moves.length/110));
    for(let i=0;i<moves.length;i+=stride){const move=moves[i],a=tr(move.slice(2,5)),b=tr(move.slice(5,8));
     tube(objects,origin,a,b,.012,move[8]==='G0'?'#5d9db2':'#d6a04a');
    }
    let segment=moves.at(-1),f=1;
    for(const move of moves)if(seconds<=move[1]){segment=move;f=Math.max(0,Math.min(1,(seconds-move[0])/Math.max(.000001,move[1]-move[0])));break;}
    const cutter=tr(segment.slice(2,5).map((v,i)=>v*(1-f)+segment[5+i]*f));
    sphere(objects,origin,cutter,.10,seconds>lab.duration_s?'#b2b9be':'#f3c65d');
    stats.camPrograms++;stats.cutMoves+=moves.filter(m=>m[8]==='G1').length;stats.rapidMoves+=moves.filter(m=>m[8]==='G0').length;
   }
  }
  return {objects,stats};
 }
 return Object.freeze({compose,fk,at});
})();
