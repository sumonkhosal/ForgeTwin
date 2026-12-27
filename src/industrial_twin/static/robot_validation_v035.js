/* ForgeTwin v0.35 — proprietary-brand-free, industrial desktop-style simulation UI.
   Controller/hardware interactions intentionally unsupported. */
'use strict';
(()=>{
const $=id=>document.getElementById(id), deep=x=>JSON.parse(JSON.stringify(x));
const canvas=$('robotCanvas'), context=canvas.getContext('2d');
let station=null, report=null, sim=null, selected=0, selectedInspector='target';
let saved=null, playing=false, elapsed=0, lastFrame=0, speed=1, rotation=-0.72, elevation=.48;
let zoom=1.1, top=false, showPath=true, pointer=null, treeCollapsed=false, workVersion=0;
let notice='Loading robot study…', activity=[], libraryOpen=false;
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x)), fmt=(x,n=2)=>x===null||x===undefined?'—':Number(x).toFixed(n);
const mm=x=>fmt(x*1000,1), degrees=x=>fmt(x*180/Math.PI,1);
async function api(path,obj){const opts=obj===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)};
 const res=await fetch(path,opts), value=await res.json();if(!res.ok)throw Error(value.error||`HTTP ${res.status}`);return value;}
function log(message,type='INFO'){notice=message;activity.unshift({message,type});activity=activity.slice(0,60);$('statusLine').textContent=message;
 $('logMessages').replaceChildren(...activity.map(a=>{const row=document.createElement('div');row.textContent=`[${a.type}] ${a.message}`;if(a.type==='ERROR')row.style.color='#ff9298';return row}));}
function click(id,fn){$(id).addEventListener('click',()=>{Promise.resolve().then(fn).catch(e=>log(e.message,'ERROR'))})}
function markStale(reason){workVersion++;playing=false;report=null;sim=null;elapsed=0;$('btnPlayBottom').textContent='▶';$('headerState').textContent='STALE MODEL';$('analysisStatus').textContent='Review required';$('analysisReason').textContent='Parameters changed. Re-run validation.';
 $('analysisState').className='analysis-state warn';$('metricTime').textContent='—';$('metricClearance').textContent='—';$('metricContacts').textContent='—';$('metricSingular').textContent='—';$('traceHash').textContent='Station changed';$('problemList').replaceChildren();$('problemBadge').textContent='0';$('dockNote').textContent='Validation stale';$('instructionAnalysis').replaceChildren();
 $('instructionTimeline').replaceChildren();$('timeSeek').value=0;$('timeNow').textContent='00:00.00';$('timeTotal').textContent='00:00.00';log(reason);refreshTree();renderCanvas();}
function loadSceneFixture(){station.collision_scene ||= {obstacles:[],link_radius_m:.035,tool_radius_m:.02,safety_margin_m:.01,self_collision:true,max_step_rad:.05,floor_z_m:null};return station.collision_scene}
function addFixture(){const scene=loadSceneFixture();if(scene.obstacles.length){scene.obstacles=[];log('Demonstration fixture removed; environment is incomplete.');}
 else{scene.obstacles=[{name:'Teaching fixture',min_m:[-.85,-.75,-.08],max_m:[.25,.3,.6]}];scene.floor_z_m=-.45;log('Teaching fixture added. Expected: possible proxy contact.');}
 markStale('Fixture configuration changed; regenerate before interpreting clearance.');showInspector('validation');refreshInspector();}
async function loadDemo(model='ur10e',withFixture=true){playing=false;const response=await api('/api/v1/robot-studio/demo?model='+encodeURIComponent(model));
 station=response.station||response;selected=0;saved=null;station.collision_scene=station.collision_scene||{obstacles:[],link_radius_m:.035,tool_radius_m:.02,safety_margin_m:.01,self_collision:true,max_step_rad:.05,floor_z_m:null};
 if(withFixture){station.collision_scene.obstacles=[{name:'Teaching fixture',min_m:[-.85,-.75,-.08],max_m:[.25,.3,.6]}];station.collision_scene.floor_z_m=-.45;}
 $('modelSelect').value=station.model;$('stationTitle').textContent=station.model.toUpperCase()+' Cell 01';
 markStale('Loaded a reference UR-class program; simulation remains unverified.');refreshInspector();await runValidation();}
