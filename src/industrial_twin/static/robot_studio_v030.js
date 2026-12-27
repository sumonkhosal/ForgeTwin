'use strict';
/* ForgeTwin v0.30 robotics - UI renders simulation-only data from Python. */
(()=>{
const el=id=>document.getElementById(id), copy=x=>JSON.parse(JSON.stringify(x));
let sceneEvidence=null,reachEvidence=null,cloudVisible=true,safetyVersion=0;
let planningVersion=0,diagnosticsEvidence=null,pathEvidence=null;
let station=null,selected=0,output=null,saved=null,activeFrame='base_frame';
let yaw=-.78,pitch=.39,zoom=1.65,top=false,playing=false,position=0,last=0,drag=null,dragMode="orbit";
const canvas=el('rsCanvas'),ctx=canvas.getContext('2d');
const fmt=(x,n=2)=>Number(x).toFixed(n);
const toast=(text,bad=false)=>{el('rsMessage').textContent=text;el('rsMessage').classList.toggle('bad',bad)};
const val=(id)=>Number(el(id).value);
const endpoint=async(path, data)=>{
 const options=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};
 const res=await fetch(path,options);const body=await res.json();if(!res.ok)throw Error(body.error||`HTTP ${res.status}`);return body;
};
const stale=()=>{planningVersion++;diagnosticsEvidence=null;pathEvidence=null;
 el('rsDiagnosticPanel').innerHTML='<h3>Singularity &amp; timing diagnostics</h3><p>Program or fixture changed. Re-run diagnostics.</p>';
 el('rsPathPanel').innerHTML='<h3>MoveJ alternatives</h3><p>Program or fixture changed. Re-run MoveJ route planning.</p>';
 safetyVersion++;sceneEvidence=null;reachEvidence=null;el('rsSafetySummary').className='rs-safety-result';el('rsSafetySummary').innerHTML='<b>COLLISION PROXY</b><span>Not analyzed — run Check clearance</span>';el('rsReachSummary').className='rs-safety-result';el('rsReachSummary').innerHTML='<b>REACH CLOUD</b><span>Not sampled — run Reach cloud</span>';output=null;position=0;playing=false;el('rsPlay').textContent='▶';el('rsSummaryStatus').textContent='NOT GENERATED';el('rsDuration').textContent='—';el('rsSamples').textContent='—';el('rsOpSummary').textContent='Changes pending generation';el('rsTimeline').replaceChildren();el('rsWarnings').textContent='Preview stale. Re-run generation after edits. No collision or hardware validation.';draw()};
function propInputs(container,values,onCommit,prefix){
 const rows=document.createElement('div');rows.className='rs-input-grid';container.append(rows);
 for(let i=0;i<6;i++){
  let label=document.createElement('label');label.textContent=i<3?['X · mm','Y · mm','Z · mm'][i]:['Rx · °','Ry · °','Rz · °'][i-3];
  let input=document.createElement('input');input.type='number';input.step=i<3?'1':'1';input.value=fmt(i<3?values[i]*1000:values[i],2);input.id=`${prefix}${i}`;
  input.addEventListener('change',()=>{const v=Array.from({length:6},(_,j)=>val(`${prefix}${j}`));if(v.some(x=>!Number.isFinite(x))){toast('Enter six finite coordinates.',true);return}onCommit([...v.slice(0,3).map(x=>x/1000),...v.slice(3)])});
  label.append(input);rows.append(label);
 }
}
function jointInputs(container,values,onCommit,prefix){
 const rows=document.createElement('div');rows.className='rs-input-grid';container.append(rows);
 for(let i=0;i<6;i++){
  let label=document.createElement('label');label.textContent=`J${i+1} · °`;
  let inp=document.createElement('input');inp.type='number';inp.step='1';inp.value=fmt(values[i]*180/Math.PI,2);inp.id=`${prefix}${i}`;
  inp.addEventListener('change',()=>{let j=Array.from({length:6},(_,k)=>val(`${prefix}${k}`));if(j.some(x=>!Number.isFinite(x)||Math.abs(x)>360)){toast('Joint values must be finite and within ±360° (demonstrator).',true);return}onCommit(j.map(x=>x*Math.PI/180))});
  label.append(inp);rows.append(label);
 }
}
function navPanel(name){document.querySelectorAll('.rs-tabs button').forEach(b=>b.classList.toggle('selected',b.dataset.nav===name));
 document.querySelectorAll('.rs-nav-panel').forEach(p=>p.classList.toggle('active',p.id==='rsNav'+name[0].toUpperCase()+name.slice(1)));
 if(name==='frames')renderFrames();if(name==='library')refreshLibrary();if(name==='safety')renderSafetyForm();}
function framePanel(frame){activeFrame=frame;document.querySelectorAll('[data-frame]').forEach(b=>b.classList.toggle('selected',b.dataset.frame===frame));renderFrames();}
function renderFrames(){if(!station)return;let host=el('rsFrameForm');host.replaceChildren();
 const p=station[activeFrame];let sub=document.createElement('p');sub.className='rs-hint';sub.textContent={base_frame:'Robot base in world coordinates',work_frame:'Workpiece in world coordinates',tool_frame:'TCP relative to robot flange'}[activeFrame];host.append(sub);
 propInputs(host,[...p.translation_m,...p.rpy_deg],v=>{p.translation_m=v.slice(0,3);p.rpy_deg=v.slice(3);stale()},'frame-');}
function renderNavigator(){if(!station)return;el('rsOpCount').textContent=`${station.instructions.length} OPS`;el('rsModel').value=station.model;
 const host=el('rsInstructions');host.replaceChildren();station.instructions.forEach((op,i)=>{
  const b=document.createElement('button');b.className=`rs-op ${op.type==='MoveL'?'linear':op.type==='Wait'?'wait':''} ${selected===i?'selected':''}`;
  const icon=document.createElement('span');icon.className='rs-op-icon';icon.textContent=op.type==='MoveJ'?'J':op.type==='MoveL'?'L':'◷';
  const info=document.createElement('span');const title=document.createElement('strong');title.textContent=`${String(i+1).padStart(2,'0')} · ${op.name}`;const tag=document.createElement('small');tag.textContent=op.type==='MoveJ'?'Joint move / 6D joint state':op.type==='MoveL'?'Linear 6D TCP':'Dwell / seconds';info.append(title,tag);b.append(icon,info);b.onclick=()=>{selected=i;renderNavigator();renderInspector();draw()};host.append(b);
 });renderInspector();}
function renderInspector(){if(!station)return;let op=station.instructions[selected];const host=el('rsInspector');host.replaceChildren();
 if(!op){el('rsInspectorTitle').textContent='No operation selected';return}
 el('rsInspectorTitle').textContent=`${op.type} / ${selected+1}`;
 let n=document.createElement('div');n.className='rs-field';let l=document.createElement('label');l.textContent='Operation label';let inp=document.createElement('input');inp.value=op.name;inp.maxLength=65;inp.addEventListener('change',()=>{op.name=inp.value.trim()||`${op.type} ${selected+1}`;renderNavigator();stale()});l.append(inp);n.append(l);host.append(n);
 const info=document.createElement('p');info.className='rs-inspector-note';info.textContent=op.type==='MoveJ'?'Joint-space motion. Edit target joint angles; full TCP orientation follows FK.':op.type==='MoveL'?'Cartesian straight-line TCP movement with orientation interpolation in the workpiece frame.':'Process pause; no physical I/O execution.';host.append(info);
 if(op.type==='MoveJ'){
  jointInputs(host,op.target_joints_rad||station.start_joints_rad,v=>{op.target_joints_rad=v;delete op.target_pose;stale()},'joint-');
  fieldNumber(host,'Joint speed (rad/s)',op.speed_rad_s,.05,2.,.05,v=>{op.speed_rad_s=v;stale()});
 }else if(op.type==='MoveL'){
  const p=op.target_pose;propInputs(host,[...p.translation_m,...p.rpy_deg],v=>{p.translation_m=v.slice(0,3);p.rpy_deg=v.slice(3);stale()},'pose-');
  fieldNumber(host,'TCP speed (m/s)',op.speed_m_s,.005,.5,.005,v=>{op.speed_m_s=v;stale()});
  let solve=document.createElement('button');solve.className='rs-solve';solve.textContent='◇ Test this 6D target';solve.onclick=solveSelected;host.append(solve);
 }else{
  fieldNumber(host,'Dwell (seconds)',op.seconds,0,45,.1,v=>{op.seconds=v;stale()});
 }
 const apply=document.createElement('button');apply.className='rs-commit';apply.textContent='▶ Regenerate full program';apply.onclick=generate;host.append(apply);
}
function fieldNumber(host,name,value,min,max,step,change){let box=document.createElement('div');box.className='rs-field';let label=document.createElement('label');label.textContent=name;let input=document.createElement('input');input.type='number';input.value=value;input.min=min;input.max=max;input.step=step;input.onchange=()=>{let v=Number(input.value);if(!Number.isFinite(v)||v<min||v>max){toast(`Invalid ${name}`,true);return}change(v)};label.append(input);box.append(label);host.append(box)}
function mutate(action){if(!station)return;action();selected=Math.min(selected,station.instructions.length-1);renderNavigator();stale();}
function add(type){mutate(()=>{if(station.instructions.length>=16){toast('Maximum 16 program instructions.',true);return}
 const last=station.instructions[Math.max(0,selected)];let pose=last?.target_pose||{translation_m:[-.65,-.40,.35],rpy_deg:[180,0,90]};
 const op=type==='MoveJ'?{type,name:'MoveJ · target',target_joints_rad:[...station.start_joints_rad],speed_rad_s:.8}:type==='MoveL'?{type,name:'MoveL · target',target_pose:copy(pose),speed_m_s:.1}:{type,name:'Wait · dwell',seconds:.5};
 station.instructions.splice(selected+1,0,op);selected+=1;});}
const poseToScale=p=>[p[0]*1000,p[1]*1000,p[2]*1000];
async function solveSelected(){if(!station)return;let op=station.instructions[selected];if(!op||!op.target_pose){toast('Select a MoveL pose target for 6D IK.',true);return}
 try{el('rsIK').textContent='Solving 6D target…';const validation=await endpoint('/api/v1/robot-studio/target-clearance',{station,target_pose:op.target_pose});const result=validation.ik;
 let text=result.reachable?`Reachable · position error ${fmt(result.position_error_mm,2)} mm · orientation ${fmt(result.orientation_error_deg,2)}° · J [${result.joints_rad.map(x=>fmt(x*180/Math.PI,1)).join(', ')}]°`:`No converged 6D IK solution for selected seed · ${result.position_error_mm} mm / ${result.orientation_error_deg}°`;el('rsIK').textContent=text+(result.reachable?` · Proxy clearance: ${validation.status}, min ${validation.clearance.minimum_clearance_mm??'N/A'} mm`:' · No configuration clearance can be evaluated.');toast(result.reachable?`6D IK target solved; snapshot proxy check: ${validation.status}. Not path-validated.`:'6D IK did not converge for the available seed set.',!result.reachable||validation.status==='CONTACT');
 }catch(e){toast(e.message,true);el('rsIK').textContent=e.message;}}
async function generate(){if(!station)return;const b=el('rsGenerate');b.disabled=true;toast('Generating simulated MoveJ/MoveL trajectory…');
 try{const out=await endpoint('/api/v1/robot-studio/preview',station);output=out;position=0;playing=false;el('rsPlay').textContent='▶';
 el('rsSummaryStatus').textContent=out.status;el('rsDuration').textContent=`${fmt(out.duration_s)} s`;el('rsSamples').textContent=out.samples;el('rsOpSummary').textContent=`${out.operations.length} / ${station.instructions.length} instructions previewed`;
 el('rsWarnings').textContent=out.errors.length?out.errors.map(x=>`Instruction ${x.index+1}: ${x.reason}`).join(' · '):'No collision, self-collision, payload or OEM controller timing validation was performed.';
 const timeline=el('rsTimeline');timeline.replaceChildren();out.operations.forEach(o=>{const b=document.createElement('button');b.className=`rs-timeline-item ${o.type==='MoveJ'?'joint':o.type==='Wait'?'wait':''}`;b.style.flexGrow=Math.max(1,o.duration_s*4);const title=document.createElement('b');title.textContent=o.name;const sub=document.createElement('span');sub.textContent=`${fmt(o.duration_s)} s · ${o.samples} samples`;b.append(title,sub);b.onclick=()=>{position=out.duration_s?o.start_s/out.duration_s:0;selected=o.index;renderNavigator();draw()};timeline.append(b)});
 toast(out.status==='PREVIEWED'?`Program preview generated. ${out.samples} samples, ${fmt(out.duration_s)} s estimated. Not machine validated.`:`Preview incomplete: ${out.errors[0]?.reason||'unknown'}`,out.status!=='PREVIEWED');draw();
 }catch(e){toast(e.message,true)}finally{b.disabled=false;}}
async function loadDemo(model){try{let d=await endpoint('/api/v1/robot-studio/demo?model='+encodeURIComponent(model));station=d.station;saved=null;selected=1;el('rsStationName').textContent='Workcell / '+model.toUpperCase();renderNavigator();renderFrames();stale();renderSafetyForm();await generate()}catch(e){toast(e.message,true)}}
async function saveStation(){if(!station)return;try{const name=prompt('Name this simulated robot station:',saved?.name||`Robot cell · ${station.model.toUpperCase()}`);if(name===null)return;
 const req={id:saved?.id,name,expected_revision:saved?.revision||0,station};const rec=await endpoint('/api/v1/robot-studio/library/save',req);saved={id:rec.id,name:rec.name,revision:rec.revision};el('rsStationName').textContent=rec.name;toast(`Station saved locally · revision ${rec.revision}`);await refreshLibrary();
 }catch(e){toast(e.message,true)}}
async function refreshLibrary(){try{const r=await endpoint('/api/v1/robot-studio/library');const host=el('rsLibrary');host.replaceChildren();for(const rec of r.stations){let b=document.createElement('button');b.textContent=`▤ ${rec.name} · r${rec.revision}`;if(saved?.id===rec.id)b.classList.add('active');b.onclick=async()=>{try{const data=await endpoint('/api/v1/robot-studio/library/get?id='+encodeURIComponent(rec.id));station=data.station;saved={id:data.id,name:data.name,revision:data.revision};selected=0;el('rsStationName').textContent=data.name;renderNavigator();renderFrames();stale();renderSafetyForm();await generate();toast(`Reopened station ${data.name} · revision ${data.revision}`)}catch(e){toast(e.message,true)}};host.append(b)}if(!r.stations.length)host.textContent='No locally saved stations yet.';}catch(e){toast(e.message,true)}}
function exportJson(){if(!station)return;let d={station,preview:output,collision_evidence:sceneEvidence,reach_cloud:reachEvidence,diagnostics_evidence:diagnosticsEvidence,path_planning_evidence:pathEvidence,source:'ForgeTwin v0.30 sampled robotics planning, no controller output'};let blob=new Blob([JSON.stringify(d,null,2)],{type:'application/json'});let a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='forgetwin_robot_studio_v030_planning_evidence.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),750)}
function point3(q){return{x:q[0],y:q[1],z:q[2]}}
function rotateFrame(p,vector){
 const [rx,ry,rz]=p.rpy_deg.map(x=>x*Math.PI/180),cx=Math.cos(rx),sx=Math.sin(rx),cy=Math.cos(ry),sy=Math.sin(ry),cz=Math.cos(rz),sz=Math.sin(rz);
 const R=[[cz*cy,cz*sy*sx-sz*cx,cz*sy*cx+sz*sx],[sz*cy,sz*sy*sx+cz*cx,sz*sy*cx-cz*sx],[-sy,cy*sx,cy*cx]];
 return R.map(row=>row.reduce((a,x,i)=>a+x*vector[i],0));
}
function selectedTCP(){const op=station?.instructions?.[selected];if(op?.type!=="MoveL")return null;
 const w=station.work_frame,p=op.target_pose.translation_m,v=rotateFrame(w,p);return v.map((x,i)=>x+w.translation_m[i]);}
function changeDragMode(mode){dragMode=dragMode===mode?'orbit':mode;canvas.classList.toggle('target-mode',dragMode!=='orbit');
 el('rsDragXY').classList.toggle('rs-mode-active',dragMode==='xy');el('rsDragZ').classList.toggle('rs-mode-active',dragMode==='z');
 toast(dragMode==='orbit'?'Camera orbit active.':`Select a MoveL operation and drag its yellow target ${dragMode==='xy'?'in the workpiece XY plane':'along workpiece Z'}. Regenerate after editing.`);
}


// Collision scene is part of the saved station. Units in UI are mm, API uses metres.
const defaultScene=()=>({obstacles:[],link_radius_m:.035,tool_radius_m:.020,safety_margin_m:.010,floor_z_m:null,self_collision:true,max_step_rad:.05});
function currentScene(){if(!station.collision_scene)station.collision_scene=defaultScene();return station.collision_scene;}
function safeSceneChange(){stale();renderSafetyForm();}
function safeField(host,label,current,minimum,maximum,step,callback){fieldNumber(host,label,current,minimum,maximum,step,v=>{callback(v);safeSceneChange()});}
function renderSafetyForm(){if(!station)return;const scene=currentScene(),host=el('rsSafetyForm');host.replaceChildren();
 const explain=document.createElement('p');explain.className='rs-hint';explain.textContent='Edit collision proxies (m → mm displayed). Results are sampled and are NOT OEM-clearance certification.';host.append(explain);
 safeField(host,'Link capsule radius (mm)',scene.link_radius_m*1000,3,150,1,v=>scene.link_radius_m=v/1000);
 safeField(host,'TCP/tool radius (mm)',scene.tool_radius_m*1000,3,120,1,v=>scene.tool_radius_m=v/1000);
 safeField(host,'Warning margin (mm)',scene.safety_margin_m*1000,0,150,1,v=>scene.safety_margin_m=v/1000);
 safeField(host,'Joint sample step (° max)',Number((scene.max_step_rad*180/Math.PI).toFixed(2)),.58,8.59,.5,v=>scene.max_step_rad=v*Math.PI/180);
 const ck=document.createElement('label');ck.className='rs-check';const check=document.createElement('input');check.type='checkbox';check.checked=scene.self_collision;check.onchange=()=>{scene.self_collision=check.checked;safeSceneChange()};ck.append(check,document.createTextNode('Screen nonadjacent link capsules'));host.append(ck);
 const floor=document.createElement('label');floor.className='rs-check';const fck=document.createElement('input');fck.type='checkbox';fck.checked=scene.floor_z_m!==null;fck.onchange=()=>{scene.floor_z_m=fck.checked?-.25:null;safeSceneChange()};floor.append(fck,document.createTextNode('Include floor plane (default −250 mm)'));host.append(floor);
 if(scene.floor_z_m!==null)safeField(host,'Floor Z (mm)',scene.floor_z_m*1000,-2000,2000,10,v=>scene.floor_z_m=v/1000);
 const head=document.createElement('h4');head.textContent=`World-aligned fixtures (${scene.obstacles.length}/16)`;host.append(head);
 scene.obstacles.forEach((item,i)=>{const box=document.createElement('div');box.className='rs-box';const title=document.createElement('strong');title.textContent=`▣ ${item.name}`;box.append(title);
 const coords=document.createElement('div');coords.className='rs-box-coordinates';['X min','Y min','Z min','X max','Y max','Z max'].forEach((label,k)=>{
 const inp=document.createElement('input');inp.type='number';inp.step='5';inp.value=(item[k<3?'min_m':'max_m'][k%3]*1000).toFixed(1);inp.title=label;
 inp.onchange=()=>{let v=Number(inp.value)/1000;let side=k<3?'min_m':'max_m',dim=k%3;
 if(!Number.isFinite(v)||Math.abs(v)>5||k<3&&v>=item.max_m[dim]||k>=3&&v<=item.min_m[dim]){toast('Invalid fixture box; minimum must be smaller than maximum.',true);inp.value=(item[side][dim]*1000).toFixed(1);return}
 item[side][dim]=v;stale()};const lab=document.createElement('label');lab.textContent=label;lab.append(inp);coords.append(lab)});box.append(coords);
 const del=document.createElement('button');del.textContent='× Remove fixture';del.onclick=()=>{scene.obstacles.splice(i,1);safeSceneChange()};box.append(del);host.append(box)});
}
function addFixture(demo){if(!station)return;const sc=currentScene();if(sc.obstacles.length>=16){toast('Maximum 16 fixture boxes.',true);return}
 const box=demo?{name:'Demo interference box',min_m:[-.69,-.67,.51],max_m:[-.56,-.53,.64]}:
 {name:`Fixture ${sc.obstacles.length+1}`,min_m:[.24,-.55,.05],max_m:[.41,-.35,.22]};sc.obstacles.push(box);safeSceneChange();navPanel('safety');toast('Fixture proxy added. Generate and re-run clearance analysis.');}
async function analyzeSafety(){if(!station)return;const b=el('rsCheckSafety'),version=safetyVersion;b.disabled=true;toast('Screening sampled robot link capsules against fixtures…');
 try{const result=await endpoint('/api/v1/robot-studio/collision',{station});if(version!==safetyVersion){toast('Older safety result discarded after station edit.',true);return}
 sceneEvidence=result;const holder=el('rsSafetySummary');holder.replaceChildren();holder.className='rs-safety-result '+(result.status==='CLEAR_PROXY'?'clear':'warning');
 const label=document.createElement('b');label.textContent='PROXY CLEARANCE · '+result.status;
 const info=document.createElement('span');info.textContent=`${result.checked_poses} joint samples · ${result.sampled_contact_poses} contacts · minimum ${result.minimum_clearance_mm===null?'not available':result.minimum_clearance_mm+' mm'}`;holder.append(label,info);
 if(result.events.length){const first=result.events[0];const jump=document.createElement('button');jump.textContent=`Jump to first ${first.state.toLowerCase()} at ${fmt(first.time_s,2)} s`;jump.onclick=()=>{if(!output)return;position=output.duration_s?Math.min(1,first.time_s/output.duration_s):0;playing=false;draw()};holder.append(jump)}
 el('rsWarnings').textContent=result.status==='CLEAR_PROXY'?'No contact found in the sampled proxy model. Not a continuous collision guarantee.':
 `Proxy ${result.status}: ${result.events[0]?.pairs?.[0]?.source||'robot'} → ${result.events[0]?.pairs?.[0]?.target||'scene'}. Inspect fixture geometry; not machine-approved.`;
 toast(`Collision screening ${result.status} (${result.checked_poses} sampled configurations). ${result.evidence_warning}`,result.status!=='CLEAR_PROXY');draw();
 }catch(e){toast(e.message,true)}finally{b.disabled=false}}
async function generateReachCloud(){if(!station)return;const b=el('rsReachCloud'),version=safetyVersion;b.disabled=true;toast('Sampling joint configurations for an FK reach cloud…');
 try{const result=await endpoint('/api/v1/robot-studio/reach-cloud',{station,samples:160});if(version!==safetyVersion){toast('Older reach sample discarded after station edit.',true);return}
 reachEvidence=result;cloudVisible=true;el('rsShowCloud').classList.add('rs-mode-active');let holder=el('rsReachSummary');holder.className='rs-safety-result';holder.replaceChildren();const label=document.createElement('b');label.textContent='JOINT-SAMPLED TCP CLOUD';const info=document.createElement('span');info.textContent=`${result.samples} configurations · ${result.proxy_clear_samples} proxy-clear · ${result.proxy_flagged_samples} flagged. Not full workspace coverage.`;holder.append(label,info);toast('FK samples plotted. Absent locations are not proven unreachable.');draw();
 }catch(e){toast(e.message,true)}finally{b.disabled=false}}
// v0.30: bounded and deterministic, evidence-only MoveJ path studies.
function lineDetail(text,element='p'){const e=document.createElement(element);e.textContent=text;return e}
function formatCondition(x){return x===null?'∞':fmt(x,1)}
async function analyzeDiagnostics(){if(!station)return;
 const version=planningVersion, panel=el('rsDiagnosticPanel'),button=el('rsPlanDiagnostics');button.disabled=true;panel.replaceChildren(lineDetail('Sampling trajectory Jacobians and timing assumptions…'));
 try{const result=await endpoint('/api/v1/robot-studio/diagnostics',{station,stride:3});
  if(version!==planningVersion){toast('Discarded stale diagnostics after a station edit.',true);return;}
  diagnosticsEvidence=result;panel.replaceChildren();panel.append(lineDetail('Jacobian & timing diagnostics','h3'));
  panel.append(lineDetail(`${result.sampled_jacobians} sampled configurations · ${result.flagged_samples} flagged near singularity (scaled Jacobian study threshold).`));
  const summary=document.createElement('div');summary.className='rs-planning-bench';
  summary.append(lineDetail(`Preview ${fmt(result.time_comparison.original_preview_s)} s`),lineDetail(`Independent-axis stops ${fmt(result.time_comparison.independent_axis_stops_s)} s`));panel.append(summary);
  const list=document.createElement('div');list.className='rs-planning-list';
  result.operations.forEach(op=>{const e=document.createElement('button');e.textContent=`${op.name} · ${fmt(op.preview_duration_s)} s · ${op.model}${op.limiting_joint?' · J'+op.limiting_joint+' limiting':''}`;
   e.onclick=()=>{selected=op.index;renderNavigator();if(output?.duration_s){position=(output.operations.find(x=>x.index===op.index)?.start_s||0)/output.duration_s;draw();}};list.append(e)});panel.append(list);
  const flagged=result.diagnostics.filter(x=>x.flag==='NEAR_SINGULAR_PROXY').slice(0,8);
  if(flagged.length){panel.append(lineDetail('Sampled near-singularity flags','h4'));
   flagged.forEach(x=>{const b=document.createElement('button');b.className='rs-warning-line';b.textContent=`t=${fmt(x.time_s,2)} s · scaled condition ${formatCondition(x.condition_number)} · min σ ${fmt(x.smallest_scaled_singular_value,5)}`;
    b.onclick=()=>{if(output?.duration_s){position=x.time_s/output.duration_s;draw();}};panel.append(b)})}
  else panel.append(lineDetail('No sampled Jacobian exceeded the illustrative flag thresholds. This does not prove singularity-free operation.'));
  toast(`Jacobian/timing study complete · ${result.flagged_samples} sampled flags; not OEM-calibrated.`);
 }catch(e){panel.replaceChildren(lineDetail(e.message));toast(e.message,true)}finally{button.disabled=false}}
async function planMoveJ(){if(!station)return;
 const op=station.instructions[selected];if(op?.type!=='MoveJ'){toast('Select a MoveJ in the Program navigator. MoveL geometry will not be rerouted.',true);navPanel('program');return}
 const version=planningVersion, index=selected,panel=el('rsPathPanel'),button=el('rsPlanRun');
 button.disabled=true;panel.replaceChildren(lineDetail('Checking endpoints and searching sampled proxy-clear MoveJ routes…'));
 try{const result=await endpoint('/api/v1/robot-studio/plan-movej',{station,instruction_index:index,
  iterations:Number(el('rsPlanIterations').value),tries:Number(el('rsPlanTries').value),seed:Number(el('rsPlanSeed').value)});
  if(version!==planningVersion){toast('Discarded stale route results after a station edit.',true);return;}
  pathEvidence=result;panel.replaceChildren(lineDetail(`MoveJ study / ${result.instruction_name}`,'h3'));
  panel.append(lineDetail(`Result: ${result.status} · Direct path: ${result.direct_proxy_status} · Start: ${result.start_proxy_status} · Goal: ${result.goal_proxy_status}.`));
  if(!result.candidate_routes.length)panel.append(lineDetail('No sampled proxy-clear route found within this finite search budget; this is not proof a path is impossible.'));
  for(const r of result.candidate_routes){const card=document.createElement('div');card.className='rs-route-option';
    const strong=document.createElement('strong');strong.textContent=`${r.strategy} · ${fmt(r.estimated_stop_go_s,2)} s assumed`;
    card.append(strong,lineDetail(`${r.waypoints_joints_rad.length} joint waypoints · min clearance ${r.minimum_clearance_mm??'N/A'} mm · joint travel ${fmt(r.joint_length_rad)} rad · ${r.final_screen_poses} verification poses`));
    const apply=document.createElement('button');apply.textContent=r.can_commit?'Apply as editable simulation draft':'Exceeds 16-instruction limit';apply.disabled=!r.can_commit||r.status!=='PROXY_CLEAR_SAMPLED';
    apply.onclick=()=>commitRoute(result,r,version,index);card.append(apply);panel.append(card)}
  panel.append(lineDetail('Routes check uniformly sampled capsules and fixed boxes only; no continuous swept collision or real-controller approval.'));
  toast(`${result.candidate_routes.length} candidate MoveJ routes returned. Station is unchanged until Apply.`);
 }catch(e){panel.replaceChildren(lineDetail(e.message));toast(e.message,true)}finally{button.disabled=false}}
async function commitRoute(result, route,version,index){
 if(version!==planningVersion||selected!==index){toast('Selected instruction or station changed; rerun route planning.',true);return;}
 try{const reply=await endpoint('/api/v1/robot-studio/commit-movej',{station,instruction_index:index,waypoints_joints_rad:route.waypoints_joints_rad});
  if(version!==planningVersion){toast('Route response discarded after station edit.',true);return;}
  station=reply.station;selected=Math.min(index,station.instructions.length-1);renderNavigator();stale();renderSafetyForm();await generate();navPanel('program');await analyzeSafety();
  toast(`Inserted ${reply.added_operations} editable detour instruction(s). Recheck full collision path; simulation only.`);
 }catch(e){toast(e.message,true)}}
async function loadDetourDemo(){try{const d=await endpoint('/api/v1/robot-studio/demo?model=ur10e');
 station=d.station;station.collision_scene={...defaultScene(),obstacles:[{name:'Detour teaching fixture',min_m:[-.656,-.514,.570],max_m:[-.645,-.503,.580]}]};
 saved=null;selected=0;el('rsStationName').textContent='Workcell / MoveJ Detour Demo';renderNavigator();renderFrames();stale();renderSafetyForm();await generate();navPanel('planning');
 toast('Loaded constrained fixture blocking the first MoveJ between clear endpoints. Select Find MoveJ alternatives.');
 }catch(e){toast(e.message,true)}}
function drawFixtureBox(box){const l=box.min_m,h=box.max_m;const vertices=[[l[0],l[1],l[2]],[h[0],l[1],l[2]],[h[0],h[1],l[2]],[l[0],h[1],l[2]],
 [l[0],l[1],h[2]],[h[0],l[1],h[2]],[h[0],h[1],h[2]],[l[0],h[1],h[2]]];
 for(let i=0;i<4;i++){line(vertices[i],vertices[(i+1)%4],'#ed935f',1.5,[4,3]);line(vertices[i+4],vertices[(i+1)%4+4],'#ed935f',1.5,[4,3]);line(vertices[i],vertices[i+4],'#ed935f',1.5,[4,3])}}

function projection(q){let x=q.x+.2,y=q.y+.15,z=q.z-.35;
 let cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
 let xx=cy*x-sy*y,yy=sy*x+cy*y;let dep=sp*yy+cp*z,v=cp*yy-sp*z;
 let sc=530*zoom/(2.8+.18*dep);return [canvas.clientWidth*.50+xx*sc,canvas.clientHeight*.58-v*sc,dep];}
function line(p,q,color,width=2,dashes=[]){let [a,b]=projection(point3(p)),[c,d]=projection(point3(q));ctx.save();ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineCap='round';ctx.setLineDash(dashes);ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,d);ctx.stroke();ctx.restore()}
function dot(p,c,r=5){let [x,y]=projection(point3(p));ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);ctx.fill()}
function drawAxes(p,size=.12){line(p,[p[0]+size,p[1],p[2]],'#df8274',2.2);line(p,[p[0],p[1]+size,p[2]],'#7ee2ab',2.2);line(p,[p[0],p[1],p[2]+size],'#7bbbe7',2.2)}
function atTime(){if(!output?.trajectory?.length)return null;let t=Math.max(0,Math.min(output.duration_s,position*output.duration_s));const route=output.trajectory;let i=0;while(i<route.length-2&&route[i+1].t_s<t)i++;let a=route[i],b=route[Math.min(i+1,route.length-1)],f=b.t_s>a.t_s?Math.min(1,Math.max(0,(t-a.t_s)/(b.t_s-a.t_s))):0;
 let pts=a.link_points_world_m.map((v,j)=>v.map((x,k)=>x+(b.link_points_world_m[j][k]-x)*f));let tcp=a.tcp_world_m.map((x,j)=>x+(b.tcp_world_m[j]-x)*f);return {pts,tcp,t};}
