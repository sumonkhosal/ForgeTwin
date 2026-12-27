/* v2.08: Recorded vehicle motion from explicit DES departure events.
 * No independent simulation, no route generation, no claims of safe navigation.
 */
const RecordedHandling208=(()=>{
 'use strict';
 function pointAt(points,f){const legs=points.slice(1).map((p,i)=>Math.hypot(p[0]-points[i][0],p[1]-points[i][1]));const total=legs.reduce((a,b)=>a+b,0);if(total<=0)return points[0];let rest=Math.max(0,Math.min(1,f))*total;for(let i=0;i<legs.length;i++){if(rest<=legs[i]||i===legs.length-1){const q=legs[i]?rest/legs[i]:0;return [points[i][0]+(points[i+1][0]-points[i][0])*q,points[i][1]+(points[i+1][1]-points[i][1])*q];}rest-=legs[i];}return points.at(-1);}
 function compose(pl,origin,time,events,box=false,project=null){const objects=[],stats={trips:0,loaded:0,returning:0};if(box||time===null)return {objects,stats};const add=(o,yaw,shape,x,z,base,w,d,h,color)=>objects.push({origin:o,yaw,shape,x,y:base+h/2,z,w,d,h,color,layer:2});const bufMat=new Map((project?.buffers||[]).map(b=>[b.id,b.material]));for(const e of events){if(!e.waypoints||!e.return_t||time<e.t||time>=e.return_t)continue;
  const path=e.waypoints,loaded=time<e.arrival,travel=e.travel_min||1,phase=loaded?Math.max(0,Math.min(1,(time-e.t-(e.load_min||0))/travel)):1-Math.max(0,Math.min(1,(time-e.arrival)/(e.return_t-e.arrival))),pos=pointAt(path,phase);
  const anchor=[origin[0]+pos[0],origin[1]+pos[1]],p0=pointAt(path,Math.max(0,phase-.001)),p1=pointAt(path,Math.min(1,phase+.001)),yaw=Math.atan2(p1[1]-p0[1],p1[0]-p0[0])+(loaded?0:Math.PI),color=loaded?'#d9a047':'#758b96';
  add(anchor,yaw,'box',0,0,.23,1.22,.68,.36,'#445968');add(anchor,yaw,'box',-.25,0,.6,.42,.55,.50,color);for(const x of [-.43,.43])for(const z of [-.29,.29])add(anchor,yaw,'cylinderLow',x,z,.12,.17,.14,.20,'#263944');
  if(loaded){
   const matId=bufMat.get(e.buffer),done=project&&typeof ProductVisuals303!=='undefined'&&ProductVisuals303.emit(objects,[anchor[0]+Math.cos(yaw)*.28,anchor[1]+Math.sin(yaw)*.28],yaw,.44,matId,project,{span:.82,hint:e.station,detail:true});
   if(!done)add(anchor,yaw,'box',.30,0,.52,.47,.52,.28,'#c1a37d');
  }
  // Each line is a *reviewed* route segment, NOT a validated safety aisle.
  for(let i=1;i<path.length;i++){const a=path[i-1],b=path[i],length=Math.hypot(b[0]-a[0],b[1]-a[1]);if(length<.01)continue;objects.push({origin:[origin[0]+(a[0]+b[0])/2,origin[1]+(a[1]+b[1])/2],yaw:Math.atan2(b[1]-a[1],b[0]-a[0]),shape:'box',x:0,y:.048,z:0,w:length,d:.045,h:.024,color:'#b59a54',layer:1});}
  stats.trips++;if(loaded)stats.loaded++;else stats.returning++;
 }return {objects,stats};}
 return Object.freeze({compose,pointAt});
})();