function selectedOp(){return station?.instructions?.[selected]||null}
function refreshTree(){if(!station)return;$('modelTree').textContent=station.model.toUpperCase()+' class';$('modelSelect').value=station.model;
 $('fixtureCount').textContent=(station.collision_scene?.obstacles||[]).length;$('instructionCount').textContent=station.instructions.length;
 const container=$('instructionTree');container.replaceChildren();station.instructions.forEach((op,index)=>{
 const button=document.createElement('button');button.className=(selected===index?'selected ':'')+(report?.instructions?.[index]?.status==='ERROR'?'critical':'');
 const ico=document.createElement('span');ico.className='op-ind '+(op.type==='Wait'?'wait':'');ico.textContent=op.type==='MoveJ'?'J':op.type==='MoveL'?'L':'◷';
 const desc=document.createElement('div');desc.style.minWidth='0';const strong=document.createElement('strong');strong.textContent=`${String(index+1).padStart(2,'0')}  ${op.name}`;
 const small=document.createElement('small');small.textContent=op.type==='MoveJ'?'Joint-space motion':op.type==='MoveL'?'Cartesian TCP motion':'Programmed dwell';desc.append(strong,small);button.append(ico,desc);
 button.setAttribute('role','option');button.setAttribute('aria-selected',String(selected===index));button.onclick=()=>{selected=index;refreshTree();refreshInspector();focusOperation(index);};container.append(button);
 });$('treeStruct').style.display=treeCollapsed?'none':'';
}
function showInspector(key){selectedInspector=key;document.querySelectorAll('[data-inspector]').forEach(b=>b.classList.toggle('active',b.dataset.inspector===key));
 ['target','station','validation'].forEach(n=>$(n+'Panel').classList.toggle('active',n===key));refreshInspector();}
function numberField(label,value,commit,{unit='',min=-999999,max=999999,step=.1}={}){const block=document.createElement('label');block.className='field-wide';block.textContent=label+(unit?` (${unit})`:'');
 const input=document.createElement('input');input.type='number';input.min=min;input.max=max;input.step=step;input.value=Number(value.toFixed(4));input.addEventListener('change',()=>{
  const next=Number(input.value);if(input.value===''||!Number.isFinite(next)||next<min||next>max){log(`Invalid ${label}`,'ERROR');input.value=value;return;}commit(next);});block.append(input);return block;}
function vectorBlock(label,keys,vals,commit,scale=1){const block=document.createElement('div');block.className='field-block';const title=document.createElement('div');title.className='field-title';title.textContent=label;
 const grid=document.createElement('div');grid.className='field-grid';const inputs=[];keys.forEach((k,i)=>{const item=document.createElement('label');item.textContent=k;const el=document.createElement('input');el.type='number';el.step=1;el.value=fmt(vals[i]*scale,2);el.min=-6000;el.max=6000;item.append(el);grid.append(item);inputs.push(el);
 el.addEventListener('change',()=>{const data=inputs.map(n=>Number(n.value)/scale);if(inputs.some(n=>n.value==='')||data.some(n=>!Number.isFinite(n))){log('Enter finite coordinates','ERROR');return;}commit(data)});
 });block.append(title,grid);return block;}
