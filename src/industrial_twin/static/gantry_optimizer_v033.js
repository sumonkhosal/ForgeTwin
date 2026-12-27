'use strict';
(()=>{
const $=id=>document.getElementById(id),canvas=$('scene'),ctx=canvas.getContext('2d');
let cfg=null,result=null,revision=0,playing=false,scrub=0,lastTick=0,activeTab='schedule',yaw=-0.73,pitch=.40,zoom=1.13,dragging=null,showTCP=true,showMesh=true,source='DEMO';
const fmt=(v,d=2)=>v==null||!Number.isFinite(Number(v))?'—':Number(v).toFixed(d);
const say=(msg,err=false)=>{$('message').textContent=msg;$('message').classList.toggle('error',err)};
function invalidate(msg='Parameters changed; the previous analysis is no longer valid.'){
 revision++;result=null;playing=false;scrub=0;$('play').textContent='▶';$('scrub').value=0;$('export').disabled=true;
 $('status').textContent='STALE STUDY';$('status').className='pill warn';
 for(const id of ['optimizedTime','fixedTime','axisTravel','coverage'])$(id).textContent='—';
 $('scheduleRows').replaceChildren();$('candidateRows').replaceChildren();const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=8;td.textContent='Run the updated study to regenerate evidence.';tr.append(td);$('scheduleRows').append(tr);
 $('evidence').textContent='Previous reachability, clearances, robot motions and cycle estimates have been discarded.';say(msg);draw();
}
async function request(path,body){let res=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});let obj=await res.json();if(!res.ok)throw Error(obj.error||`HTTP ${res.status}`);return obj}
const numbers=(text)=>text.split(',').map(v=>v.trim()).map(v=>{if(v==='')throw Error('Empty numeric field');const n=Number(v);if(!Number.isFinite(n))throw Error('Enter only finite numeric values');return n});
function optionsFromFields(){const kind=$('kind').value;let groups=$('positions').value.split(';').map(s=>s.trim());if(groups.some(s=>!s))throw Error('Candidate list contains an empty entry');return groups.map(item=>{let v=numbers(item);if(v.length!==(kind==='rail_x'?1:3))throw Error('Expected '+(kind==='rail_x'?'one X':'X,Y,Z')+' value(s) per candidate');return v})}
function populate(){if(!cfg)return;
 $('kind').value=cfg.external_axis.kind;$('objective').value=cfg.objective||'min_time';
 $('positions').value=(cfg.candidate_positions_m||[]).map(row=>row.join(', ')).join('; ');
 $('axisMin').value=cfg.external_axis.lower_m.join(', ');$('axisMax').value=cfg.external_axis.upper_m.join(', ');$('axisStart').value=cfg.external_axis.start_m.join(', ');
 $('axisSpeed').value=cfg.external_axis.velocity_m_s[0];$('axisAccel').value=cfg.external_axis.acceleration_m_s2[0];
 ['wx','wy','wz'].forEach((id,i)=>$(id).value=fmt(cfg.workpiece_frame.translation_m[i],4));
 $('sampleStep').value=cfg.sample_step_mm;$('feedScale').value=cfg.cutting_feed_scale;
 $('review').checked=Boolean(cfg.review_confirmed);
 $('geometryMode').value=cfg.collision_scene.link_geometry?'mesh':cfg.collision_scene.link_radii_m?'per_link':'uniform';
 $('linkRadii').value=(cfg.collision_scene.link_radii_m||Array(6).fill(cfg.collision_scene.link_radius_m||.035)).map(x=>Math.round(x*1000)).join(', ');
 showOps();updateSceneInfo();updateGeometryInfo();
}
function sync(){if(!cfg)throw Error('Load a CAM example first');
 const axis=cfg.external_axis,n=$('kind').value==='rail_x'?1:3;
 cfg.objective=$('objective').value;cfg.candidate_positions_m=optionsFromFields();
 axis.kind=$('kind').value;axis.lower_m=numbers($('axisMin').value);axis.upper_m=numbers($('axisMax').value);axis.start_m=numbers($('axisStart').value);
 if(axis.lower_m.length!==n||axis.upper_m.length!==n||axis.start_m.length!==n)throw Error(`Axis bounds/start must each have ${n} number(s)`);
 axis.velocity_m_s=Array(n).fill(Number($('axisSpeed').value));axis.acceleration_m_s2=Array(n).fill(Number($('axisAccel').value));
 cfg.workpiece_frame.translation_m=['wx','wy','wz'].map(id=>Number($(id).value));
 cfg.sample_step_mm=Number($('sampleStep').value);cfg.cutting_feed_scale=Number($('feedScale').value);
 const mode=$('geometryMode').value;
 if(mode==='per_link'){
  const rr=numbers($('linkRadii').value);
  if(rr.length!==6||rr.some(v=>v<3||v>200))throw Error('Enter exactly six link radii, 3–200 mm');
  cfg.collision_scene.link_radii_m=rr.map(v=>v/1000);cfg.collision_scene.link_geometry=null;
 }else if(mode==='uniform'){
  cfg.collision_scene.link_radii_m=null;cfg.collision_scene.link_geometry=null;
 }else if(!cfg.collision_scene.link_geometry){throw Error('Import a reviewed six-link geometry manifest before selecting imported bounds');}
 cfg.review_confirmed=$('review').checked;cfg.cad_review_confirmed=cfg.cad_source?cfg.review_confirmed:false;
}
function showOps(){if(!cfg)return;let job=cfg.cam_job;let ops=job.operations||[];
 $('stock').textContent=(job.stock_mm||[]).join(' × ')+' mm';$('numOps').textContent=ops.length+' operations';$('opTree').replaceChildren();
 ops.forEach((op,i)=>{let row=document.createElement('div');row.className='op';let num=document.createElement('span');num.className='num';num.textContent=String(i+1).padStart(2,'0');let label=document.createElement('div');let title=document.createElement('b');title.textContent=(op.type||'Operation').toUpperCase()+' · T'+op.tool_id;let more=document.createElement('small');more.textContent='Feed '+(op.feed_mm_min??'—')+' mm/min · depth '+(op.depth_mm??'—')+' mm';label.append(title,more);row.append(num,label);$('opTree').append(row)});
}
function updateGeometryInfo(){
 if(!cfg)return;
 const mode=$('geometryMode').value,p=cfg.collision_scene.link_geometry;
 $('geometryInfo').textContent=mode==='mesh'&&p?
   `Six user-supplied link sources; ${p.links.flatMap(x=>x.spheres).length} conservative bounds. Frame alignment is user-asserted, not independently authenticated.`:
   mode==='per_link'?'Six independent capsule radii. Values are assumptions; review against mechanical dimensions.':
   'Legacy uniform DH-link capsules. No manufacturer geometry is included.';
}
function updateSceneInfo(){if(!cfg)return;let ob=cfg.collision_scene?.obstacles||[];$('sceneInfo').textContent=ob.length+ ' declared fixture box(es), joint self-collision proxy '+(cfg.collision_scene.self_collision?'ON':'OFF')+'. Workpiece, tool holder, cable and true retract geometry are not modeled.';$('fixture').textContent=ob.length?'▤ Remove teaching fixture':'▤ Add teaching fixture'}
async function loadDemo(which='demo'){try{let loaded=await request(which==='relocation'?'/api/v1/gantry-optimizer/relocation-demo':'/api/v1/gantry-optimizer/demo');cfg=loaded;cfg.review_confirmed=false;cfg.cad_review_confirmed=false;source=which==='relocation'?'RELOCATION DEMO':'DEMO';$('sourceTag').textContent=source;populate();invalidate('Example loaded. Check the mapping, axis positions, and fixtures; confirm the review gate to run.');
 let handoff=null;try{handoff=sessionStorage.getItem('forgetwin_cam_robot_handoff_v032')}catch(e){}if(handoff){try{sessionStorage.removeItem('forgetwin_cam_robot_handoff_v032')}catch(e){}let imported=JSON.parse(handoff);importJob(imported,'CAM STUDIO');}
 }catch(e){say(e.message,true)}}
