/* v2.11: Reviewed user-assumed transport capacity and workstation-to-workstation
 * labor travel. Only DES events drive the animated moving figure. No autonomous
 * navigation, certified separation, observed times or controller commands.
 */
const OperationalMotion211=(()=>{
 'use strict';
 const $=id=>document.getElementById(id);
 const eventCache=new WeakMap();
 function plantEvents(report,pid){let groups=eventCache.get(report);
  if(!groups){groups=new Map();for(const e of report.events||[]){if(e.kind!=='worker_travel_departure'&&e.kind!=='traffic_reserved')continue;
   if(!groups.has(e.plant))groups.set(e.plant,[]);groups.get(e.plant).push(e);}eventCache.set(report,groups);}
  return groups.get(pid)||[];
 }
 const parseLines=value=>value.trim()?value.trim().split(/\r?\n/).filter(x=>x.trim()).map(x=>x.split(',').map(v=>v.trim())):[];
 function refresh(){if(!$('v211Status')||!p)return;
  const pid=$('plant').value,w=p.workforce_travel?.[pid],c=p.traffic_control?.[pid];
  $('v211Speed').value=w?.speed_m_min??55;
  $('v211Homes').value=Object.entries(w?.home_stations||{}).map(([wid,sid])=>`${wid}, ${sid}`).join('\n');
  $('v211Links').value=(w?.links||[]).map(x=>`${x.from}, ${x.to}, ${x.path_id}`).join('\n');
  $('v211TrafficPaths').value=Object.entries(c?.station_paths||{}).map(([sid,rid])=>`${sid}, ${rid}`).join('\n');
  $('v211Crossings').value=(c?.conflict_groups||[]).map(g=>g.join(', ')).join('\n');
  $('v211Headway').value=c?.headway_min??1;
  $('v211Status').textContent=`${pid}: ${w?'worker travel affects staffing':'worker travel disabled'}; ${c?'exclusive corridors affect carrier departures':'traffic reservation disabled'}. Require current reviewed v2.10 paths. Re-run simulation after edits.`;
  $('v211ClearWorker').disabled=!w;$('v211ClearTraffic').disabled=!c;
 }
 async function commit(q,message){await api('universal/validate',{project:q});const pid=$('plant').value;q.detail_playback=true;restore(q);$('plant').value=pid;refresh();status(message);}
 function setup(){
  $('v211SaveWorker').onclick=guard(async()=>{
   const pid=$('plant').value,home_stations={},links=[];
   for(const row of parseLines($('v211Homes').value)){if(row.length!==2||!row.every(Boolean))throw Error('Home rows: worker_id, starting_station_id');if(row[0] in home_stations)throw Error('Duplicate worker home');home_stations[row[0]]=row[1];}
   for(const row of parseLines($('v211Links').value)){if(row.length!==3||!row.every(Boolean))throw Error('Travel link rows: from_station, to_station, path_id');links.push({from:row[0],to:row[1],path_id:row[2]});}
   const speed_m_min=Number($('v211Speed').value),q=clone(p);q.workforce_travel??={};q.workforce_travel[pid]={speed_m_min,home_stations,links};
   await commit(q,'v2.11 named worker travel enabled. Travel now consumes staff availability and user-assumed minutes; run simulation.');
  });
  $('v211ClearWorker').onclick=guard(async()=>{const q=clone(p),pid=$('plant').value;delete q.workforce_travel?.[pid];if(q.workforce_travel&&!Object.keys(q.workforce_travel).length)delete q.workforce_travel;await commit(q,'Worker travel removed; previous anonymous/no-travel behavior restored.');});
  $('v211SaveTraffic').onclick=guard(async()=>{
   const pid=$('plant').value,q=clone(p),station_paths={},conflict_groups=[];
   for(const row of parseLines($('v211TrafficPaths').value)){if(row.length!==2||!row.every(Boolean))throw Error('Vehicle binding rows: producing_station, reviewed_vehicle_path_id');if(row[0] in station_paths)throw Error('Duplicate station');station_paths[row[0]]=row[1];}
   for(const row of parseLines($('v211Crossings').value)){if(row.length<2||!row.every(Boolean))throw Error('Each shared crossing row needs two or more distinct corridor IDs');conflict_groups.push(row);}
   q.traffic_control??={};q.traffic_control[pid]={station_paths,conflict_groups,headway_min:Number($('v211Headway').value)};
   await commit(q,'v2.11 exclusive corridor reservations enabled. Recorded carrier departures now wait for unoccupied declared corridors.');
  });
  $('v211ClearTraffic').onclick=guard(async()=>{const pid=$('plant').value,q=clone(p);delete q.traffic_control?.[pid];if(q.traffic_control&&!Object.keys(q.traffic_control).length)delete q.traffic_control;await commit(q,'Traffic corridor reservations removed; existing carrier mission times remain.');});
  refresh();
 }
 function compose(project,pl,origin,time,report,box){const objects=[],stats={transiting:0,reserved:0,waiting:0};
  if(box||time===null||!report?.events)return {objects,stats};
  const events=plantEvents(report,pl.id);
  for(const e of events){if(e.plant!==pl.id||e.t>time)continue;
   if(e.kind==='worker_travel_departure'&&time<e.arrival&&e.waypoints?.length){
    const f=Math.max(0,Math.min(1,(time-e.t)/e.duration_min)),pt=WorkerMotion210.pointAlong(e.waypoints,f),
      a=WorkerMotion210.pointAlong(e.waypoints,Math.max(0,f-.001)),b=WorkerMotion210.pointAlong(e.waypoints,Math.min(1,f+.001)),yaw=Math.atan2(a[0]-b[0],b[1]-a[1]),base=[origin[0]+pt[0],origin[1]+pt[1]];
    const stride=Math.sin(f*(e.distance_m||12)*2.6),step=stride*.19,arm=stride*.22;
    const add=(shape,x,z,height,w,d,h,color,rot=null)=>objects.push({origin:base,yaw,shape,x,y:height+h/2,z,w,d,h,color,rot,layer:2});
    add('cylinder',0,0,.92,.31,.27,.64,'#24a6be');add('sphere',0,0,1.44,.24,.24,.26,'#e6bba0');
    add('box',-.23, arm,.96,.11,.13,.46,'#24a6be',[-stride*.35,0,0]);
    add('box', .23,-arm,.96,.11,.13,.46,'#24a6be',[stride*.35,0,0]);
    add('box',-.11, step,.28,.12,.13,.56,'#344757',[-stride*.45,0,0]);
    add('box', .11,-step,.28,.12,.13,.56,'#344757',[stride*.45,0,0]);
    add('box',0,.05,1.60,.30,.30,.08,'#d9e966');stats.transiting++;
   }
   if(e.kind==='traffic_reserved'&&time<e.until)stats.reserved++;
  }
  return {objects,stats};
 }
 return Object.freeze({refresh,setup,compose});
})();