function refreshInspector(){if(!station)return;const op=selectedOp();if(!op)return;$('selectedTitle').textContent=op.name;$('selectedType').textContent=op.type==='MoveJ'?'Joint target / six axes':op.type==='MoveL'?'Linear TCP target / six dimensions':'Timed stop';
 const target=$('targetFields');target.replaceChildren();const name=numberField;const title=document.createElement('div');title.className='field-title';title.textContent='INSTRUCTION PARAMETERS';target.append(title);
 target.append(numberField('Instruction index',selected+1,()=>{},{min:1,max:station.instructions.length,step:1}));target.lastElementChild.querySelector('input').disabled=true;
 if(op.type==='MoveJ'){
 if(op.target_joints_rad)target.append(vectorBlock('Joint positions · degrees',['J1','J2','J3','J4','J5','J6'],op.target_joints_rad,v=>{op.target_joints_rad=v;markStale('Joint target modified');},180/Math.PI));
 else target.append(vectorBlock('Target TCP · position in mm',['X','Y','Z'],op.target_pose.translation_m,v=>{op.target_pose.translation_m=v;markStale('Joint target pose modified');},1000));
 target.append(numberField('Joint speed',op.speed_rad_s,v=>{op.speed_rad_s=v;markStale('Joint speed modified')},{unit:'rad/s',min:.05,max:2,step:.05}));
 } else if(op.type==='MoveL'){
 target.append(vectorBlock('Position · mm',['X','Y','Z'],op.target_pose.translation_m,v=>{op.target_pose.translation_m=v;markStale('TCP target modified');},1000));
 target.append(vectorBlock('Orientation · degrees',['Rx','Ry','Rz'],op.target_pose.rpy_deg,v=>{op.target_pose.rpy_deg=v;markStale('TCP orientation modified');},1));
 target.append(numberField('Linear speed',op.speed_m_s,v=>{op.speed_m_s=v;markStale('TCP speed modified')},{unit:'m/s',min:.005,max:.5,step:.01}));
 } else{target.append(numberField('Dwell',op.seconds,v=>{op.seconds=v;markStale('Dwell modified')},{unit:'seconds',min:0,max:45,step:.1}));}
 const a=document.createElement('div');a.className='properties-actions';const b=document.createElement('button');b.textContent='↻ Regenerate';b.onclick=generatePreview;a.append(b);target.append(a);
 const frame=$('framePick').value||'base_frame';const frm=$('frameFields');frm.replaceChildren();frm.append(vectorBlock('Translation · mm',['X','Y','Z'],station[frame].translation_m,v=>{station[frame].translation_m=v;markStale('Reference frame changed')},1000));frm.append(vectorBlock('Orientation · degrees',['Rx','Ry','Rz'],station[frame].rpy_deg,v=>{station[frame].rpy_deg=v;markStale('Frame orientation changed')},1));
 const sc=loadSceneFixture();const sceneHost=$('sceneFields');sceneHost.replaceChildren();sceneHost.append(numberField('Clearance warning margin',sc.safety_margin_m*1000,v=>{sc.safety_margin_m=v/1000;$('sceneMargin').value=v;markStale('Collision margin changed')},{unit:'mm',min:0,max:150,step:1}));
 sceneHost.append(numberField('Link capsule radius',sc.link_radius_m*1000,v=>{sc.link_radius_m=v/1000;markStale('Proxy radius changed')},{unit:'mm',min:3,max:150,step:1}));
 const fixture=sc.obstacles?.[0];if(fixture){sceneHost.append(vectorBlock('Fixture lower bound · mm',['X min','Y min','Z min'],fixture.min_m,v=>{fixture.min_m=v;markStale('Fixture changed')},1000));sceneHost.append(vectorBlock('Fixture upper bound · mm',['X max','Y max','Z max'],fixture.max_m,v=>{fixture.max_m=v;markStale('Fixture changed')},1000));}
 const c=document.createElement('div');c.className='properties-actions';const toggle=document.createElement('button');toggle.textContent=fixture?'× Remove fixture':'+ Insert teaching fixture';toggle.onclick=addFixture;c.append(toggle);sceneHost.append(c);
}
function focusOperation(index){if(!sim)return;const op=sim.operations.find(o=>o.index===index);if(op){elapsed=op.start_s;playing=false;updatePlayback();renderCanvas()}}
function addOperation(type){if(!station)return;if(station.instructions.length>=16){log('Maximum 16 instructions','ERROR');return;}
 const current=selectedOp();let obj;if(type==='MoveJ')obj={type,name:'MoveJ · new',target_joints_rad:[...station.start_joints_rad],speed_rad_s:.8};
 else if(type==='MoveL')obj={type,name:'MoveL · new',target_pose:deep(current?.target_pose||{translation_m:[-.55,-.45,.35],rpy_deg:[180,0,90]}),speed_m_s:.1};
 else obj={type:'Wait',name:'Wait · dwell',seconds:.6};
 station.instructions.splice(selected+1,0,obj);selected++;markStale('New instruction added');refreshInspector();showInspector('target');}
function moveSelected(dir){const target=selected+dir;if(!station||target<0||target>=station.instructions.length)return;
 [station.instructions[selected],station.instructions[target]]=[station.instructions[target],station.instructions[selected]];selected=target;markStale('Instruction order changed');refreshInspector();}
