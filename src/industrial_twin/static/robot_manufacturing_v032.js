'use strict';
(()=>{
const $=id=>document.getElementById(id);
let cfg=null,result=null,selected=0,revision=0,playing=false,progress=0,lastFrame=0,yaw=-.83,pitch=.49,zoom=1.2,drag=null,showPath=true,source='Demo CAM';
const canvas=$('view'),ctx=canvas.getContext('2d');
const numeric=(id)=>Number($(id).value);
const fmt=(v,n=2)=>v===null||v===undefined?'—':Number(v).toFixed(n);
function say(message,bad=false){$('message').textContent=message;$('message').classList.toggle('error',bad)}
function clearEvidence(message='Parameters changed; re-run the study to update evidence.'){
  revision++;result=null;selected=0;progress=0;playing=false;$('play').textContent='▶';
  $('export').disabled=true;$('statusBadge').textContent='RESULTS STALE';$('statusBadge').className='resultPill warn';
  for(const id of ['camTime','robotTime','ikStat','contactStat'])$(id).textContent='—';
  $('placementRows').replaceChildren();let tr=document.createElement('tr');let td=document.createElement('td');td.colSpan=7;td.textContent='Re-run to compare the revised CAM/robot setup.';tr.append(td);$('placementRows').append(tr);
  $('evidence').textContent='Results invalidated: previous motion, clearance, and timing evidence no longer represent this setup.';
  say(message);draw();
}
async function request(path,body){const opts=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};const r=await fetch(path,opts);const obj=await r.json();if(!r.ok)throw new Error(obj.error||`HTTP ${r.status}`);return obj}
function chooseSource(raw,description){
 if(!raw||typeof raw!=='object'||Array.isArray(raw))throw new Error('Expected CAM job or exported CAM evidence object');
 let job=raw.cam_job||raw.suggested_job||raw.job||(Array.isArray(raw.operations)?raw:null);
 if(!job||!Array.isArray(job.operations)||!job.stock_mm)throw new Error('No CAM source job found. Import a Smart CAM evidence JSON with suggested_job or a job with stock_mm and operations.');
 cfg.cam_job=structuredClone(job);cfg.cad_source=Boolean(raw.cad_source);cfg.cad_sha256=raw.cad_sha256||null;cfg.cad_review_confirmed=false;
 $('sourceTag').textContent=description;source=description;$('review').checked=false;cfg.review_confirmed=false;
 showOperations();clearEvidence('Imported CAM source. Check workpiece origin and tool orientation, then explicitly confirm review.');
}
function showOperations(){
 if(!cfg)return;let ops=cfg.cam_job?.operations||[];
 $('opCount').textContent=ops.length+' OP';$('stock').textContent=(cfg.cam_job.stock_mm||[]).join(' × ')+' mm';$('segments').textContent='Rebuilt on study';
 $('opTree').replaceChildren();ops.forEach((op,i)=>{let d=document.createElement('div');d.className='opLine';
 let num=document.createElement('span');num.textContent=String(i+1).padStart(2,'0');let t=document.createElement('div');let b=document.createElement('b');b.textContent=(op.type||'Unknown')+' / T'+op.tool_id;
 let note=document.createElement('small');note.textContent=`Depth ${fmt(op.depth_mm,1)} mm · ${fmt(op.feed_mm_min??0,0)} mm/min ${op.type==='drill'?' · '+(op.points_mm||[]).length+' bores':''}`;
 t.append(b,note);d.append(num,t);$('opTree').append(d)});
 $('reviewHint').textContent=cfg.cad_source?'CAD source: independent geometry and orientation review plus source fingerprint required.':'Explicit setup review is required for each changed or imported CAM job.';
}
function putControls(){if(!cfg)return;
 $('model').value=cfg.robot.model;['workX','workY','workZ'].forEach((id,i)=>$(id).value=fmt(cfg.workpiece_frame.translation_m[i],4));
 ['rx','ry','rz'].forEach((id,i)=>$(id).value=fmt(cfg.tcp_orientation_rpy_deg[i],2));
 $('positions').value=cfg.rail_positions_m.join(', ');$('sampleStep').value=cfg.sample_step_mm;
 $('feedScale').value=cfg.cutting_feed_scale;$('rapid').value=cfg.robot_rapid_mm_min;
 $('jointSpeed').value=cfg.joint_speed_rad_s;$('toolChange').value=cfg.tool_change_s;
 $('review').checked=cfg.review_confirmed;$('fixture').textContent=cfg.collision_scene.obstacles.length?'▤ Remove test fixture':'▤ Add test fixture';
 $('sceneDetails').textContent=cfg.collision_scene.obstacles.length+' declared fixture box(es); self-collision screen '+(cfg.collision_scene.self_collision?'enabled':'disabled')+'. No true workpiece, cutter or flange collision model.';
 showOperations();
}
function syncControls(){if(!cfg)return;
 cfg.robot.model=$('model').value;
 cfg.workpiece_frame.translation_m=['workX','workY','workZ'].map(numeric);
 cfg.tcp_orientation_rpy_deg=['rx','ry','rz'].map(numeric);
 let positions=$('positions').value.split(',').map(v=>v.trim());if(positions.some(v=>!v))throw Error('Enter one to five comma-separated rail positions');
 cfg.rail_positions_m=positions.map(Number);
 cfg.sample_step_mm=numeric('sampleStep');cfg.cutting_feed_scale=numeric('feedScale');cfg.robot_rapid_mm_min=numeric('rapid');
 cfg.joint_speed_rad_s=numeric('jointSpeed');cfg.tool_change_s=numeric('toolChange');
 cfg.review_confirmed=$('review').checked;cfg.cad_review_confirmed=cfg.cad_source?cfg.review_confirmed:false;
}
async function loadDemo(){try{let example=await request('/api/v1/robot-manufacturing/demo');cfg=example;cfg.cad_source=false;cfg.review_confirmed=false;cfg.cad_review_confirmed=false;source='Demo CAM';$('sourceTag').textContent='DEMO';putControls();clearEvidence('Demonstration loaded. Review the robot/workpiece alignment and run the study.');
 let transfer=null;try{transfer=sessionStorage.getItem('forgetwin_cam_robot_handoff_v032')}catch(e){}if(transfer){try{sessionStorage.removeItem('forgetwin_cam_robot_handoff_v032')}catch(e){}let parsed=JSON.parse(transfer);chooseSource(parsed,'CAM STUDIO');putControls();say('Received the latest CAM setup from Manufacturing. It is UNREVIEWED for robot use; review and confirm before running.');}
 }catch(e){say(e.message,true)}}
function addFixture(){if(!cfg)return;const scene=cfg.collision_scene;
 if(scene.obstacles.length){scene.obstacles=[];}else{const [x,y,z]=cfg.workpiece_frame.translation_m;scene.obstacles=[{name:'CAM-path teaching obstruction',min_m:[x+.03,y+.018,z-.017],max_m:[x+.08,y+.045,z+.060]}];}
 $('fixture').textContent=scene.obstacles.length?'▤ Remove test fixture':'▤ Add test fixture';$('sceneDetails').textContent=scene.obstacles.length+' declared fixture box(es), with no workpiece, tool or spindle engagement modeling.';clearEvidence('Fixture changed. Re-run the full collision-screen study.');}
async function study(){if(!cfg)return;try{syncControls();const seed=++revision;
 $('run').disabled=true;$('saveConfig').disabled=true;say('Regenerating CAM and solving sampled robot targets at each selected static rail placement…');
 const output=await request('/api/v1/robot-manufacturing/study',cfg);if(seed!==revision)return;
 result=output;selected=0;playing=false;progress=0;$('export').disabled=false;$('segments').textContent=output.toolpath_segments+' segments / '+output.target_samples+' targets';
 $('sha').textContent=output.source_cam_job_sha256.slice(0,12)+'…';$('sha').title=output.source_cam_job_sha256;
 $('camTime').textContent=fmt(output.cam_estimated_cycle_s,1)+' s';renderTable();
 say('Simulation complete. The status describes only proxy screening and numerical IK—not physical machining readiness.');draw();
 }catch(e){say(e.message,true);$('statusBadge').textContent='REVIEW REQUIRED';$('statusBadge').className='resultPill bad';}
 finally{$('run').disabled=false;$('saveConfig').disabled=false}}
function current(){return result?.placements?.[selected]||null}
function inspect(i){selected=i;playing=false;progress=0;$('play').textContent='▶';renderTable();draw()}
function renderTable(){const container=$('placementRows');container.replaceChildren();if(!result)return;
 for(let i=0;i<result.placements.length;i++){
  const p=result.placements[i],row=document.createElement('tr');row.className=i===selected?'selectedRow':'';
  let status=p.status.replaceAll('_',' ');let values=[(p.rail_offset_m>=0?'+':'')+fmt(p.rail_offset_m,2)+' m',p.ik_targets_solved+' / '+p.ik_targets_required,status,p.estimated_total_s===null?'not computed':fmt(p.estimated_total_s,1)+' s',String(p.contact_proxy_samples),p.minimum_proxy_clearance_mm===null?'unbounded':fmt(p.minimum_proxy_clearance_mm,1)+' mm'];
  values.forEach((v,k)=>{let td=document.createElement('td');td.textContent=v;if(k===2)td.className=p.status.includes('CONTACT')||p.status==='INCOMPLETE_IK'?'contact':p.status==='SAMPLED_CLEAR_PROXY'?'clear':'warnText';row.append(td)});
  let td=document.createElement('td'),b=document.createElement('button');b.textContent=i===selected?'Viewing':'Inspect';b.className='select';b.onclick=()=>inspect(i);td.append(b);row.append(td);container.append(row);
 }
 const p=current();if(!p)return;
 $('robotTime').textContent=p.estimated_total_s===null?'Incomplete':fmt(p.estimated_total_s,1)+' s';
 $('ikStat').textContent=p.ik_targets_solved+' / '+p.ik_targets_required;
 $('contactStat').textContent=String(p.contact_proxy_samples);
 $('statusBadge').textContent=p.status.replaceAll('_',' ');
 $('statusBadge').className='resultPill '+(p.status==='INCOMPLETE_IK'||p.status==='CONTACT_PROXY'?'bad':p.status==='SAMPLED_CLEAR_PROXY'?'good':'warn');
 const reasons=[`Selected rail placement ${fmt(p.rail_offset_m,2)} m.`, `${p.ik_targets_solved} of ${p.ik_targets_required} sampled 6D IK targets converged.`,
 `${p.contact_proxy_samples} intermediate proxy-contact states; minimum modeled clearance ${fmt(p.minimum_proxy_clearance_mm,2)} mm.`,
 `Estimated motion ${fmt(p.estimated_motion_s)} s + tool-change assumptions ${fmt(p.tool_change_s)} s.`,
 p.failure?`First nonconvergent target ${p.failure.sample_index}, segment ${p.failure.cam_segment}.`:'All requested sample IK targets converged.',
 'WARNING: The workpiece, cutting force, tool holder, cables, continuous motion and physical controller are NOT verified.'];
 $('evidence').textContent=reasons.join('  •  ');
}
function save(){if(!cfg||!result){say('No current evidence to export.',true);return;}
 const payload={schema_version:'forgetwin-cam-robot-study-evidence-v032',created_utc:new Date().toISOString(),request:cfg,result,notice:'SIMULATION ONLY — no robot or CNC command generation'};
 const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='forgetwin_cam_robot_study_v032.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function project(point){const mid=cfg?.workpiece_frame?.translation_m||[-.6,-.55,.55];const center=[mid[0]+.28,mid[1]+.25,mid[2]-.23];
 const x=point[0]-center[0],y=point[1]-center[1],z=point[2]-center[2];const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
 const px=cy*x-sy*y,py=sy*x+cy*y;const elevation=cp*z+sp*py,depth=cp*py-sp*z;const size=Math.min(canvas.clientWidth/2.6,canvas.clientHeight/1.9)*zoom;
 return [canvas.clientWidth*.5+px*size,canvas.clientHeight*.56-elevation*size,depth];}
function segment(a,b,color='#8ab4c9',width=1,dash=[]){const p=project(a),q=project(b);ctx.save();ctx.beginPath();ctx.strokeStyle=color;ctx.lineWidth=width;ctx.setLineDash(dash);ctx.moveTo(p[0],p[1]);ctx.lineTo(q[0],q[1]);ctx.stroke();ctx.restore()}
function point(p,r=4,color='#f6a86e'){const [x,y]=project(p);ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill()}
function wire(lo,hi,color='#7791a0'){const points=[[lo[0],lo[1],lo[2]],[hi[0],lo[1],lo[2]],[hi[0],hi[1],lo[2]],[lo[0],hi[1],lo[2]],[lo[0],lo[1],hi[2]],[hi[0],lo[1],hi[2]],[hi[0],hi[1],hi[2]],[lo[0],hi[1],hi[2]]];for(let i=0;i<4;i++){segment(points[i],points[(i+1)%4],color,1.2);segment(points[i+4],points[(i+1)%4+4],color,1.2);segment(points[i],points[i+4],color,1.2)}}
function sampleAt(){const p=current();if(!p?.trajectory?.length)return null;const time=progress*(p.estimated_total_s||p.trajectory[p.trajectory.length-1].time_s);let i=0;while(i<p.trajectory.length-2&&p.trajectory[i+1].time_s<time)i++;return p.trajectory[i]}
function draw(){const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;const dpr=Math.min(2,window.devicePixelRatio||1);canvas.width=w*dpr;canvas.height=h*dpr;ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
 ctx.fillStyle='#142a3a';ctx.fillRect(0,0,w,h);if(!cfg)return;
 const origin=cfg.workpiece_frame.translation_m;const [sx,sy,sz]=cfg.cam_job.stock_mm;const floorZ=-.10;
 for(let i=-8;i<=8;i++){let x=i*.25;segment([x,-1.6,floorZ],[x,1.0,floorZ],'#294356',.85);segment([-1.6,x,floorZ],[1.0,x,floorZ],'#294356',.85)}
 wire([origin[0],origin[1],origin[2]-sz/1000],[origin[0]+sx/1000,origin[1]+sy/1000,origin[2]],'#c69867');
 for(const box of cfg.collision_scene?.obstacles||[])wire(box.min_m,box.max_m,'#f18574');
 if(result){const p=current(),arr=p?.trajectory||[];
  if(showPath)for(let i=1;i<arr.length;i++){let a=arr[i-1],b=arr[i];segment(a.tcp_world_m,b.tcp_world_m,b.mode==='G0'?'#e2a15f':'#41c4b1',2.5,b.mode==='G0'?[5,4]:[])}
  const frame=sampleAt();if(frame){const pts=frame.link_points_world_m;
   for(let i=1;i<pts.length;i++){segment(pts[i-1],pts[i],'#082334',17-i*.45);segment(pts[i-1],pts[i],i<4?'#e3e9ed':'#b9cbd3',10-i*.25)}
   pts.forEach((pt,i)=>point(pt,i===0?8:5,'#e8a76b'));point(frame.tcp_world_m,7,'#e7edbb');
   segment(frame.tcp_world_m,[frame.tcp_world_m[0],frame.tcp_world_m[1],frame.tcp_world_m[2]+.10],'#6daee0',2);
   $('sceneTitle').textContent=`${result.model.toUpperCase()} · rail ${fmt(p.rail_offset_m,2)} m · T${frame.tool_id} · ${frame.mode}`;
  }
 }else $('sceneTitle').textContent='CAM toolpath + UR-class robot';
 const duration=current()?.estimated_total_s||0;const time=progress*duration;$('timecode').textContent=`${fmt(time)} / ${fmt(duration)} s`;$('scrub').value=Math.round(progress*1000);
}
function animation(now){if(playing&&result){if(lastFrame){progress+=((now-lastFrame)/1000)*numeric('speed')/Math.max(current()?.estimated_total_s||.01,.01);if(progress>=1){progress=1;playing=false;$('play').textContent='↺'}draw()}}lastFrame=now;requestAnimationFrame(animation)}
canvas.addEventListener('pointerdown',e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});
canvas.addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag[0])*.007;pitch=Math.max(-1.25,Math.min(1.25,pitch+(e.clientY-drag[1])*.007));drag=[e.clientX,e.clientY];draw()});
canvas.addEventListener('pointerup',()=>drag=null);canvas.addEventListener('pointercancel',()=>drag=null);
canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.5,Math.min(3,zoom*(e.deltaY>0?.91:1.09)));draw()},{passive:false});
function init(){const monitor=['model','workX','workY','workZ','rx','ry','rz','positions','sampleStep','feedScale','rapid','jointSpeed','toolChange'];
 monitor.forEach(id=>$(id).addEventListener('change',()=>{try{syncControls();clearEvidence()}catch(e){say(e.message,true)}}));
 $('review').addEventListener('change',()=>{if(cfg){cfg.review_confirmed=$('review').checked;cfg.cad_review_confirmed=cfg.cad_source&&cfg.review_confirmed;clearEvidence('CAM/robot setup review flag changed. Run the study.')}});
 $('demo').onclick=()=>{try{sessionStorage.removeItem('forgetwin_cam_robot_handoff_v032')}catch(e){}loadDemo()};$('run').onclick=study;$('saveConfig').onclick=study;$('export').onclick=save;
 $('fixture').onclick=addFixture;$('orbitReset').onclick=()=>{yaw=-.83;pitch=.49;zoom=1.2;draw()};$('pathToggle').onclick=()=>{showPath=!showPath;draw()};
 $('back').onclick=()=>{progress=0;playing=false;draw()};$('ahead').onclick=()=>{progress=1;playing=false;draw()};
 $('play').onclick=()=>{if(!result)return;if(progress>=1)progress=0;playing=!playing;$('play').textContent=playing?'Ⅱ':'▶';draw()};
 $('scrub').oninput=e=>{progress=Number(e.target.value)/1000;playing=false;$('play').textContent='▶';draw()};
 $('import').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>1500000)throw Error('Only compact local CAM JSON jobs under 1.5 MB supported');let raw=JSON.parse(await file.text());if(!cfg)cfg=await request('/api/v1/robot-manufacturing/demo');chooseSource(raw,'IMPORTED');putControls();}catch(err){say(err.message,true)}e.target.value=''};
 window.addEventListener('resize',draw);requestAnimationFrame(animation);loadDemo()}
init();
})();