function draw(){if(!station)return;let dpr=Math.min(2,window.devicePixelRatio||1),w=canvas.clientWidth,h=canvas.clientHeight;if(w<1||h<1)return;canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
 const gridz=0;for(let k=-7;k<=7;k++){let f=k*.2;line([f,-1.5,gridz],[f,1.3,gridz],'#244154',.75);line([-1.5,f,gridz],[1.3,f,gridz],'#244154',.75)}drawAxes([0,0,0],.25);
 for(const box of (station?.collision_scene?.obstacles||[]))drawFixtureBox(box);
 if(reachEvidence&&cloudVisible){for(const p of reachEvidence.points)dot(p.tcp_world_m,p.state==='CLEAR_PROXY'?'#46c9ba':'#dc7464',2.7)}
 let state=atTime();
 if(output?.trajectory){const p=output.trajectory;for(let j=1;j<p.length;j++){
 const a=p[j-1],b=p[j],color=b.motion_type==='MoveJ'?'#6dd0ed':b.motion_type==='MoveL'?'#32e3be':'#a6b8c4';line(a.tcp_world_m,b.tcp_world_m,color,2.5,b.motion_type==='MoveJ'?[5,4]:[])}
 dot(p[p.length-1].tcp_world_m,'#f8cd81',8);}
 const target=selectedTCP();if(target){dot(target,'#ffe194',11);ctx.fillStyle='#ffdb88';ctx.font='bold 11px Segoe UI';let [xt,yt]=projection(point3(target));ctx.fillText('SELECTED TCP',xt+15,yt-12);}
 if(state){const pts=state.pts;
 // The articulated hierarchy comes from FK link points, not rigged manufacturer CAD.
 for(let j=1;j<pts.length;j++){line(pts[j-1],pts[j],'#142536',21-j*.7);line(pts[j-1],pts[j],j<=3?'#e1e8ee':'#a8b9c8',14-j*.55);}
 pts.forEach((p,j)=>{dot(p,j===0?'#db7c55':'#f0a557',j===0?10:7)});dot(state.tcp,'#fbf5d5',8);drawAxes(state.tcp,.12);
 el('rsTCP').textContent=state.tcp.map(x=>fmt(x*1000,0)).join(' / ')+' mm';
 }else{el('rsTCP').textContent='—';}
 const tm=output?position*output.duration_s:0;el('rsTime').textContent=`${fmt(tm)} / ${fmt(output?.duration_s||0)} s`;el('rsScrub').value=Math.round(position*1000);
 ctx.fillStyle='#90abba';ctx.font='11px Segoe UI, sans-serif';ctx.fillText('DH PROXY · CAPSULE/BOX CLEARANCE IS SAMPLED · NO OEM CAD CERTIFICATION',15,h-34);
}
function anim(ms){if(last&&playing&&output){position+=((ms-last)/1000)*Number(el('rsPlaybackSpeed').value)/Math.max(output.duration_s,.01);if(position>=1){position=1;playing=false;el('rsPlay').textContent='↺'}draw()}last=ms;requestAnimationFrame(anim)}
canvas.addEventListener('pointerdown',e=>{
 const target=selectedTCP(),at=target?projection(point3(target)):null,box=canvas.getBoundingClientRect();
 let mouse=[e.clientX-box.left,e.clientY-box.top];
 if(dragMode!=='orbit'&&at&&Math.hypot(at[0]-mouse[0],at[1]-mouse[1])<23){
  drag={kind:'target',last:mouse,start:station.instructions[selected].target_pose.translation_m.slice(),target};
  canvas.classList.add('target-dragging');
 }else{drag={kind:'orbit',last:[e.clientX,e.clientY]}}
 canvas.setPointerCapture(e.pointerId);
});
canvas.addEventListener('pointermove',e=>{
 if(!drag)return;
 if(drag.kind==='target'){
  const box=canvas.getBoundingClientRect();let delta=[e.clientX-box.left-drag.last[0],e.clientY-box.top-drag.last[1]];
  const w=station.work_frame,initial=drag.target,center=projection(point3(initial));
  const a=rotateFrame(w,[1,0,0]),b=rotateFrame(w,[0,1,0]),z=rotateFrame(w,[0,0,1]);
  const screen=v=>{const r=projection(point3(v.map((x,i)=>x+initial[i])));return [r[0]-center[0],r[1]-center[1]]};
  let d=[0,0,0];
  if(dragMode==='xy'){
   const u=screen(a),v=screen(b),det=u[0]*v[1]-u[1]*v[0];
   if(Math.abs(det)<3){toast('XY dragging unavailable from this camera angle. Orbit the view first.',true);return}
   d[0]=(delta[0]*v[1]-delta[1]*v[0])/det;d[1]=(u[0]*delta[1]-u[1]*delta[0])/det;
  }else{
   const u=screen(z),norm=u[0]*u[0]+u[1]*u[1];
   if(norm<9){toast('Z dragging unavailable from this camera angle. Orbit the view first.',true);return}
   d[2]=(delta[0]*u[0]+delta[1]*u[1])/norm;
  }
  station.instructions[selected].target_pose.translation_m=drag.start.map((x,i)=>Math.round(Math.max(-2.5,Math.min(2.5,x+d[i]))/.005)*.005);
  draw();
 }else{
  yaw+=(e.clientX-drag.last[0])*.008;pitch=Math.max(-1.2,Math.min(1.2,pitch+(e.clientY-drag.last[1])*.008));drag.last=[e.clientX,e.clientY];top=false;el('rsCameraCaption').textContent='FREE ORBIT';draw();
 }
});
const finishDrag=()=>{if(drag?.kind==='target'){renderInspector();stale();toast('TCP target moved in workpiece coordinates. Regenerate to recompute 6D IK and motion.')}drag=null;canvas.classList.remove('target-dragging')};
canvas.addEventListener('pointerup',finishDrag);canvas.addEventListener('pointercancel',finishDrag);
canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.6,Math.min(3.1,zoom*(e.deltaY>0?.93:1.075)));draw()},{passive:false});window.addEventListener('resize',draw);
function setup(){
 document.querySelectorAll('[data-nav]').forEach(b=>b.onclick=()=>navPanel(b.dataset.nav));document.querySelectorAll('[data-frame]').forEach(b=>b.onclick=()=>framePanel(b.dataset.frame));
 el('rsPlanDiagnostics').onclick=analyzeDiagnostics;el('rsPlanDiagnosticsInline').onclick=analyzeDiagnostics;el('rsPlanRun').onclick=planMoveJ;el('rsPlanRunInline').onclick=planMoveJ;el('rsDetourDemo').onclick=loadDetourDemo;
 el('rsCheckSafety').onclick=analyzeSafety;el('rsReachCloud').onclick=generateReachCloud;el('rsShowCloud').onclick=()=>{cloudVisible=!cloudVisible;el('rsShowCloud').classList.toggle('rs-mode-active',cloudVisible);draw()};el('rsAddBox').onclick=()=>addFixture(false);el('rsDemoBox').onclick=()=>addFixture(true);
 el('rsModel').onchange=()=>loadDemo(el('rsModel').value);el('rsNew').onclick=()=>loadDemo(el('rsModel').value);el('rsGenerate').onclick=generate;el('rsSolve').onclick=solveSelected;el('rsSave').onclick=saveStation;el('rsExport').onclick=exportJson;
 el('rsAddJoint').onclick=()=>add('MoveJ');el('rsAddLinear').onclick=()=>add('MoveL');el('rsAddWait').onclick=()=>add('Wait');el('rsRefreshLibrary').onclick=refreshLibrary;
 el('rsDelete').onclick=()=>mutate(()=>{if(station.instructions.length===1){toast('A station needs at least one instruction.',true);return}station.instructions.splice(selected,1)});
 el('rsMoveUp').onclick=()=>mutate(()=>{if(selected>0){[station.instructions[selected-1],station.instructions[selected]]=[station.instructions[selected],station.instructions[selected-1]];selected--}});
 el('rsMoveDown').onclick=()=>mutate(()=>{if(selected<station.instructions.length-1){[station.instructions[selected+1],station.instructions[selected]]=[station.instructions[selected],station.instructions[selected+1]];selected++}});
 el('rsDragXY').onclick=()=>changeDragMode('xy');el('rsDragZ').onclick=()=>changeDragMode('z');
 el('rsFit').onclick=()=>{yaw=-.78;pitch=.39;zoom=1.65;top=false;el('rsCameraCaption').textContent='ISOMETRIC';draw()};el('rsTop').onclick=()=>{top=!top;yaw=top?0:-.78;pitch=top?0:.39;el('rsCameraCaption').textContent=top?'TOP':'ISOMETRIC';draw()};
 el('rsStart').onclick=()=>{position=0;playing=false;el('rsPlay').textContent='▶';draw()};el('rsEnd').onclick=()=>{position=1;playing=false;el('rsPlay').textContent='↺';draw()};
 el('rsPlay').onclick=()=>{if(!output)return;if(position>=1)position=0;playing=!playing;el('rsPlay').textContent=playing?'Ⅱ':'▶';draw()};el('rsScrub').oninput=e=>{position=Number(e.target.value)/1000;playing=false;el('rsPlay').textContent='▶';draw()};
 requestAnimationFrame(anim);loadDemo('ur10e');
}
setup();
})();