function deleteSelected(){if(!station)return;if(station.instructions.length<=1){log('At least one instruction is required','ERROR');return;}
 station.instructions.splice(selected,1);selected=clamp(selected,0,station.instructions.length-1);markStale('Instruction removed');refreshInspector();}
async function generatePreview(){if(!station)return;const version=workVersion;playing=false;setBusy(true);try{const result=await api('/api/v1/robot-studio/preview',station);
 if(version!==workVersion)return;sim=result;report=null;elapsed=0;$('timeTotal').textContent=clock(sim.duration_s);$('headerState').textContent='PREVIEW ONLY';$('analysisState').className='analysis-state';$('analysisStatus').textContent='Simulation generated';$('analysisReason').textContent='Run validation for collision diagnostics.';
 $('metricTime').textContent=fmt(sim.duration_s,2)+' s';$('sampleCount').textContent=sim.samples+' samples';renderTimeline();updatePlayback();renderCanvas();log('Preview generated; collision review is not yet current.');
 }catch(e){log(e.message,'ERROR')}finally{setBusy(false)}}
async function runValidation(){if(!station)return;const version=workVersion;playing=false;setBusy(true);log('Computing path, proxy collision events and Jacobian diagnostics…');
 try{const result=await api('/api/v1/robot-studio/validate',{station,diagnostic_stride:2});if(version!==workVersion){log('Discarded stale validation result.');return;}
 report=result;sim={trajectory:result.trajectory,operations:result.instructions.filter(o=>o.start_s!==null).map(o=>({index:o.index,name:o.name,type:o.type,start_s:o.start_s,end_s:o.end_s,duration_s:o.duration_s})),duration_s:result.summary.reference_duration_s,samples:result.summary.trajectory_samples};elapsed=0;
 const summary=result.summary,hasError=result.status==='ISSUES_FOUND';$('headerState').textContent=result.status.replaceAll('_',' ');$('analysisState').className='analysis-state '+(hasError?'issues':'warn');
 $('analysisStatus').textContent=hasError?'Issues detected':result.status==='WARNINGS_FOUND'?'Warnings detected':'Review required';$('analysisReason').textContent=hasError?'Review flagged program samples.':'Proxy results cannot approve machine execution.';
 $('metricTime').textContent=fmt(summary.reference_duration_s,2)+' s';$('metricClearance').textContent=summary.min_clearance_mm===null?'N/A':fmt(summary.min_clearance_mm,1)+' mm';$('metricContacts').textContent=summary.contact_samples;$('metricSingular').textContent=summary.singularity_samples;
 $('problemBadge').textContent=result.events.length;$('dockNote').textContent=`${summary.collision_samples} collision samples · ${result.events.length} visible findings`;$('traceHash').textContent='Station SHA256 '+result.station_sha256.slice(0,12);$('sampleCount').textContent=sim.samples+' samples';
 renderProblems();renderInstructionTable();refreshTree();renderTimeline();updatePlayback();renderCanvas();log(`Validation report: ${result.status}, ${summary.contact_samples} proxy contact samples. Never machine-approved.`,hasError?'ERROR':'INFO');
 }catch(e){log(e.message,'ERROR')}finally{setBusy(false)}}
function setBusy(active){$('btnValidate').disabled=active;$('btnGenerate').disabled=active;$('btnValidate').textContent=active?'◇ Checking…':'◇ Validate program';}
function clock(s){const m=Math.floor(Math.max(0,s)/60),sec=(Math.max(0,s)%60).toFixed(2).padStart(5,'0');return String(m).padStart(2,'0')+':'+sec}
function updatePlayback(){if(!sim)return;const duration=sim.duration_s||0;elapsed=clamp(elapsed,0,duration);$('timeNow').textContent=clock(elapsed);$('timeTotal').textContent=clock(duration);$('timeSeek').value=duration?Math.round(elapsed/duration*1000):0;
 $('btnPlayBottom').textContent=playing?'Ⅱ':'▶';$('btnPlay').textContent=playing?'Ⅱ Pause':'▶ Play';$('vpSample').textContent='t = '+fmt(elapsed)+' s';}