function importJob(raw,label){if(!cfg)throw Error('Load example settings first');let job=raw.cam_job||raw.suggested_job||raw.job||(Array.isArray(raw.operations)?raw:null);if(!job||!Array.isArray(job.operations)||!job.stock_mm)throw Error('Import CAM source job JSON with operations and stock_mm');cfg.cam_job=structuredClone(job);
 cfg.cad_source=Boolean(raw.cad_source);cfg.cad_sha256=raw.cad_sha256||null;cfg.cad_review_confirmed=false;cfg.review_confirmed=false;$('review').checked=false;source=label;$('sourceTag').textContent=label;showOps();invalidate('New CAM source loaded. Reconfirm coordinate mapping, orientation and obstacles before calculating.');}
function toggleFixture(){if(!cfg)return;cfg.collision_scene.obstacles.length?cfg.collision_scene.obstacles=[]:(()=>{let [x,y,z]=cfg.workpiece_frame.translation_m;cfg.collision_scene.obstacles=[{name:'Teaching obstruction',min_m:[x+.03,y+.018,z-.017],max_m:[x+.08,y+.045,z+.060]}]})();updateSceneInfo();invalidate('Scene obstacle changed: all old screening results invalidated.');}
async function optimize(){if(!cfg)return;try{sync();let seed=++revision;$('run').disabled=true;$('apply').disabled=true;say('Regenerating CAM and evaluating operation-wise 6D IK, carriage motion and proxy clearances…');let answer=await request('/api/v1/gantry-optimizer/study',cfg);if(seed!==revision)return;result=answer;$('hash').textContent=answer.source_cam_job_sha256.slice(0,12)+'…';$('hash').title=answer.source_cam_job_sha256;scrub=0;$('scrub').value=0;playing=false;$('play').textContent='▶';$('export').disabled=false;render();say('Planning study complete. All results remain model-based and require independent validation.');}catch(e){say(e.message,true);$('status').textContent='SETUP NOT STUDIED';$('status').className='pill bad'}finally{$('run').disabled=false;$('apply').disabled=false}}
function statusClass(value){return value.includes('CONTACT')||value.includes('INCOMPLETE')?'bad':value.includes('CLEAR')?'good':'warn'}
function textCell(row,value,cls){let td=document.createElement('td');td.textContent=String(value);if(cls)td.className=cls;row.append(td)}
function render(){if(!result)return;const r=result,opt=r.optimized_schedule;const complete=Boolean(opt);
 $('status').textContent=r.comparison_status.replaceAll('_',' ');$('status').className='pill '+(complete?'warn':'bad');
 $('optimizedTime').textContent=complete?fmt(opt.estimated_total_s,2)+' s':'No route';
 $('fixedTime').textContent=r.best_static_schedule?fmt(r.best_static_schedule.estimated_total_s,2)+' s':'No fixed plan';
 $('axisTravel').textContent=complete?fmt(opt.axis_travel_m,3)+' m':'—';
 $('coverage').textContent=r.target_count+' / '+r.operation_count;
 $('scheduleRows').replaceChildren();$('candidateRows').replaceChildren();
 if(r.events.length){for(let i=0;i<r.events.length;i++){const ev=r.events[i],row=document.createElement('tr');[ev.operation,'T'+ev.tool_id,ev.placement_m.map(x=>fmt(x,2)).join(', '),fmt(ev.start_s,2)+' s',fmt(ev.transport_s,2)+' s',fmt(ev.processing_and_park_s,2)+' s',fmt(ev.end_s,2)+' s',ev.stage_status.replaceAll('_',' ')].forEach((v,k)=>textCell(row,v,k===7?statusClass(ev.stage_status):''));row.addEventListener('click',()=>seek(ev.process_start_s));row.title='Click to inspect this operation in the motion preview';$('scheduleRows').append(row)}}else{let row=document.createElement('tr');textCell(row,'No eligible schedule within the supplied candidates and sampled screening conditions');row.firstChild.colSpan=8;$('scheduleRows').append(row)}
 for(const op of r.operations)for(const c of op.candidates){let row=document.createElement('tr');[op.operation,c.placement_m.map(x=>fmt(x,2)).join(', '),c.targets_solved+'/'+c.targets_required,c.status.replaceAll('_',' '),c.time_s===null?'Unsolved':fmt(c.time_s,2)+' s',c.minimum_clearance_mm===null?'Not bounded':fmt(c.minimum_clearance_mm,1)+' mm'].forEach((v,k)=>textCell(row,v,k===3?statusClass(c.status):''));$('candidateRows').append(row)}
 let note=complete?'Selected an operation-wise schedule under the stated motion and clearance proxies.':'No complete eligible schedule was found. Adjust the job, positions or declared scene.';
 if(!r.environment_fixtures_declared)note+=' No external fixtures were modeled: physical clearance is UNKNOWN.';
 note+=` Collision geometry: ${r.collision_geometry_mode||'UNIFORM_CAPSULES'}; manufacturer calibration NOT verified.`;
 if(r.best_static_schedule&&complete){let diff=r.modeled_time_difference_vs_static_s;note+=' Modeled difference against best fixed base: '+fmt(diff,2)+' s ('+(diff>=0?'benefit':'penalty')+').';}
 note+=' Robot is parked at every operation boundary; all axis moves are sequential, not synchronized with cutting.';
 $('evidence').textContent=note;draw();}
