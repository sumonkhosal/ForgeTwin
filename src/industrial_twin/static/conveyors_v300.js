/* ForgeTwin 3.0: explicitly configured conveyor lines and event-driven load tokens.
 * Model is minute-resolution, route geometry is user-declared, never safety verified.
 */
const Conveyors300=(()=>{
 'use strict';
 const $id=id=>document.getElementById(id);
 const activeCache=new WeakMap();
 const absNum=v=>{const n=Number(v);if(!Number.isFinite(n))throw Error('Enter finite numeric conveyor parameters');return n;};
 function pointText(points){return points.map(p=>p.join(', ')).join('; ');}
 function parsePoints(value){return value.split(';').map(item=>item.trim().split(',').map(x=>absNum(x.trim()))).filter(v=>v.length>0);}
 function options(select,rows,selected){select.replaceChildren();for(const row of rows)select.add(new Option(`${row.name||row.id} [${row.id}]`,row.id));if(selected&&rows.some(r=>r.id===selected))select.value=selected;}
 function refresh(){const plant=$id('plant')?.value;if(!plant)return;const pid=$id('convPlant'),id=$id('convId'),src=$id('convFrom'),dst=$id('convTo');if(!pid)return;
  const selected=id.value,srcCurrent=src.value,dstCurrent=dst.value;
  options(pid,p.plants,plant);
  const lines=p.conveyor_lines||[];options(id,lines,selected);id.insertBefore(new Option('New conveyor…',''),id.firstChild);if(!lines.some(r=>r.id===selected))id.value='';
  const buffers=p.buffers.filter(r=>r.plant===plant);options(src,buffers,srcCurrent);
  refreshDest(dstCurrent);
  const known=lines.find(x=>x.id===id.value);if(known){
    $id('convSpeed').value=known.speed_m_min;$id('convCapacity').value=known.capacity_units;
    $id('convBatch').value=known.batch_units;$id('convInterval').value=known.interval_min;
    $id('convLoad').value=known.load_min;$id('convUnload').value=known.unload_min;
    $id('convWaypoints').value=pointText(known.waypoints);$id('convAssumption').value=known.assumption;
    src.value=known.source;refreshDest(known.destination);
  }
  if($id('convRows')){
    $id('convRows').replaceChildren();for(const r of lines){const q=document.createElement('p');q.textContent=`${r.id}: ${r.source} → ${r.destination} · ${r.capacity_units} units in-flight · ${r.speed_m_min} m/min · ${r.waypoints.length} route points`; $id('convRows').append(q);}
    if(!lines.length)$id('convRows').textContent='No operational conveyor configured; nearby rollers remain illustrative only.';
  }
 }
 function refreshDest(selected){const src=p.buffers.find(r=>r.id===$id('convFrom').value),all=p.buffers.filter(r=>r.plant===$id('plant')?.value && r.id!==src?.id && r.material===src?.material);options($id('convTo'),all,selected);}
 function choose(id){const r=(p.conveyor_lines||[]).find(x=>x.id===id);if(r){$id('plant').value=r.plant;$id('convFrom').value=r.source;$id('convTo').value=r.destination;}refresh();}
 function make(){const from=p.buffers.find(b=>b.id===$id('convFrom').value),to=p.buffers.find(b=>b.id===$id('convTo').value);
  if(!from||!to)throw Error('Select separate source and destination buffers of the same material');
  const name=$id('convId').value||$id('convNewId').value.trim();if(!name)throw Error('Enter a new conveyor ID');
  const row={id:name,plant:$id('plant').value,source:from.id,destination:to.id,
   waypoints:parsePoints($id('convWaypoints').value),speed_m_min:absNum($id('convSpeed').value),
   load_min:absNum($id('convLoad').value),unload_min:absNum($id('convUnload').value),
   capacity_units:absNum($id('convCapacity').value),batch_units:absNum($id('convBatch').value),
   interval_min:absNum($id('convInterval').value),assumption:$id('convAssumption').value.trim()};
  if(!row.waypoints.every(pt=>pt.length===2))throw Error('Use hall-centred X,Z pairs separated by semicolons');
  return row;
 }
 async function save(){const row=make(),draft=clone(p),lines=draft.conveyor_lines||[];
  const i=lines.findIndex(r=>r.id===row.id);if(i<0)lines.push(row);else lines[i]=row;draft.conveyor_lines=lines;
  await api('universal/validate',{project:draft});
  const plant=$id('plant').value;restore(draft);$id('plant').value=plant;$id('convId').value=row.id;refresh();status(`Operational conveyor ${row.id} configured. Run the simulation to see delayed transfers.`);
 }
 async function remove(){const id=$id('convId').value;if(!id)throw Error('Select an existing conveyor to remove');const draft=clone(p);draft.conveyor_lines=(draft.conveyor_lines||[]).filter(r=>r.id!==id);if(!draft.conveyor_lines.length)delete draft.conveyor_lines;
  await api('universal/validate',{project:draft});const plant=$id('plant').value;restore(draft);$id('plant').value=plant;refresh();status(`Conveyor ${id} removed; other project settings preserved.`);
 }
 function setup(){if(!$id('convSave'))return;
  $id('convId').onchange=()=>choose($id('convId').value);
  $id('convFrom').onchange=()=>refreshDest('');
  $id('convSave').onclick=guard(save);$id('convRemove').onclick=guard(remove);refresh();
 }
 const draw=(objects,origin,yaw,shape,x,z,base,w,d,h,color)=>objects.push({origin,yaw,shape,x,y:base+h/2,z,w,d,h,color,layer:2});
 function at(points,fraction){const legs=points.slice(1).map((p,i)=>Math.hypot(p[0]-points[i][0],p[1]-points[i][1])),total=legs.reduce((s,x)=>s+x,0);let remaining=fraction*total;
  for(let i=0;i<legs.length;i++){if(remaining<=legs[i]||i===legs.length-1){const a=points[i],b=points[i+1],t=Math.max(0,Math.min(1,remaining/legs[i]));return [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];}remaining-=legs[i];}
  return points[0];
 }
 function trips(simulation,plant,time){if(!simulation||!Array.isArray(simulation.events))return [];
  let items=activeCache.get(simulation);if(!items){items=simulation.events.filter(e=>e.kind==='conveyor_departure');activeCache.set(simulation,items);}
  return items.filter(e=>e.plant===plant&&e.t<=time&&time<e.arrival).slice(-16);
 }
 function compose(project,pl,origin,time,simulation,box){const objects=[],stats={configured:0,activeBatches:0};if(box)return {objects,stats};
  const lines=(project.conveyor_lines||[]).filter(c=>c.plant===pl.id);stats.configured=lines.length;
  for(const row of lines){const pts=row.waypoints;for(let i=1;i<pts.length;i++){
    const a=pts[i-1],b=pts[i],length=Math.hypot(a[0]-b[0],a[1]-b[1]);if(length<.05)continue;
    const o=[origin[0]+(a[0]+b[0])/2,origin[1]+(a[1]+b[1])/2],yaw=Math.atan2(b[1]-a[1],b[0]-a[0]);
    draw(objects,o,yaw,'box',0,0,.55,length,.78,.16,'#365563');
    for(const z of [-.38,.38])draw(objects,o,yaw,'box',0,z,.70,length,.06,.15,'#d4e0e5');
    for(const f of [-.42,0,.42])if(length>1.8||f!==0)for(const z of [-.32,.32])draw(objects,o,yaw,'box',f*length,z,.0,0.09,0.09,.55,'#576f7d');
    for(let j=0;j<Math.min(25,Math.max(2,Math.floor(length/.65)));j++){
      const n=Math.min(25,Math.max(2,Math.floor(length/.65)));
      draw(objects,o,yaw,'cylinderLow',((j+.5)/n-.5)*length,0,.715,.11,.62,.07,'#a9bec5');
    }
   }
  }
  if(time!==null){const byId=new Map(lines.map(r=>[r.id,r])),bufMat=new Map((project.buffers||[]).map(b=>[b.id,b.material])),pBudget={tris:9000};
   for(const trip of trips(simulation,pl.id,time)){
    const row=byId.get(trip.conveyor);if(!row)continue;
    const f=Math.max(0,Math.min(1,(time-trip.t)/(trip.arrival-trip.t))),[x,z]=at(row.waypoints,f);
    const segIdx=Math.max(0,Math.min(row.waypoints.length-2,Math.floor(f*Math.max(1,row.waypoints.length-1))));
    const a=row.waypoints[segIdx]||[0,0],b=row.waypoints[segIdx+1]||a,yaw=Math.atan2(b[1]-a[1],b[0]-a[0]);
    const matId=bufMat.get(row.source),pos=[origin[0]+x,origin[1]+z];
    const emitted=typeof ProductVisuals303!=='undefined'&&ProductVisuals303.emit(objects,pos,yaw,.78,matId,project,{span:.82,hint:row.id,detail:true,budget:pBudget});
    if(!emitted)draw(objects,pos,0,'box',0,0,.79,.45,.44,.34,'#e6aa4f');
    stats.activeBatches++;
   }
  }
  return {objects,stats};
 }
 return Object.freeze({refresh,setup,compose});
})();