function renderTimeline(){const root=$('instructionTimeline');root.replaceChildren();if(!sim)return;
 for(const op of sim.operations){const b=document.createElement('button');b.textContent=op.name;b.title=op.name+' · '+fmt(op.duration_s)+' s';b.className=(op.type==='Wait'?'wait ':'')+(selected===op.index?'active':'');b.style.flexGrow=String(Math.max(1,op.duration_s*5));b.onclick=()=>{selected=op.index;focusOperation(selected);refreshTree();refreshInspector();renderTimeline()};root.append(b);}}
function renderProblems(){const host=$('problemList');host.replaceChildren();for(const issue of report?.events||[]){const b=document.createElement('button');b.className='problem-row';const sev=document.createElement('b');sev.className=issue.severity;sev.textContent=issue.severity;
 const code=document.createElement('span');code.className='problem-code';code.textContent=issue.code.replaceAll('_',' ').slice(0,15);const loc=document.createElement('span');loc.className='problem-loc';loc.textContent=issue.instruction_index===null?'Station':issue.instruction_index===-1?'Start pose':'Instruction '+(issue.instruction_index+1);
 const description=document.createElement('span');description.textContent=issue.message;const time=document.createElement('span');time.className='problem-time';time.textContent=issue.time_s===null?'—':clock(issue.time_s);b.append(sev,code,loc,description,time);b.onclick=()=>{
 if(issue.instruction_index!==null&&issue.instruction_index>=0&&issue.instruction_index<station.instructions.length){selected=issue.instruction_index;refreshTree();refreshInspector()};
 if(issue.time_s!==null)elapsed=issue.time_s;playing=false;updatePlayback();renderTimeline();renderCanvas();};host.append(b);
 }if(!report?.events.length){const p=document.createElement('p');p.className='dock-empty';p.textContent='No individual issues found in sampled evidence. Unmodeled physical risks still require engineering review.';host.append(p);}}
function renderInstructionTable(){const host=$('instructionAnalysis');host.replaceChildren();if(!report)return;const table=document.createElement('table');
 const headings=['#','Instruction','Type','Start s','Duration s','Diagnostic','Findings'];const tr=document.createElement('tr');headings.forEach(h=>{const th=document.createElement('th');th.textContent=h;tr.append(th)});const thead=document.createElement('thead');thead.append(tr);table.append(thead);const tbody=document.createElement('tbody');
 for(const op of report.instructions){const row=document.createElement('tr');[op.index+1,op.name,op.type,fmt(op.start_s),fmt(op.duration_s),op.status,op.issue_count].forEach(val=>{const cell=document.createElement('td');cell.textContent=val;row.append(cell)});row.style.cursor='pointer';row.onclick=()=>{selected=op.index;focusOperation(op.index);refreshTree();refreshInspector()};tbody.append(row)}table.append(tbody);host.append(table);}
