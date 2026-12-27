/* ForgeTwin v2.09 — source-bound, job-synchronized LAB playback.
   Robot: sampled TCP marker in declared cell frame. Not articulated robot IK.
   CNC: only recorded DES machine-active status; no unverified spindle/door motions.
   No independent clock, no process timing modification, no controller commands.
*/
const LabEvidence209 = (() => {
 'use strict';
 function sampleAt(rows,seconds){
  if(!rows?.length)return null;
  if(seconds<=rows[0][0])return rows[0].slice(1,4);
  if(seconds>=rows.at(-1)[0])return rows.at(-1).slice(1,4);
  let low=0,high=rows.length-1;
  while(low+1<high){const m=(low+high)>>1;if(rows[m][0]<=seconds)low=m;else high=m;}
  const a=rows[low],b=rows[high],f=Math.max(0,Math.min(1,(seconds-a[0])/(b[0]-a[0])));
  return [1,2,3].map(i=>a[i]+(b[i]-a[i])*f);
 }
 function transform(xyz,asset,yaw,base){
  const a=(asset.yaw+yaw)*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
  return [asset.x+c*xyz[0]-s*xyz[1],asset.z+s*xyz[0]+c*xyz[1],base+xyz[2]];
 }
 function compose(project,plant,origin,active,time,box=false){
  const objects=[],stats={robotJobs:0,cncJobs:0,unmapped:0,sourceCompleted:0};
  if(box||time===null||!active?.size)return {objects,stats};
  const assets=new Map((project.geometry?.[plant.id]?.assets||[]).map(a=>[a.id,a]));
  const emit=(x,z,y,w,d,h,color)=>objects.push({origin,yaw:0,shape:'sphere',x,y,z,w,d,h,color,layer:3});
  const base=(x,z,y,w,d,h,color)=>objects.push({origin,yaw:0,shape:'box',x,y:y+h/2,z,w,d,h,color,layer:3});
  for(const [sid,link] of Object.entries(project.lab_evidence||{})){
   if(link.plant!==plant.id)continue;
   const asset=assets.get(link.asset),jobs=(active.get(sid)||[]).filter(j=>j.slot===link.slot&&j.asset===link.asset);
   if(!asset){stats.unmapped++;continue;}
   for(const job of jobs.slice(0,2)){
    // The v2.08 start event's recorded time is the only accepted timebase.
    const load=project.workcell_handoffs?.[sid]?.load_min||0;
    if(time<job.t+load)continue; // Declared loading is not robotic/CNC processing.
    const processMin=project.stations.find(s=>s.id===sid)?.minutes||0;
    const inUnload=time>=job.t+load+processMin;
    const seconds=Math.min((time-job.t-load)*60,processMin*60);
    if(seconds<0)continue;
    if(link.kind==='cnc'){
     const h=Math.max(1.2,Math.min(3,asset.params?.height||2));
     base(asset.x,asset.z,h+.05,.42,.42,.10,'#d1a14a');
     emit(asset.x,asset.z,h+.25,.3,.3,.3,inUnload?'#9aa5ae':'#f4c966');
     stats.cncJobs++;
    }else if(link.kind==='robot'){
     const samples=link.payload.samples;
     if(!samples?.length)continue;
     // Sparse static sample markers show the original simulated path without
     // fabricating a joint chain or interpolating beyond supplied sample time.
     const stride=Math.max(1,Math.ceil((samples.length-1)/14));
     for(let k=0;k<samples.length;k+=stride){
      const pt=transform(samples[k].slice(1,4),asset,link.yaw_deg,link.base_height_m);
      emit(pt[0],pt[1],pt[2],.07,.07,.07,'#338da3');
     }
     const pt=transform(sampleAt(samples,seconds),asset,link.yaw_deg,link.base_height_m);
     emit(pt[0],pt[1],pt[2],.23,.23,.23,seconds>link.duration_s?'#a2afbd':'#f0a349');
     base(asset.x,asset.z,Math.max(0,link.base_height_m),.33,.33,.11,'#3d788d');
     stats.robotJobs++;if(seconds>link.duration_s)stats.sourceCompleted++;
    }
   }
  }
  return {objects,stats};
 }
 return Object.freeze({compose,sampleAt,transform});
})();