function exportEvidence(){if(!result||!cfg)return;let payload={schema:'forgetwin-robot-gantry-evidence-v033-1',request:cfg,result};let b=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});let url=URL.createObjectURL(b),a=document.createElement('a');a.href=url;a.download='forgetwin_gantry_optimizer_v033_evidence.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)}
function setTab(name){activeTab=name;$('tabSchedule').classList.toggle('active',name==='schedule');$('tabCandidates').classList.toggle('active',name==='candidates');$('scheduleTable').hidden=name!=='schedule';$('candidateTable').hidden=name!=='candidates'}
function frameAt(t){if(!result?.playback?.length)return null;let frames=result.playback;let lo=0,hi=frames.length-1;while(lo<hi){let mid=Math.floor((lo+hi)/2);if(frames[mid].t_s<t)lo=mid+1;else hi=mid;}return frames[Math.max(0,lo-(lo>0&&frames[lo].t_s>t?1:0))]}
function duration(){return result?.optimized_schedule?.estimated_total_s||0}
function seek(t){scrub=Math.min(1,Math.max(0,t/(duration()||1)));$('scrub').value=Math.round(scrub*1000);draw()}
function project(p,center,w,h){let x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2];let a=x*Math.cos(yaw)-y*Math.sin(yaw),b=x*Math.sin(yaw)+y*Math.cos(yaw);let v=b*Math.cos(pitch)-z*Math.sin(pitch),scale=Math.min(w,h)*.9*zoom;return [w*.50+a*scale,h*.60+v*scale]}
function renderLine(a,b,color,width=2,dashed=false){ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.setLineDash(dashed?[6,5]:[]);ctx.stroke();ctx.setLineDash([])}
function draw(){let rect=canvas.getBoundingClientRect();let dpr=Math.min(window.devicePixelRatio||1,2),w=Math.max(100,rect.width),h=Math.max(100,rect.height);if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr)}ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
 const axis=cfg?.external_axis,work=cfg?.workpiece_frame?.translation_m||[.2,-.4,.2];let center=[work[0],work[1],work[2]-.12];let point=p=>project(p,center,w,h);
 // Ground reference grid and coordinate triad.
 let origin=[work[0],work[1],work[2]-.36];for(let i=-4;i<=4;i++){let q=i*.15;renderLine(point([origin[0]+q,origin[1]-.6,origin[2]]),point([origin[0]+q,origin[1]+.6,origin[2]]),'#294558',.8);renderLine(point([origin[0]-.6,origin[1]+q,origin[2]]),point([origin[0]+.6,origin[1]+q,origin[2]]),'#294558',.8)}
 if(axis){let bas=cfg.robot.base_frame.translation_m,min=axis.lower_m,max=axis.upper_m;let A=[bas[0]+min[0],bas[1],bas[2]-.17],B=[bas[0]+max[0],bas[1],bas[2]-.17];renderLine(point(A),point(B),'#83a6bb',7);renderLine(point(A),point(B),'#385064',3)}
 let current=frameAt(scrub*duration());const frames=result?.playback||[];
 if(showTCP&&frames.length){let prev=null;for(let p of frames){if(p.kind!=='Process'){prev=null;continue}let coord=point(p.tcp_world_m);if(prev)renderLine(prev,coord,p.mode==='G0'?'#70b0d5':'#e6ad5e',1.9,p.mode==='G0');prev=coord}}
 if(frames.length){let prev=null;for(let p of frames){if(p.kind!=='Transport'){prev=null;continue}let base=cfg.robot.base_frame.translation_m;let pos=p.external_axes_m;let b=[base[0]+pos[0],base[1]+(pos[1]||0),base[2]+(pos[2]||0)];let xy=point(b);if(prev)renderLine(prev,xy,'#57c6de',2.8,true);prev=xy}}
 const obs=cfg?.collision_scene?.obstacles||[];for(let ob of obs){let lo=ob.min_m,hi=ob.max_m;const verts=[[0,0,0],[1,0,0],[1,1,0],[0,1,0],[0,0,1],[1,0,1],[1,1,1],[0,1,1]].map(s=>point(s.map((v,i)=>lo[i]+(hi[i]-lo[i])*v)));for(let [a,b] of [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]])renderLine(verts[a],verts[b],'#ea947c',1.2)}
 if(current&&showMesh&&current.link_visual_triangles_world?.length){
  const tris=current.link_visual_triangles_world;
  for(const tri of tris){const pts=tri.vertices_world_m.map(point);ctx.beginPath();ctx.moveTo(...pts[0]);ctx.lineTo(...pts[1]);ctx.lineTo(...pts[2]);ctx.closePath();
   ctx.fillStyle=`hsla(${190+(tri.link*13)%48},55%,69%,0.16)`;ctx.fill();
   ctx.strokeStyle='rgba(115,194,226,.38)';ctx.lineWidth=.72;ctx.stroke();}
 }
 if(current){let base=cfg.robot.base_frame.translation_m,pos=current.external_axes_m,p0=[base[0]+pos[0],base[1]+(pos[1]||0),base[2]+(pos[2]||0)];let xy=point(p0);ctx.fillStyle='#7c9aab';ctx.fillRect(xy[0]-13,xy[1]-7,26,14);
 let links=current.link_points_world_m;
 if(current.link_spheres_world?.length){for(const sphere of current.link_spheres_world){let center=point(sphere.center_m),size=Math.min(w,h)*.9*zoom*sphere.radius_m;ctx.beginPath();ctx.arc(center[0],center[1],Math.max(2,size),0,Math.PI*2);ctx.fillStyle='rgba(98,178,214,.06)';ctx.fill();ctx.strokeStyle='rgba(104,200,230,.50)';ctx.lineWidth=1.3;ctx.stroke()}}
 if(links?.length>1){for(let i=0;i<links.length-1;i++){let a=point(links[i]),b=point(links[i+1]);let radii=cfg.collision_scene.link_radii_m||[];let lineWidth=radii[i]?Math.max(8,Math.min(32,radii[i]*Math.min(w,h)*zoom*.9*2)):14;renderLine(a,b,'#526979',lineWidth);renderLine(a,b,'#e5eaed',Math.max(4,lineWidth-5));ctx.beginPath();ctx.arc(a[0],a[1],5,0,Math.PI*2);ctx.fillStyle='#d7a35f';ctx.fill()}let tcp=point(current.tcp_world_m);ctx.beginPath();ctx.arc(tcp[0],tcp[1],7,0,2*Math.PI);ctx.fillStyle=current.clearance_state==='CONTACT'?'#f17c6b':'#64d8c4';ctx.fill();ctx.strokeStyle='#12323d';ctx.stroke()}}
 let t=scrub*duration();$('timestamp').textContent=fmt(t,1)+' / '+fmt(duration(),1)+' s';
}
function animate(ts){if(playing){if(lastTick){scrub=Math.min(1,scrub+(ts-lastTick)/1000/(duration()||1));$('scrub').value=Math.round(scrub*1000);draw();if(scrub===1){playing=false;$('play').textContent='▶'}}}lastTick=ts;requestAnimationFrame(animate)}
for(const id of ['positions','axisMin','axisMax','axisStart','axisSpeed','axisAccel','objective','wx','wy','wz','sampleStep','feedScale','review','geometryMode','linkRadii'])$(id).addEventListener('change',()=>{if(cfg)invalidate()});
$('kind').addEventListener('change',()=>{if(!cfg)return;let kind=$('kind').value,n=kind==='rail_x'?1:3;cfg.external_axis.kind=kind;cfg.external_axis.lower_m=n===1?[-.1]:[-.1,-.3,-.1];cfg.external_axis.upper_m=n===1?[.8]:[.8,.3,.4];cfg.external_axis.start_m=Array(n).fill(0);cfg.external_axis.velocity_m_s=Array(n).fill(.27);cfg.external_axis.acceleration_m_s2=Array(n).fill(.55);cfg.candidate_positions_m=n===1?[[0],[.2],[.45]]:[[0,0,0],[.2,0,.1],[.45,.1,.2]];populate();invalidate('Transport axis changed. Review candidates and rerun.')});
$('geometryMode').addEventListener('change',()=>{updateGeometryInfo();draw()});
$('geometryImport').addEventListener('change',async e=>{const file=e.target.files[0];if(!file)return;
 try{
   if(!cfg)throw Error('Load a demonstration or job first');
   if(file.size>80000)throw Error('Manifest must be smaller than 80 KB');
   const raw=JSON.parse(await file.text());
   if(raw.model&&raw.model!==cfg.robot.model)throw Error('Link mesh manifest belongs to a different robot model');
   const scene={...cfg.collision_scene,link_geometry:raw};
   await request('/api/v1/robot-geometry/pose',{model:cfg.robot.model,joints_rad:cfg.robot.start_joints_rad,
     base_frame:cfg.robot.base_frame,tool_frame:cfg.robot.tool_frame,collision_scene:scene});
   cfg.collision_scene.link_geometry=raw;$('geometryMode').value='mesh';
   updateGeometryInfo();invalidate('Imported six-link envelope manifest. Confirm source mapping, review the setup and rerun.');
 }catch(ex){say(ex.message,true)}finally{e.target.value=''}
});
$('geometryCompare').onclick=async()=>{try{
 if(!cfg)throw Error('Load an example first');sync();const seq=revision;
 const pose=await request('/api/v1/robot-geometry/pose',{model:cfg.robot.model,
  joints_rad:cfg.robot.start_joints_rad,base_frame:cfg.robot.base_frame,
  tool_frame:cfg.robot.tool_frame,collision_scene:cfg.collision_scene});
 if(seq!==revision)return;
 const source=pose.profile_clearance,legacy=pose.uniform_capsule_reference;
 $('geometryReport').textContent=`Current ${source.geometry_mode}: ${source.state}, clearance ${fmt(source.minimum_clearance_mm,2)} mm. Legacy uniform capsules: ${legacy.state}, ${fmt(legacy.minimum_clearance_mm,2)} mm. ${pose.geometry_source_hashes.length} user-supplied source hashes. Study-only; NO machine clearance certification.`;
 }catch(ex){say(ex.message,true)}};