function showDock(tab){document.querySelectorAll('[data-dock]').forEach(b=>b.classList.toggle('active',b.dataset.dock===tab));for(const key of ['problems','instructions','console'])$(key+'Dock').classList.toggle('active',key===tab)}
function download(){if(!report){log('Run validation before exporting evidence.','ERROR');return;}const record={report,station,export_notice:'Simulation-only. Not approved for robot control.'};const blob=new Blob([JSON.stringify(record,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='ForgeTwin_v035_Program_Validation.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);log('Exported unverified program evidence to JSON.');}
async function refreshLibrary(){const host=$('stationLibrary');host.textContent='Loading local stations…';try{const r=await api('/api/v1/robot-studio/library');host.replaceChildren();for(const entry of r.stations){const b=document.createElement('button');b.textContent=`▣ ${entry.name} · r${entry.revision}`;b.onclick=async()=>{try{const x=await api('/api/v1/robot-studio/library/get?id='+encodeURIComponent(entry.id));station=x.station;selected=0;saved={id:x.id,name:x.name,revision:x.revision};$('stationTitle').textContent=x.name;markStale('Saved station loaded.');refreshInspector();await runValidation();}catch(e){log(e.message,'ERROR')}};host.append(b)}if(!r.stations.length)host.textContent='No saved stations yet';}
 catch(e){host.textContent='Local library unavailable';log(e.message,'ERROR')}}
async function saveStation(){if(!station)return;const name=window.prompt('Save local robot station as:',saved?.name||`${station.model.toUpperCase()} — Workcell 01`);if(name===null)return;
 try{const value=await api('/api/v1/robot-studio/library/save',{id:saved?.id,name,expected_revision:saved?.revision||0,station});saved={id:value.id,name:value.name,revision:value.revision};$('stationTitle').textContent=value.name;log('Station saved locally · revision '+value.revision);refreshLibrary();}catch(e){log(e.message,'ERROR')}}
// 3D canvas is a projection of the model-provided articulated link chain.
// Visual geometry is NOT exact robot mesh geometry or collision truth.
function resize(){const rect=canvas.getBoundingClientRect();if(rect.width<10||rect.height<10)return;const dpr=Math.min(window.devicePixelRatio||1,2);canvas.width=Math.floor(rect.width*dpr);canvas.height=Math.floor(rect.height*dpr);context.setTransform(dpr,0,0,dpr,0,0);renderCanvas()}
function project(point){const w=canvas.clientWidth,h=canvas.clientHeight;const scale=Math.min(w/2.2,h/1.65)*zoom;const ang=rotation,e=top?1.56:elevation;
 const x=point[0],y=point[1],z=point[2];const lateral=x*Math.cos(ang)-y*Math.sin(ang);const depth=x*Math.sin(ang)+y*Math.cos(ang);
 return [w*.52+lateral*scale,h*.72+(depth*Math.sin(e)-z*Math.cos(e))*scale];}
function line3(a,b,color,width=1,dash=[]){const p=project(a),q=project(b);context.beginPath();context.setLineDash(dash);context.moveTo(...p);context.lineTo(...q);context.lineWidth=width;context.strokeStyle=color;context.stroke();context.setLineDash([])}
function drawGround(){const grid=1.5;for(let i=-7;i<=7;i++){const v=i*.2;line3([-grid,v,0],[grid,v,0],'#a5c2e91d',1);line3([v,-grid,0],[v,grid,0],'#a5c2e91d',1)}
 line3([0,0,0],[.23,0,0],'#ff747b',2.6);line3([0,0,0],[0,.23,0],'#68dba8',2.6);line3([0,0,0],[0,0,.23],'#78b4ff',2.6);}
function drawBox(box){const a=box.min_m,b=box.max_m,v=[[a[0],a[1],a[2]],[b[0],a[1],a[2]],[b[0],b[1],a[2]],[a[0],b[1],a[2]],[a[0],a[1],b[2]],[b[0],a[1],b[2]],[b[0],b[1],b[2]],[a[0],b[1],b[2]]];
 const faces=[[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7],[4,5,6,7]];for(const [n,face]of faces.entries()){const points=face.map(i=>project(v[i]));context.beginPath();context.moveTo(...points[0]);for(const p of points.slice(1))context.lineTo(...p);context.closePath();context.fillStyle=['#c7873d48','#e7a54f52','#eec27935','#af673d4b','#f0c1673b'][n];context.fill()}
 for(let i=0;i<4;i++){line3(v[i],v[(i+1)%4],'#e8b873a6',1);line3(v[i+4],v[(i+1)%4+4],'#f3cc81cf',1);line3(v[i],v[i+4],'#e7b06db0',1)}
 const center=project([(a[0]+b[0])/2,(a[1]+b[1])/2,b[2]]);context.fillStyle='#f5d29c';context.font='11px Segoe UI';context.textAlign='center';context.fillText(box.name,center[0],center[1]-9)}
function traceAt(t){const track=sim?.trajectory;if(!track?.length)return null;if(t<=track[0].t_s)return track[0];let low=0,hi=track.length-1;while(low<hi){const mid=Math.floor((low+hi)/2);if(track[mid].t_s<t)low=mid+1;else hi=mid;}const b=track[low],a=track[Math.max(0,low-1)];if(a===b||b.t_s===a.t_s)return b;const f=clamp((t-a.t_s)/(b.t_s-a.t_s),0,1);return {...b,link_points_world_m:b.link_points_world_m.map((p,i)=>p.map((v,j)=>a.link_points_world_m[i][j]*(1-f)+v*f)),tcp_world_m:b.tcp_world_m.map((v,i)=>a.tcp_world_m[i]*(1-f)+v*f)};}
function drawRobot(sample){if(!sample)return;const links=sample.link_points_world_m||[];if(!links.length)return;
 const last=links[0];const base=project(last);const floor=project([last[0],last[1],0]);context.save();context.shadowColor='#070d2088';context.shadowBlur=17;context.fillStyle='#233249';context.beginPath();context.ellipse(base[0],floor[1]+7,38,12,0,0,Math.PI*2);context.fill();context.restore();
 for(let i=0;i<links.length-1;i++){const a=project(links[i]),b=project(links[i+1]);const thickness=i<2?27:i<4?22:15;
 context.lineCap='round';context.lineJoin='round';context.beginPath();context.moveTo(...a);context.lineTo(...b);context.lineWidth=thickness+6;context.strokeStyle='#152136';context.stroke();
 context.beginPath();context.moveTo(...a);context.lineTo(...b);context.lineWidth=thickness;const metal=context.createLinearGradient(a[0],a[1],b[0],b[1]);metal.addColorStop(0,'#dce8f2');metal.addColorStop(.5,i%2===0?'#cedce6':'#e7eef4');metal.addColorStop(1,'#748da2');context.strokeStyle=metal;context.stroke();
 context.beginPath();context.moveTo(a[0]-2,a[1]-2);context.lineTo(b[0]-2,b[1]-2);context.lineWidth=thickness*.16;context.strokeStyle='#f7fbff9f';context.stroke();}
 for(let i=0;i<links.length;i++){const [x,y]=project(links[i]);const radius=i===0?14: i<4?12:9;context.beginPath();context.arc(x,y,radius+3,0,Math.PI*2);context.fillStyle='#223d58';context.fill();
 const grad=context.createRadialGradient(x-3,y-5,1,x,y,radius);grad.addColorStop(0,'#ffe2ad');grad.addColorStop(.5,'#e6a14e');grad.addColorStop(1,'#8f562f');context.beginPath();context.arc(x,y,radius,0,Math.PI*2);context.fillStyle=grad;context.fill();context.lineWidth=2;context.strokeStyle='#f9d5a4';context.stroke();
 context.beginPath();context.arc(x,y,Math.max(3,radius*.35),0,Math.PI*2);context.fillStyle='#3b688a';context.fill();}
 const p=project(sample.tcp_world_m);context.beginPath();context.arc(p[0],p[1],5,0,Math.PI*2);context.fillStyle='#47ebf6';context.fill();context.strokeStyle='#e5ffff';context.lineWidth=2;context.stroke();context.font='bold 11px Segoe UI';context.textAlign='left';context.fillStyle='#c9f4ff';context.fillText('TCP',p[0]+10,p[1]-10);
 $('tcpCoords').textContent=sample.tcp_world_m.map(x=>mm(x)).join(' / ')+' mm';}
function drawPaths(){if(!showPath||!sim?.trajectory?.length)return;const points=sim.trajectory;for(let i=1;i<points.length;i++){
 const a=points[i-1],b=points[i];line3(a.tcp_world_m,b.tcp_world_m,b.motion_type==='MoveL'?'#50e5d0a8':'#7ac5f98c',2.2,b.motion_type==='MoveL'?[]:[5,5]);}
 for(const o of sim.operations){const pt=points.findLast(p=>p.instruction_index===o.index);if(!pt)continue;const [x,y]=project(pt.tcp_world_m);context.beginPath();context.arc(x,y,4,0,Math.PI*2);context.fillStyle=o.index===selected?'#ffc566':'#67dbf0';context.fill();context.font='10px Segoe UI';context.textAlign='left';context.fillStyle='#d4e6fc';context.fillText(String(o.index+1),x+8,y-6)}
}
function renderCanvas(){if(!station||!canvas.width)return;const w=canvas.clientWidth,h=canvas.clientHeight;context.clearRect(0,0,w,h);drawGround();for(const obstacle of station.collision_scene?.obstacles||[])drawBox(obstacle);
 drawPaths();drawRobot(traceAt(elapsed));if(!sim){context.font='13px Segoe UI';context.fillStyle='#c4e0f6';context.textAlign='center';context.fillText('Generate or validate a reference robot trajectory',w/2,h*.15)}
}
function nextInstruction(){if(!sim)return;const next=sim.operations.find(op=>op.start_s>elapsed+.0001);elapsed=next?.start_s??sim.duration_s;playing=false;updatePlayback();renderCanvas();}
function startStop(){if(!sim){log('Generate a preview before playback.','ERROR');return;}playing=!playing;lastFrame=0;updatePlayback();}
function frame(now){if(playing&&sim){if(lastFrame)elapsed+=(now-lastFrame)/1000*speed;lastFrame=now;if(elapsed>=sim.duration_s){elapsed=sim.duration_s;playing=false;lastFrame=0}updatePlayback();renderCanvas();}else lastFrame=0;requestAnimationFrame(frame)}
click('btnNew',()=>loadDemo(station?.model||'ur10e',true));click('btnLoad',()=>{libraryOpen=true;$('stationLibrary').scrollIntoView({block:'nearest'});return refreshLibrary()});click('btnSave',saveStation);click('btnExport',download);
click('btnAddJ',()=>addOperation('MoveJ'));click('btnAddL',()=>addOperation('MoveL'));click('btnAddWait',()=>addOperation('Wait'));
click('btnUp',()=>moveSelected(-1));click('btnDown',()=>moveSelected(1));click('btnDelete',deleteSelected);
click('btnGenerate',generatePreview);click('btnValidate',runValidation);click('btnFixture',addFixture);
click('btnPlay',startStop);click('btnPlayBottom',startStop);click('btnStep',nextInstruction);click('btnHome',()=>{elapsed=0;playing=false;updatePlayback();renderCanvas()});click('btnNext',nextInstruction);
click('btnFit',()=>{zoom=1.1;rotation=-.72;elevation=.48;top=false;resize();log('Viewport fitted to reference workcell.');});
click('btnView',()=>{top=!top;renderCanvas();log(top?'Top view':'Isometric view')});click('btnShowPath',()=>{showPath=!showPath;renderCanvas()});click('btnCollapseTree',()=>{treeCollapsed=!treeCollapsed;refreshTree()});click('btnRefresh',refreshLibrary);
$('timeSeek').addEventListener('input',()=>{if(!sim)return;elapsed=sim.duration_s*Number($('timeSeek').value)/1000;playing=false;updatePlayback();renderCanvas()});
$('speedSelect').addEventListener('change',()=>speed=Number($('speedSelect').value));$('modelSelect').addEventListener('change',()=>loadDemo($('modelSelect').value,true).catch(e=>log(e.message,'ERROR')));
$('sceneMargin').addEventListener('change',()=>{if(!station)return;const value=Number($('sceneMargin').value);if(!Number.isFinite(value)||value<0||value>150){log('Margin must be 0–150 mm','ERROR');return;}loadSceneFixture().safety_margin_m=value/1000;markStale('Safety margin changed');refreshInspector();});
$('framePick').addEventListener('change',refreshInspector);document.querySelectorAll('[data-inspector]').forEach(b=>b.addEventListener('click',()=>showInspector(b.dataset.inspector)));
 document.querySelectorAll('[data-dock]').forEach(b=>b.addEventListener('click',()=>showDock(b.dataset.dock)));
canvas.addEventListener('pointerdown',ev=>{pointer={x:ev.clientX,y:ev.clientY,rotation,elevation};canvas.setPointerCapture(ev.pointerId)});
canvas.addEventListener('pointermove',ev=>{if(!pointer)return;rotation=pointer.rotation+(ev.clientX-pointer.x)*.008;elevation=clamp(pointer.elevation+(pointer.y-ev.clientY)*.008,.05,1.48);top=false;renderCanvas()});
canvas.addEventListener('pointerup',()=>pointer=null);canvas.addEventListener('pointercancel',()=>pointer=null);
canvas.addEventListener('wheel',ev=>{ev.preventDefault();zoom=clamp(zoom*(ev.deltaY>0?.90:1.1),.45,3.5);renderCanvas()},{passive:false});
window.addEventListener('resize',resize);if('ResizeObserver' in window)new ResizeObserver(resize).observe($('canvasWrap'));
log('ForgeTwin v0.35 initialized. Reference models only; no robot hardware output.');resize();requestAnimationFrame(frame);
loadDemo('ur10e',true).catch(e=>{log('Could not connect to the local ForgeTwin API: '+e.message,'ERROR');});
})();