$('demo').onclick=()=>loadDemo('demo');$('relocationDemo').onclick=()=>loadDemo('relocation');$('run').onclick=optimize;$('apply').onclick=optimize;$('fixture').onclick=toggleFixture;$('export').onclick=exportEvidence;$('tabSchedule').onclick=()=>setTab('schedule');$('tabCandidates').onclick=()=>setTab('candidates');
$('import').addEventListener('change',async event=>{const file=event.target.files[0];if(!file)return;try{if(file.size>1900000)throw Error('CAM JSON is too large for the browser import');let raw=JSON.parse(await file.text());importJob(raw,'IMPORTED CAM')}catch(e){say(e.message,true)}finally{event.target.value=''}});
$('showMesh').onclick=()=>{showMesh=!showMesh;draw()};$('viewReset').onclick=()=>{yaw=-.73;pitch=.40;zoom=1.13;draw()};$('showPath').onclick=()=>{showTCP=!showTCP;draw()};$('scrub').oninput=e=>{scrub=Number(e.target.value)/1000;playing=false;$('play').textContent='▶';draw()};$('play').onclick=()=>{if(!duration()){say('Run an eligible study before playing.');return}if(scrub===1)scrub=0;playing=!playing;$('play').textContent=playing?'Ⅱ':'▶'};$('stepBack').onclick=()=>seek(Math.max(0,scrub*duration()-1));$('stepForward').onclick=()=>seek(Math.min(duration(),scrub*duration()+1));
canvas.addEventListener('pointerdown',e=>{dragging=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});canvas.addEventListener('pointermove',e=>{if(!dragging)return;yaw+=(e.clientX-dragging[0])*.008;pitch=Math.max(-.7,Math.min(1.2,pitch+(e.clientY-dragging[1])*.006));dragging=[e.clientX,e.clientY];draw()});canvas.addEventListener('pointerup',()=>dragging=null);canvas.addEventListener('pointercancel',()=>dragging=null);canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.4,Math.min(3.0,zoom*(e.deltaY>0?.92:1.08)));draw()},{passive:false});window.addEventListener('resize',draw);
requestAnimationFrame(animate);loadDemo();
})();
