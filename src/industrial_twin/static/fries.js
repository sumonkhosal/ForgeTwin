/* ForgeTwin Foodworks 0.5: locally hosted WebGL + Canvas fallback. All people, vehicles and processes are simulated. */
'use strict';
const $=id=>document.getElementById(id);
const COLOR={white:[.82,.91,.95],silver:[.63,.73,.81],dark:[.08,.16,.22],steel:[.25,.39,.49],navy:[.13,.25,.35],cyan:[.21,.77,.90],mint:[.25,.78,.64],orange:[.96,.48,.17],yellow:[.97,.72,.27],brown:[.52,.32,.14],potato:[.7,.51,.25],red:[.85,.31,.27],pale:[.59,.75,.82],cold:[.28,.53,.79],glass:[.26,.53,.64],green:[.25,.60,.45],wood:[.55,.33,.17],cream:[.85,.71,.49],blue:[.16,.38,.55]};
const state={revision:0,config:null,data:null,view:'world',selected:'receiving',dirty:false,clock:3600,playing:true,speed:1,
 cam:{yaw:.78,pitch:.77,dist:72,target:[0,1.5,0]},cameraView:null,drag:null,move:false,grid:true,eventIndex:0,events:[],lastPoll:0};
let main=null,last=0,renderReady=false,drawCalls=[];
const num=(v,p=1)=>Number(v).toLocaleString('en-GB',{maximumFractionDigits:p,minimumFractionDigits:p});
function notify(msg,bad=false){$('hint').textContent=msg;$('hint').style.color=bad?'#f8ad99':'#bde9ef';clearTimeout(notify.timeout);notify.timeout=setTimeout(()=>{$('hint').textContent='Drag to orbit · Shift-drag to move station · Wheel to zoom · Click to inspect';$('hint').style.color=''},3700)}
function record(message,kind='info'){state.eventIndex++;const line=document.createElement('div');line.className='ev';const tm=document.createElement('time');const s=Math.floor(state.clock);tm.textContent=[Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(x=>String(x).padStart(2,'0')).join(':');let txt=document.createElement('span');txt.textContent=message;if(kind==='warning')txt.style.color='#f2c295';line.append(tm,txt);$('events').prepend(line);while($('events').children.length>16)$('events').lastChild.remove()}
async function get(url){const r=await fetch(url,{cache:'no-store'}),d=await r.json();if(!r.ok)throw Error(d.error||`HTTP ${r.status}`);return d}
async function post(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();if(!r.ok)throw Error(d.error||`HTTP ${r.status}`);return d}
function download(text,name,mime='application/json'){const b=new Blob([text],{type:mime}),a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)}
function exportSceneOBJ(){if(!state.data)return;buildFrame();let parts=['# ForgeTwin Foodworks v0.5 3D demonstration mesh','# All solids synthetic / metres / Y-up','# Not production CAD, no manufacturing specifications'];let index=0;for(const [i,d] of drawCalls.entries()){const v=G[d.shape];if(!v)continue;parts.push('g object_'+i);for(let j=0;j<v.length;j+=6){const xyz=transform(d.m,[v[j],v[j+1],v[j+2]]);parts.push('v '+xyz.map(t=>t.toFixed(5)).join(' '))}for(let j=0;j<v.length/6;j+=3)parts.push(`f ${index+j+1} ${index+j+2} ${index+j+3}`);index+=v.length/6}download(parts.join('\n'),'forgetwin-foodworks-factory.obj','text/plain');record('Synthetic 3D hall geometry exported as OBJ')}
function dirty(){state.dirty=true;$('revision').textContent=`REV ${state.revision} · UNSAVED`;$('revision').style.color='#ecc080'}
function apply(doc){state.revision=doc.revision;state.config=doc.config;state.data=doc;state.dirty=false;$('revision').textContent='REV '+state.revision;$('revision').style.color='';updateAll()}
function selectedStage(){return state.data?.stages.find(s=>s.id===state.selected)}
function pose(id){return state.config?.layout[id]}
function updateAll(){if(!state.data)return;let s=state.data.summary;
 $('out').textContent=num(s.finished_kg_h,0);$('raw').textContent=num(s.raw_kg_h,0);$('workers').textContent=s.assigned_workers;$('yield').textContent=s.raw_to_finished_pct+'%';$('shift').textContent=num(s.finished_kg_per_shift/1000,1);
 $('agvNum').textContent=state.config.forklift_count;$('packcount').textContent=s.bags_per_shift.toLocaleString();
 renderAssets();renderInspector();renderDetails();
}
function renderAssets(){const list=$('assetList');list.replaceChildren();$('assetCount').textContent=state.data.stages.length;for(const st of state.data.stages){const b=document.createElement('button');b.className=st.id===state.selected?'active':'';const dot=document.createElement('span');dot.textContent='◆';const title=document.createElement('b');title.textContent=st.name;title.style.cssText='font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis';const right=document.createElement('small');right.textContent=st.workers+' W';b.append(dot,title,right);b.onclick=()=>select(st.id);list.append(b)}}
function select(id){if(!state.data.stages.some(x=>x.id===id))return;state.selected=id;renderAssets();renderInspector();updateLabels()}
function focus(){const p=pose(state.selected);if(!p)return;state.cameraView=null;state.cam.target=[p.x,1.45,p.z];state.cam.dist=13;state.cam.pitch=.63;notify('Focused on '+selectedStage().name)}
function setView(view){state.view=view;const v={world:['FACTORY WORLD','Frozen French Fries Factory','Potato receiving → grading → thermal processing → freezing → packaging. Navigate the entire simulated hall.'],process:['PROCESS & YIELD','Manufacturing & Material Flow','Adjust grading, cutting, waste assumptions and throughput. Inspect losses across all 18 stations.'],people:['WORKFORCE','Workforce & Shift Planning','Place virtual workers at stations and explore theoretical staffing bottlenecks.'],thermal:['TEMPERATURE & SENSORS','Thermal Controls & Sensor Studio','Inspect synthetic setpoints, alarms, optical checks, RFID and CCTV camera viewpoints.'],logistics:['FLEET & WAREHOUSE','Forklift & Cold-Chain Logistics','Simulated transport missions, pallet demand and segregated vehicle lanes.'],analysis:['SCENARIO COMPARISON','Production What-if Studio','Compare alternate intake, throughput and staffing configurations against the editable draft.']}[view];$('breadcrumb').textContent=v[0];$('heading').textContent=v[1];$('description').textContent=v[2];for(const b of document.querySelectorAll('#nav button'))b.classList.toggle('active',b.dataset.view===view);renderDetails();renderInspector();record('Workspace switched: '+view)}
function inputField(name,label,value,min,max,step,onchange,unit=''){const div=document.createElement('div');div.className='field';const lab=document.createElement('label');lab.textContent=label;const suffix=document.createElement('em');suffix.textContent=unit;lab.append(suffix);const field=document.createElement('input');field.type='number';field.min=min;field.max=max;field.step=step;field.value=value;field.setAttribute('aria-label',label);field.onchange=()=>{const n=Number(field.value);if(!Number.isFinite(n)||n<min||n>max){notify(`${label}: allowed range ${min}–${max}`,true);field.value=value;return}onchange(n);dirty();scheduleEvaluate()};div.append(lab,field);return div}
function title(txt){const div=document.createElement('div');div.className='group-title';div.textContent=txt;return div}
function note(txt,type='hint'){const d=document.createElement('div');d.className=type;d.textContent=txt;return d}
function stat(k,v){const d=document.createElement('div');d.className='rstat';const a=document.createElement('span');a.textContent=k;const b=document.createElement('b');b.textContent=v;d.append(a,b);return d}
function stageField(root,field,label,min,max,step,unit){root.append(inputField(field,label,state.config[field],min,max,step,n=>{state.config[field]=n},unit))}
function workerField(root,id,label){root.append(inputField(id,label,state.config.workers[id],0,12,1,n=>state.config.workers[id]=Math.round(n),'workers'))}
let scheduled=null;
function scheduleEvaluate(){clearTimeout(scheduled);scheduled=setTimeout(()=>evaluate(false),250)}
async function evaluate(withToast=true){try{const doc=await post('/api/v1/fries/evaluate',{config:state.config,time_s:Math.floor(state.clock)});state.data={...doc,revision:state.revision,hall:state.data?.hall||{width_m:60,depth_m:32}};updateAll();if(withToast){notify('Draft scenario recalculated');record('Scenario recalculated (not saved)')}}catch(e){notify(e.message,true);record('Invalid configuration: '+e.message,'warning')}}
async function save(){try{const doc=await post('/api/v1/fries/save',{config:state.config,expected_revision:state.revision});apply(doc);notify('Plant configuration saved');record('Plant revision '+doc.revision+' saved')}catch(e){notify(e.message,true);record('Save failed: '+e.message,'warning')}}
async function discard(){try{apply(await get('/api/v1/fries?time_s='+Math.floor(state.clock)));notify('Reverted to saved configuration')}catch(e){notify(e.message,true)}}
async function reset(){if(!confirm('Reset the food-processing plant parameters and positions to the generic example?'))return;try{apply(await post('/api/v1/fries/reset',{expected_revision:state.revision}));notify('Factory reset');record('Plant reset to initial example')}catch(e){notify(e.message,true)}}
function renderInspector(){if(!state.config||!state.data)return;const root=$('inspector');root.replaceChildren();const st=selectedStage();$('inspectName').textContent=st.name;$('inspectCode').textContent=st.id+' · SYNTHETIC '+st.category.toUpperCase();
 root.append(title('EQUIPMENT STATUS'),stat('Current output',num(st.output_kg_h,1)+' kg/h'),stat('Nominal effective capacity',num(st.capacity_kg_h,0)+' kg/h'),stat('Utilization',num(st.utilization_pct,1)+' %'),stat('Workers',String(st.workers)),stat('Queued feed rate',num(Math.max(0,st.queued_kg_h),1)+' kg/h'));
 if(st.temperature_c!==null)root.append(stat('Virtual temperature',num(st.temperature_c,1)+' °C'));
 root.append(title('STATION LOCATION'));
 const pos=pose(st.id);for(const k of ['x','z','yaw'])root.append(inputField(k,`${k.toUpperCase()} ${k==='yaw'?'rotation':'position'}`,pos[k],k==='x'?-27:k==='z'?-13:-360,k==='x'?27:k==='z'?13:360,k==='yaw'?15:.25,n=>pos[k]=n,k==='yaw'?'°':'m'));
 root.append(title('LOCAL STAFFING'));workerField(root,st.id,'Assigned workers');root.append(note('Every avatar is fictitious. Staffing factors are assumed, not time-and-motion measurements.'));
 if(st.id in state.config.targets_c){root.append(title('THERMAL CONTROLLER'));const ranges={blanch:[60,100],dryer:[35,130],fryer:[120,210],freezer:[-50,-14],coldstore:[-32,-8]};const r=ranges[st.id];root.append(inputField(st.id, 'Temperature setpoint', state.config.targets_c[st.id],r[0],r[1],1,n=>{state.config.targets_c[st.id]=n},'°C'));root.append(note('Temperature response is illustrative. Do not use as HACCP, food-safety or process-control guidance.','warning'))}
 if(st.id==='grade'){root.append(title('SIZE SEGREGATION'));stageField(root,'grade_min_mm','Minimum accepted size',25,85,1,'mm');stageField(root,'grade_max_mm','Maximum accepted size',50,155,1,'mm')}
 if(st.id==='cutter'){root.append(title('CUTTING'));stageField(root,'cut_mm','French-fry strip width',6,20,.5,'mm')}
 if(st.id==='bagger'){root.append(title('PACKING'));stageField(root,'bag_kg','Bag target weight',.5,10,.5,'kg')}
 if(st.id==='coldstore'){root.append(title('FORKLIFT FLEET'));stageField(root,'forklift_count','Virtual forklift count',0,8,1,'vehicles')}
 root.append(title('MODEL EVIDENCE'),note(st.details),note('This station is generic CAD-like geometry. No food-contact design, machinery certificate or vendor model is present.'));
}
function renderDetails(){if(!state.data)return;const d=$('details');d.replaceChildren();const s=state.data.summary;
 if(state.view==='world'){
  const wrap=document.createElement('div');wrap.className='flow';for(const st of state.data.stages){const b=document.createElement('button');b.onclick=()=>{select(st.id);focus()};const h=document.createElement('b');h.textContent=st.name;const sub=document.createElement('small');sub.textContent=num(st.output_kg_h,0)+' kg/h output';b.append(h,sub);wrap.append(b)}d.append(wrap)
 }else if(state.view==='process'){
  const div=document.createElement('div');div.className='minipane';div.append(title('OVERALL PRODUCTION INPUTS'));
  const fields=[['raw_input_kg_h','Raw potato intake',100,15000,100,'kg/h'],['grade_min_mm','Minimum grade size',25,85,1,'mm'],['grade_max_mm','Maximum grade size',50,155,1,'mm'],['cut_mm','Strip cut width',6,20,.5,'mm'],['conveyor_speed_mps','Conveyor speed',.05,2,.05,'m/s'],['belt_width_m','Conveyor width',.4,2.5,.1,'m'],['availability_pct','Nominal availability',20,100,1,'%'],['shift_hours','Shift duration',1,24,1,'h'],['bag_kg','Bag size',.5,10,.5,'kg']];
  const layout=document.createElement('div');layout.style.cssText='display:grid;grid-template-columns:repeat(3,1fr);gap:10px';for(const [key,label,min,max,step,unit] of fields)layout.append(inputField(key,label,state.config[key],min,max,step,n=>state.config[key]=n,unit));div.append(layout);div.append(title('SYNTHETIC POTATO SIZE GRADING'));const grade=state.data.grading;div.append(stat('Undersized potatoes',num(100*grade.small,1)+' % by synthetic mass'),stat('Accepted potatoes',num(100*grade.accepted,1)+' % by synthetic mass'),stat('Oversized potatoes',num(100*grade.large,1)+' % by synthetic mass'));div.append(title('MASS FLOW BY STATION'));
  const t=document.createElement('table');t.className='mini-table';t.innerHTML='<thead><tr><th>Station</th><th>Input kg/h</th><th>Output kg/h</th><th>Queue kg/h</th></tr></thead>';const tb=document.createElement('tbody');for(const st of state.data.stages){const tr=document.createElement('tr');for(const value of [st.name,num(st.input_kg_h,0),num(st.output_kg_h,0),num(st.queued_kg_h,0)]){const td=document.createElement('td');td.textContent=value;tr.append(td)}tb.append(tr)}t.append(tb);div.append(t);div.append(note('Mass-loss assumptions include rejects and evaporation; fryer adds modeled oil mass. Numbers are a steady-state example, not plant measurement.'));d.append(div)
 }else if(state.view==='people'){
  const div=document.createElement('div');div.className='minipane';const r=document.createElement('div');r.className='chips';for(const str of [`${s.assigned_workers} assigned / shift`,`${s.reference_staff} example reference`,`${s.suggested_relief_fte_per_shift} suggested relief`,`${s.staffing_shortfall} station shortfall`]){const v=document.createElement('div');v.className='chip';v.textContent=str;r.append(v)}div.append(r);const t=document.createElement('table');t.className='mini-table';t.innerHTML='<thead><tr><th>Work area</th><th>Assigned</th><th>Example baseline</th></tr></thead>';const b=document.createElement('tbody');for(const st of state.data.stages){const tr=document.createElement('tr');for(const value of [st.name,st.workers,st.minimum_workers]){const td=document.createElement('td');td.textContent=value;tr.append(td)}b.append(tr)}t.append(b);div.append(t);div.append(title('SUPPORT AND QUALITY ROLES'));const supports=document.createElement('div');supports.style.cssText='display:grid;grid-template-columns:repeat(3,1fr);gap:9px';for(const [key,count] of Object.entries(state.config.support_workers))supports.append(inputField(key,key.replaceAll('_',' '),count,0,20,1,n=>state.config.support_workers[key]=Math.round(n),'workers'));div.append(supports);const btn=document.createElement('button');btn.className='btn primary';btn.textContent='Estimate marginal productivity of +5 workers';btn.style.margin='12px';btn.onclick=async()=>{try{const d=await post('/api/v1/fries/staffing',{config:state.config,budget:5});let line='Greedy study: '+num(d.initial_kg_h,0)+' → '+num(d.result_kg_h,0)+' kg/h. '+(d.actions.length?d.actions.map(x=>x.name+' +1').join(', '):'No beneficial added workers under these assumptions.');record(line);notify(line)}catch(e){notify(e.message,true)}};div.append(btn);div.append(note('The model cannot determine legal minimum staffing, real shift breaks, ergonomic load, hygienic zoning or safety coverage without site observations.'));d.append(div)
 }else if(state.view==='thermal'){
  const div=document.createElement('div');div.className='minipane';div.append(title('SIMULATED THERMAL LOOPS'));const t=document.createElement('table');t.className='mini-table';t.innerHTML='<thead><tr><th>Stage</th><th>Target °C</th><th>Virtual °C</th><th>Deviation °C</th></tr></thead>';const tbody=document.createElement('tbody');for(const st of state.data.stages.filter(x=>x.temperature_c!==null)){const tr=document.createElement('tr');for(const v of [st.name,num(st.target_c),num(st.temperature_c),num(st.temperature_c-st.target_c)]){const td=document.createElement('td');td.textContent=v;tr.append(td)}tbody.append(tr)}t.append(tbody);div.append(t);div.append(title('SIMULATED SENSOR RECONCILIATION'));const audit=state.data.sensor_audit;div.append(stat('Camera pallet counter',String(audit.camera_count_pallets)),stat('RFID pallet tags detected',String(audit.rfid_read_pallets)),stat('Deliberate missing RFID reads',String(audit.missing_virtual_rfid_reads)),stat('Virtual scanner ranges',audit.synthetic_laser_ranges_m.join(' / ')+' m'));div.append(note(audit.note,'warning'));div.append(title('SYNTHETIC CCTV VIEWPOINTS'));for(const [id,label,eye,target] of [['intake','Intake camera',[-26,6,-13],[-18,1,-7]],['process','Processing camera',[13,6,-13],[7,1,-5]],['pack','Packing camera',[-12,7,12],[-14,1,2]]]){const b=document.createElement('button');b.className='btn outline';b.textContent=label;b.style.margin='6px';b.onclick=()=>{state.cameraView={eye,target};notify('Simulated camera '+label+' active');record(label+' synthetic camera viewpoint opened')};div.append(b)}div.append(note('Simulated RFID tags identify virtual cartons and pallets; CCTV shows only synthetic scene geometry. No faces or live cameras are processed.'));d.append(div)
 }else if(state.view==='logistics'){
  const div=document.createElement('div');div.className='minipane';div.append(title('PLANNED VEHICLE CAPACITY'));div.append(stat('Forklifts configured',String(state.config.forklift_count)),stat('Demand / shift',num(s.forklift_missions_required_shift)+' pallets'),stat('Illustrative fleet missions / shift',num(s.forklift_missions_available_shift)),stat('Packout',num(s.cartons_per_shift,0)+' cartons'));
  div.append(inputField('forklift_count','Number of forklifts',state.config.forklift_count,0,8,1,n=>state.config.forklift_count=Math.round(n),'vehicles'));
  div.append(inputField('forklift_speed_mps','Max simulated travel speed',state.config.forklift_speed_mps,.1,2,.1,n=>state.config.forklift_speed_mps=n,'m/s'));
  const togg=document.createElement('button');togg.className='btn outline';togg.style.margin='10px 0';togg.textContent=state.config.autonomous_dispatch?'Virtual autonomous dispatch: ON':'Virtual autonomous dispatch: OFF';togg.onclick=()=>{state.config.autonomous_dispatch=!state.config.autonomous_dispatch;dirty();scheduleEvaluate();renderDetails()};div.append(togg);div.append(note('Vehicles follow fixed demonstration lanes. No obstacle avoidance certification, traffic negotiation or real vehicle connection exists.','warning'));d.append(div)
 }else if(state.view==='analysis'){
  const div=document.createElement('div');div.className='minipane';const b=document.createElement('button');b.className='btn primary';b.textContent='Run 5 scenario comparisons';b.onclick=async()=>{try{const study=await post('/api/v1/fries/compare',{config:state.config});showStudy(div,study);record('5 scenario comparisons evaluated')}catch(e){notify(e.message,true)}};div.append(b,note('Comparisons operate on the currently edited configuration; they do not modify the saved factory.'));d.append(div)
 }
 for(const w of state.data.warnings){let n=note(w,'warning');d.append(n)}
}
function showStudy(root,study){root.querySelector('.study')?.remove();const d=document.createElement('div');d.className='study';d.style.marginTop='12px';const max=Math.max(1,...study.map(x=>x.summary.finished_kg_h));for(const s of study){const row=document.createElement('div');row.style.cssText='padding:6px 0';const lbl=document.createElement('div');lbl.textContent=`${s.name} · ${num(s.summary.finished_kg_h,0)} kg/h · ${s.summary.assigned_workers} workers`;lbl.style.cssText='font-size:11px;margin-bottom:4px';const track=document.createElement('div');track.style.cssText='background:#213a48;height:9px;border-radius:8px;overflow:hidden';const bar=document.createElement('div');bar.style.cssText=`background:#4fc6db;height:9px;width:${100*s.summary.finished_kg_h/max}%`;track.append(bar);row.append(lbl,track);d.append(row)}root.append(d)}

const I=()=>[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
function mul(a,b){const o=new Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++){let t=0;for(let k=0;k<4;k++)t+=a[k*4+r]*b[c*4+k];o[c*4+r]=t}return o}
function tr(x,y,z){let m=I();m[12]=x;m[13]=y;m[14]=z;return m}
function sc(x,y,z){let m=I();m[0]=x;m[5]=y;m[10]=z;return m}
function ry(a){const c=Math.cos(a),s=Math.sin(a);return [c,0,-s,0,0,1,0,0,s,0,c,0,0,0,0,1]}
function rx(a){const c=Math.cos(a),s=Math.sin(a);return [1,0,0,0,0,c,s,0,0,-s,c,0,0,0,0,1]}
function rz(a){const c=Math.cos(a),s=Math.sin(a);return [c,s,0,0,-s,c,0,0,0,0,1,0,0,0,0,1]}
function xform(...m){return m.reduce((a,b)=>mul(a,b),I())}
function transform(m,p){return [m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12],m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13],m[2]*p[0]+m[6]*p[1]+m[10]*p[2]+m[14]]}
const add=(a,b)=>a.map((v,i)=>v+b[i]),sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=a=>{let l=Math.hypot(...a)||1;return a.map(v=>v/l)};
function perspective(fovy,aspect,near,far){let f=1/Math.tan(fovy/2);let m=Array(16).fill(0);m[0]=f/aspect;m[5]=f;m[10]=(far+near)/(near-far);m[11]=-1;m[14]=2*far*near/(near-far);return m}
function lookAt(eye,target,up=[0,1,0]){let z=norm(sub(eye,target)),x=norm(cross(up,z)),y=cross(z,x);return [x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-dot(x,eye),-dot(y,eye),-dot(z,eye),1]}
function mulvec(m,v){return [m[0]*v[0]+m[4]*v[1]+m[8]*v[2]+m[12]*v[3],m[1]*v[0]+m[5]*v[1]+m[9]*v[2]+m[13]*v[3],m[2]*v[0]+m[6]*v[1]+m[10]*v[2]+m[14]*v[3],m[3]*v[0]+m[7]*v[1]+m[11]*v[2]+m[15]*v[3]]}
function viewCamera(){if(state.cameraView)return {...state.cameraView,up:[0,1,0]};const c=state.cam;return {eye:[c.target[0]+c.dist*Math.cos(c.pitch)*Math.sin(c.yaw),c.target[1]+c.dist*Math.sin(c.pitch),c.target[2]+c.dist*Math.cos(c.pitch)*Math.cos(c.yaw)],target:c.target.slice(),up:[0,1,0]}}
function pvMat(cam,aspect){return mul(perspective(50*Math.PI/180,aspect,.12,140),lookAt(cam.eye,cam.target,cam.up||[0,1,0]))}
function pointOnFloor(clientX,clientY){let rect=$('plant3d').getBoundingClientRect(),x=(clientX-rect.left)/rect.width*2-1,y=1-(clientY-rect.top)/rect.height*2,c=viewCamera(),forward=norm(sub(c.target,c.eye)),right=norm(cross(forward,[0,1,0])),up=cross(right,forward),d=norm(add(add(forward,right.map(v=>v*x*Math.tan(25*Math.PI/180)*rect.width/rect.height)),up.map(v=>v*y*Math.tan(25*Math.PI/180))));if(d[1]>=-1e-5)return null;let t=-c.eye[1]/d[1];return [c.eye[0]+d[0]*t,c.eye[2]+d[2]*t]}
function projectedPoint(p,canvas,cam){if(!canvas||!cam)return null;const m=pvMat(cam,canvas.clientWidth/canvas.clientHeight);let q=mulvec(m,[...p,1]);if(q[3]<=0)return null;let x=q[0]/q[3],y=q[1]/q[3];if(Math.abs(x)>1.4||Math.abs(y)>1.4)return null;return [(.5+.5*x)*canvas.clientWidth,(.5-.5*y)*canvas.clientHeight]}
// ======= source-owned primitive mesh geometry =======
function meshCube(){let v=[];const faces=[[[1,0,0],[1,2,6,5]],[[-1,0,0],[0,4,7,3]],[[0,1,0],[3,7,6,2]],[[0,-1,0],[0,1,5,4]],[[0,0,1],[4,5,6,7]],[[0,0,-1],[0,3,2,1]]];const corners=[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,.5,-.5],[-.5,.5,-.5],[-.5,-.5,.5],[.5,-.5,.5],[.5,.5,.5],[-.5,.5,.5]];for(const [n,ids] of faces){for(const i of [0,1,2,0,2,3])v.push(...corners[ids[i]],...n)}return new Float32Array(v)}
function meshCylinder(sides=20,r0=.5,r1=.5){let v=[];const emit=(p,n)=>v.push(...p,...n);for(let i=0;i<sides;i++){const a=2*Math.PI*i/sides,b=2*Math.PI*(i+1)/sides;let n1=[Math.cos(a),0,Math.sin(a)],n2=[Math.cos(b),0,Math.sin(b)];let a0=[r0*Math.cos(a),-.5,r0*Math.sin(a)],b0=[r0*Math.cos(b),-.5,r0*Math.sin(b)],a1=[r1*Math.cos(a),.5,r1*Math.sin(a)],b1=[r1*Math.cos(b),.5,r1*Math.sin(b)];emit(a0,n1);emit(a1,n1);emit(b1,n2);emit(a0,n1);emit(b1,n2);emit(b0,n2);emit([0,.5,0],[0,1,0]);emit(a1,[0,1,0]);emit(b1,[0,1,0]);emit([0,-.5,0],[0,-1,0]);emit(b0,[0,-1,0]);emit(a0,[0,-1,0])}return new Float32Array(v)}
function meshSphere(stacks=10,slices=16){let v=[];const emit=(p)=>{const n=norm(p);v.push(...p,...n)};for(let i=0;i<stacks;i++){const p0=-Math.PI/2+i*Math.PI/stacks,p1=-Math.PI/2+(i+1)*Math.PI/stacks;for(let j=0;j<slices;j++){const a=2*Math.PI*j/slices,b=2*Math.PI*(j+1)/slices;const vtx=(p,u)=>[.5*Math.cos(p)*Math.cos(u),.5*Math.sin(p),.5*Math.cos(p)*Math.sin(u)];const q=[vtx(p0,a),vtx(p1,a),vtx(p1,b),vtx(p0,b)];for(const idx of [0,1,2,0,2,3])emit(q[idx])}}return new Float32Array(v)}
const G={box:meshCube(),cylinder:meshCylinder(),cone:meshCylinder(20,.5,.07),sphere:meshSphere()};
function buildRenderer110(canvas){const gl=FTGraphics.safe()?null:canvas.getContext('webgl2',{antialias:false,alpha:false,depth:true,preserveDrawingBuffer:false,powerPreference:"default"});if(!gl){const fallback=canvas.getContext('2d');return fallback?{canvas,software:true,ctx2d:fallback,lastSoftware:0}:null;}
 const vs=`#version 300 es\nprecision highp float;in vec3 aPos;in vec3 aNorm;uniform mat4 uPV;uniform mat4 uModel;out vec3 vNormal;out vec3 vWorld;void main(){vec4 world=uModel*vec4(aPos,1.0);vWorld=world.xyz;vNormal=mat3(uModel)*aNorm;gl_Position=uPV*world;}`;
 const fs=`#version 300 es\nprecision highp float;in vec3 vNormal;in vec3 vWorld;uniform vec3 uColor;uniform float uGlow;out vec4 oColor;void main(){vec3 n=normalize(vNormal);float d=max(dot(n,normalize(vec3(-0.42,0.85,0.45))),0.0);float s=max(dot(n,normalize(vec3(0.45,0.65,-0.45))),0.0);vec3 color=uColor*(0.48+0.42*d+0.13*s)+uColor*uGlow*.55;float fog=clamp((length(vWorld.xz)-15.0)/70.0,0.0,.18);oColor=vec4(mix(color,vec3(.055,.105,.15),fog),1.0);}`;
 const compile=(type,src)=>{let s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s};let prog=gl.createProgram();const vert=compile(gl.VERTEX_SHADER,vs),frag=compile(gl.FRAGMENT_SHADER,fs);gl.attachShader(prog,vert);gl.attachShader(prog,frag);gl.linkProgram(prog);gl.deleteShader(vert);gl.deleteShader(frag);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(prog));gl.useProgram(prog);
 const u={pv:gl.getUniformLocation(prog,'uPV'),model:gl.getUniformLocation(prog,'uModel'),color:gl.getUniformLocation(prog,'uColor'),glow:gl.getUniformLocation(prog,'uGlow')};const meshes={};
 gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.enable(gl.CULL_FACE);gl.cullFace(gl.BACK);return {gl,prog,u,meshes,canvas};}

function prim(parent,shape,x,y,z,sx,sy,sz,color,rot=null,glow=0){let m=xform(parent,tr(x,y,z));if(rot){if(rot[0])m=mul(m,rx(rot[0]));if(rot[1])m=mul(m,ry(rot[1]));if(rot[2])m=mul(m,rz(rot[2]))}m=mul(m,sc(sx,sy,sz));drawCalls.push({shape,m,color:Array.isArray(color)?color:COLOR[color]||COLOR.silver,glow})}
const box=(m,x,y,z,w,h,d,col)=>prim(m,'box',x,y,z,w,h,d,col),cyl=(m,x,y,z,w,h,d,col,rot=null)=>prim(m,'cylinder',x,y,z,w,h,d,col,rot),ball=(m,x,y,z,d,col,glow=0)=>prim(m,'sphere',x,y,z,d,d,d,col,null,glow);
function line3(a,b,width,col){const mid=a.map((v,i)=>(v+b[i])/2),dir=sub(b,a),len=Math.hypot(...dir);if(len<1e-6)return;const rotation=Math.atan2(dir[0],dir[2]);let base=xform(tr(...mid),ry(rotation));let phi=-Math.atan2(dir[1],Math.hypot(dir[0],dir[2]));prim(base,'box',0,0,0,width,width,len,col,[phi,0,0],.06)}

function renderGL(ctx,cam){if(!FTGraphics.canRender(ctx))return;if(ctx.software){renderSoftware(ctx,cam);return}const {gl,canvas,prog,u,meshes}=ctx,rect=canvas.getBoundingClientRect(),{w,h}=FTGraphics.size(rect);if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}gl.viewport(0,0,w,h);gl.clearColor(233/255,237/255,241/255,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(prog);gl.uniformMatrix4fv(u.pv,false,new Float32Array(pvMat(cam,w/h)));for(const d of drawCalls){const mesh=meshes[d.shape]||FTGraphics.activateMesh(ctx,d.shape,G[d.shape]);if(!mesh)continue;gl.bindVertexArray(mesh.vao);gl.uniformMatrix4fv(u.model,false,new Float32Array(d.m));gl.uniform3fv(u.color,new Float32Array(d.color));gl.uniform1f(u.glow,d.glow);gl.drawArrays(gl.TRIANGLES,0,mesh.count)}gl.bindVertexArray(null)}

/* Full procedural-mesh perspective software renderer when the browser blocks GPU WebGL.
   This renders the SAME triangles, world transforms, and cameras as WebGL; it is not a
   flat 2D hall drawing. Lower frame rate is expected without GPU acceleration. */


function renderSoftware(ctx,cam){
 const {canvas,ctx2d:c}=ctx,now=performance.now();if(now-ctx.lastSoftware<105)return;ctx.lastSoftware=now;ctx.softwareFrames=(ctx.softwareFrames||0)+1;
 const rect=canvas.getBoundingClientRect(),w=Math.max(1,rect.width),h=Math.max(1,rect.height);
 if(canvas.width!==Math.floor(w)||canvas.height!==Math.floor(h)){canvas.width=Math.floor(w);canvas.height=Math.floor(h)}
 const gr=c.createLinearGradient(0,0,0,h);gr.addColorStop(0,'#FFFFFF');gr.addColorStop(1,'#E9EDF1');c.fillStyle=gr;c.fillRect(0,0,w,h);
 const pv=pvMat(cam,w/h),polys=[];
 for(const d of drawCalls){const v=G[d.shape],combined=mul(pv,d.m);
  for(let i=0;i<v.length;i+=18){
   const pts=[],world=[];let invisible=false;
   for(let j=0;j<3;j++){
    const ix=i+j*6,p=[v[ix],v[ix+1],v[ix+2]];
    const projected=mulvec(combined,[...p,1]);if(projected[3]<=.08){invisible=true;break}
    pts.push([(.5+.5*projected[0]/projected[3])*w,(.5-.5*projected[1]/projected[3])*h]);world.push(transform(d.m,p));
   }
   if(invisible)continue;
   const minx=Math.min(...pts.map(p=>p[0])),maxx=Math.max(...pts.map(p=>p[0])),miny=Math.min(...pts.map(p=>p[1])),maxy=Math.max(...pts.map(p=>p[1]));
   if(maxx<-50||minx>w+50||maxy<-50||miny>h+50)continue;
   const normal=norm(cross(sub(world[1],world[0]),sub(world[2],world[0]))),mid=world[0].map((v,k)=>(v+world[1][k]+world[2][k])/3),eyeDir=norm(sub(cam.eye,mid));
   if(dot(normal,eyeDir)<-.05)continue;
   const light=norm([-.4,.8,.45]);let illum=.40+.47*Math.max(0,dot(normal,light))+.15*Math.max(0,dot(normal,norm([.55,.65,-.4])))+.28*d.glow;
   const col=d.color.map(ch=>Math.max(0,Math.min(255,Math.round(ch*255*illum))));
   const depth=dot(sub(mid,cam.eye),norm(sub(cam.target,cam.eye)));
   polys.push({pts,depth,fill:`rgb(${col.join(',')})`});
  }
 }
 polys.sort((a,b)=>b.depth-a.depth);
 for(const f of polys){c.beginPath();c.moveTo(f.pts[0][0],f.pts[0][1]);c.lineTo(f.pts[1][0],f.pts[1][1]);c.lineTo(f.pts[2][0],f.pts[2][1]);c.closePath();c.fillStyle=f.fill;c.fill()}
}

function drawHall(){
 const m=I();box(m,0,-.3,0,60,.5,32,[.10,.19,.25]);box(m,0,-.032,0,59.7,.045,31.6,[.17,.26,.32]);
 // Food-production wet and clean zones, with visible separation lines; NOT legal zoning verification.
 box(m,0,.001,-8.2,55,.015,9,[.17,.27,.30]);box(m,0,.006,2.3,55,.01,7.8,[.19,.28,.34]);
 box(m,0,.012,11,57,.012,4.3,[.15,.25,.35]);
 for(let x=-29;x<=29;x+=2){if(state.grid){box(m,x,.018,0,.013,.006,31.7,[.22,.33,.40]);box(m,x,.018,11,.016,.01,4.25,[.26,.43,.53])}}
 for(let z=-15;z<=15;z+=2)if(state.grid)box(m,0,.018,z,59.7,.006,.013,[.22,.33,.40]);
 for(let x=-29;x<29;x+=1.25){box(m,x,.026,8.8,.65,.008,.065,COLOR.yellow);box(m,x,.026,13.15,.65,.008,.055,COLOR.yellow)}
 for(const x of [-29,29])for(const z of [-15,15]){box(m,x,3.3,z,.25,6.6,.25,COLOR.steel);box(m,x,6.7,z,.6,.16,.6,COLOR.silver)}
 for(const z of [-15,15])box(m,0,6.68,z,58.4,.13,.13,COLOR.steel);
 for(const x of [-29,29])box(m,x,6.68,0,.13,.13,29.8,COLOR.steel);
 for(let x=-24;x<=24;x+=12){box(m,x,6.5,0,.14,.17,29.3,COLOR.steel);for(let z=-10;z<13;z+=7)box(m,x,6.48,z,3.7,.10,.75,[.6,.74,.77])}
 // Facility loading dock, forklift lane, storage freezers and visual safety marks.
 box(m,-27.5,.03,11,2.0,.04,3.6,[.25,.42,.51]);box(m,26.5,.03,11,2.3,.04,3.6,[.25,.42,.51]);
 for(let k=0;k<9;k++){box(m,-25+k*.75,.025,-2.45,.38,.007,.035,COLOR.yellow);box(m,25-k*.75,.025,6.9,.38,.007,.035,COLOR.yellow)}
 for(const [x,z] of [[-27,-14],[27,-14],[-27,14],[27,14]]){box(m,x,4,z,.15,8,.15,COLOR.steel);box(m,x,7.98,z,.6,.20,.6,COLOR.white)}
 // Radar / RFID detection zones purely visual
 for(const [x,z] of [[-25,10],[25,10]]){box(m,x,.02,z,2,.014,.04,COLOR.cyan);box(m,x,.02,z,0.04,.014,2,COLOR.cyan)}
}
function drawBelt(m, l=4.1, w=1.35, t=0, style='wet'){
 const rail=style==='wet'?COLOR.silver:COLOR.steel;
 box(m,0,.86,0,l,.25,w,rail);box(m,0,1.03,0,l,.10,w*.88,style==='cold'?COLOR.cold:style==='hot'?COLOR.brown:COLOR.dark);
 for(const zz of [-w/2,w/2]){box(m,0,1.13,zz,l,.22,.08,rail)}
 for(let x=-l/2+.4;x<l/2;x+=.45){cyl(m,x,.71,0,.085,w+.14,.085,COLOR.silver,[Math.PI/2,0,0]);box(m,x,.24,-.48,.08,.85,.09,COLOR.steel);box(m,x,.24,.48,.08,.85,.09,COLOR.steel)}
 // Moving cartons or potato pieces are animated but not physically contact-simulated.
 for(let k=0;k<3;k++){const pos=(((state.clock*state.config.conveyor_speed_mps*.3+k*l/3)%l)+l)%l-l/2;const col=style==='hot'?COLOR.orange:style==='cold'?COLOR.cream:COLOR.potato;box(m,pos,1.16,0,.27,.15,.3,col)}
}
function vessel(m, height, radius, color, capColor=COLOR.silver){
 cyl(m,0,height/2+.3,0,radius*2,height,radius*2,color);
 cyl(m,0,height+.35,0,radius*2+.08,.16,radius*2+.08,capColor);
 for(let i=0;i<4;i++){let a=i*Math.PI/2;box(m,Math.cos(a)*radius*.8,.24,Math.sin(a)*radius*.8,.11,.43,.11,COLOR.steel)}
}
function stationGeometry(st){
 const p=pose(st.id);if(!p)return;const m=xform(tr(p.x,0,p.z),ry(p.yaw*Math.PI/180));const t=state.clock;
 // Every station has an identifiable machine foundation and safety status marker.
 box(m,0,.11,0,4.4,.20,3.1,[.13,.24,.31]);
 box(m,-2.06,.065,-1.47,.23,.04,.24,COLOR.yellow);box(m,2.06,.065,1.47,.23,.04,.24,COLOR.yellow);
 const id=st.id;
 if(id==='receiving'){
  box(m,0,1.55,0,3.1,2.2,2.45,COLOR.steel);box(m,0,2.79,0,3.4,.18,2.67,COLOR.silver);
  for(let i=0;i<16;i++){const x=-1.25+(i%4)*.78,z=-.85+Math.floor(i/4)*.56;ball(m,x,2.93+.10*Math.sin(t*.4+i),z,.25,COLOR.potato)}
  box(m,1.9,1.2,0,.23,1.8,2.2,COLOR.orange);
 }else if(id==='destone'){
  drawBelt(m,3.3,1.4,t,'wet');box(m,0,1.52,0,3.1,.32,2.25,COLOR.cold);for(let k=-1;k<=1;k++)cyl(m,k*.85,1.62,.9,.42,.42,.42,COLOR.silver,[Math.PI/2,0,0]);
 }else if(id==='wash'){
  box(m,0,.48,0,3.75,.6,2.4,COLOR.dark);cyl(m,0,1.54,0,2.35,3.25,2.35,COLOR.silver,[0,0,Math.PI/2]);
  for(let k=0;k<4;k++)cyl(m,-1.25+k*.81,1.54,0,2.47,.07,2.47,COLOR.cyan,[0,0,Math.PI/2]);
  box(m,0,2.94,0,3.5,.13,.18,COLOR.steel);for(let k=0;k<5;k++)ball(m,-1.5+k*.65,2.7,.03,.09,COLOR.cyan,.3);
 }else if(id==='grade'){
  drawBelt(m,3.6,1.7,t);for(let x=-1.5;x<=1.5;x+=.42)cyl(m,x,1.21,0,.13,1.95,.13,COLOR.silver,[Math.PI/2,0,0]);
  for(let k=-1;k<=1;k++)box(m,1.35,1.0,k*.58,.8,.45,.45,k<0?COLOR.orange:k>0?COLOR.green:COLOR.cold);
 }else if(id==='peeler'){
  box(m,0,.35,0,2.9,.65,2.9,COLOR.steel);vessel(m,2.0,1.12,COLOR.silver);cyl(m,1.3,2.1,0,.6,.4,.6,COLOR.orange);box(m,-1.6,1.6,0,.4,2.5,.38,COLOR.cold);
 }else if(id==='trim'){
  drawBelt(m,4.0,1.55,t);for(const x of [-1.2,1.2]){box(m,x,1.65,-.96,.95,.04,.45,COLOR.white)}
 }else if(id==='cutter'){
  drawBelt(m,3.65,1.45,t);box(m,.15,2.02,0,1.15,1.65,1.7,COLOR.silver);box(m,.15,2.86,0,1.35,.18,1.85,COLOR.cold);box(m,.15,1.5,0,.16,.8,.22,COLOR.yellow);
  for(let k=-3;k<=3;k++)box(m,.15,1.4,k*.15,.4,.65,.035,COLOR.white)
 }else if(id==='rinse'){
  drawBelt(m,3.75,1.65,t,'wet');for(let x=-1.2;x<1.5;x+=.65){box(m,x,2.8,0,.08,.12,2.0,COLOR.silver);for(let z=-.55;z<=.55;z+=.55)ball(m,x,2.36,z,.12,COLOR.cyan,.4)}
 }else if(id==='blanch'){
  box(m,0,.72,0,3.65,1.4,2.45,COLOR.steel);box(m,0,1.52,0,3.5,.28,2.15,COLOR.orange);box(m,0,2.38,0,3.7,1.5,2.4,COLOR.silver);box(m,0,2.85,0,3.75,.20,2.43,COLOR.white);for(let x=-1;x<=1;x+=1)box(m,x,1.98,1.23,.15,2.3,.18,COLOR.steel)
 }else if(id==='dryer'){
  box(m,0,1.65,0,3.85,2.7,2.35,COLOR.silver);box(m,0,1.0,1.23,3.25,.38,.12,COLOR.yellow);for(let x=-1.4;x<=1.4;x+=.72)cyl(m,x,2.8,0,.6,.18,.6,COLOR.steel);for(let x=-1.4;x<=1.4;x+=.72)box(m,x,1.8,1.25,.42,.13,.10,COLOR.dark)
 }else if(id==='fryer'){
  box(m,0,1.32,0,3.7,1.9,2.45,COLOR.dark);box(m,0,2.32,0,3.4,.18,2.21,COLOR.orange);box(m,0,3.48,0,3.95,1.6,2.5,COLOR.silver);box(m,0,4.27,0,4.1,.17,2.67,COLOR.steel);for(let x=-1.4;x<=1.4;x+=.8)box(m,x,3.15,0,.18,.7,.20,COLOR.orange)
 }else if(id==='deoil'){
  box(m,0,.33,0,3.3,.6,2.7,COLOR.steel);vessel(m,1.72,.93,COLOR.silver);cyl(m,0,2.28,0,1.62,.07,1.62,COLOR.cyan);
 }else if(id==='freezer'){
  box(m,0,1.95,0,4.0,3.4,2.8,COLOR.cold);box(m,0,2.0,1.45,3.15,2.2,.08,COLOR.white);for(let x=-1.4;x<=1.4;x+=.7){box(m,x,3.37,0,.26,.07,2.0,COLOR.white);cyl(m,x,2.75,-1.44,.35,.12,.35,COLOR.silver,[Math.PI/2,0,0])}box(m,0,.25,0,4.1,.25,2.95,COLOR.steel)
 }else if(id==='optical_sort'){
  drawBelt(m,3.8,1.4,t,'cold');for(let x of [-1.15,1.15]){box(m,x,2.28,0,.16,2.3,1.8,COLOR.silver);box(m,x,3.24,0,.45,.25,.45,COLOR.dark);ball(m,x,3.15,.4,.12,COLOR.cyan,.65)}
 }else if(id==='bagger'){
  box(m,0,2.6,0,2.8,1.05,2.3,COLOR.silver);box(m,0,3.1,0,3.05,.17,2.5,COLOR.steel);box(m,0,1.18,0,1.8,1.7,1.1,COLOR.cold);for(let x=-.8;x<=.8;x+=.8)box(m,x,.55,1.0,.52,.82,.29,COLOR.white);box(m,1.37,2.7,0,.25,1.3,.28,COLOR.orange)
 }else if(id==='casepack'){
  drawBelt(m,3.85,1.5,t);box(m,0,2.3,0,3.0,1.65,2.05,COLOR.silver);box(m,0,3.26,0,3.3,.19,2.12,COLOR.white);for(let x=-1.2;x<=1.2;x+=1.2)box(m,x,1.6,1.13,.65,.73,.18,COLOR.wood)
 }else if(id==='palletizer'){
  box(m,0,.22,0,3.5,.42,2.85,COLOR.dark);cyl(m,-.8,.65,-.5,.8,.9,.8,COLOR.cold);cyl(m,-.8,1.25,-.5,.34,.46,.34,COLOR.silver);let phase=Math.sin(t*.4);prim(m,'box',-.5,1.9,-.5,.33,1.55,.33,COLOR.orange,[0,0,phase*.25]);box(m,.55,1.1,.6,1.1,.15,.8,COLOR.wood);for(let y=.4;y<1.25;y+=.35)box(m,.55,y,.6,.9,.30,.66,COLOR.cream)
 }else if(id==='coldstore'){
  box(m,0,2.25,0,4.2,4.25,2.8,COLOR.cold);for(let z=-.85;z<=.85;z+=.8){box(m,2.13,2.3,z,.08,3.3,.07,COLOR.silver);box(m,-2.13,2.3,z,.08,3.3,.07,COLOR.silver)}box(m,0,2.45,1.45,2.3,2.7,.13,COLOR.white);box(m,1.6,4.4,1.47,.48,.26,.15,COLOR.cyan)
 }
 // Status beacon. No real sensor or safety classification.
 const energized=st.capacity_kg_h>0;ball(m,1.75,3.7,-1.20,.16,energized?COLOR.mint:COLOR.red,energized?.6:.7)
}
function connectFlow(){if(!state.config)return;const stations=state.data.stages;
 for(let i=0;i<stations.length-1;i++){const p=pose(stations[i].id),q=pose(stations[i+1].id);if(!p||!q)continue;
  if(Math.abs(p.z-q.z)<1 && Math.abs(p.x-q.x)>3){let x=(p.x+q.x)/2;box(I(),x,.84,p.z,Math.max(.4,Math.abs(p.x-q.x)-3.8),.19,.65,COLOR.steel);
   box(I(),x,.98,p.z,Math.max(.4,Math.abs(p.x-q.x)-3.8),.06,.54,COLOR.dark)
  }else if(i===8){ // Turnaround from blanching to dryer section, conceptual routing.
    box(I(),26.9,.9,-2.7,.55,.19,9.8,COLOR.steel);box(I(),26.9,1.02,-2.7,.47,.055,9.8,COLOR.dark)
  }
 }
}
function person(x,z,n,stage){const m=xform(tr(x,0,z),ry(n*.8));const t=state.clock;
 const gait=.06*Math.sin(t*1.7+n);
 cyl(m,0,1.27,0,.35,.95,.24,n%4===0?COLOR.orange:COLOR.mint);ball(m,0,1.92,0,.31,COLOR.cream);cyl(m,0,2.14,0,.4,.15,.36,COLOR.yellow);
 prim(m,'box',-.23,.72,0,.18,.78,.18,COLOR.dark,[gait,0,0]);prim(m,'box',.23,.72,0,.18,.78,.18,COLOR.dark,[-gait,0,0]);
 prim(m,'box',-.35,1.37,0,.17,.75,.17,COLOR.orange,[gait*.7,0,0]);prim(m,'box',.35,1.37,0,.17,.75,.17,COLOR.orange,[-gait*.7,0,0]);
}
function allWorkers(){if(!state.data)return;let counter=0;for(const st of state.data.stages){const p=pose(st.id);if(!p)continue;for(let n=0;n<Math.min(12,st.workers);n++){const lane=p.z<0?1:-1;const x=p.x+((n%4)-1.5)*.87;const z=p.z+lane*(2.8+Math.floor(n/4)*.66);person(x,z,counter++,st.id)}}
 // Support roles are abstracted into roaming non-identifiable staff avatars in the main walkway.
 const n=Math.min(10,Object.values(state.config.support_workers).reduce((a,b)=>a+b,0));
 for(let i=0;i<n;i++){const x=-22+i*7.1%46;person(x,6.7+Math.sin(state.clock*.1+i)*.14,i+50,'support')}
}
function forklift(x,z,yaw,idx){let m=xform(tr(x,0,z),ry(yaw));const col=idx%2?COLOR.yellow:COLOR.orange;
 box(m,0,.65,0,2.05,.52,1.16,col);box(m,-.58,1.53,0,1.05,1.55,1.13,COLOR.dark);box(m,-.6,2.37,0,1.22,.15,1.3,col);
 for(let xx of [-.7,.7])for(let zz of [-.58,.58])cyl(m,xx,.38,zz,.53,.23,.53,COLOR.dark,[Math.PI/2,0,0]);
 for(let zt of [-.38,.38]){box(m,1.17,1.25,zt,.12,2.38,.12,COLOR.steel);box(m,1.70,.17,zt,1.55,.12,.21,COLOR.silver)}
 box(m,1.35,1.30,0,.36,.20,.84,COLOR.steel);box(m,2.05,.4,0,.90,.38,1.1,COLOR.wood)
}
function vehicles(){const n=state.config?.forklift_count||0,enabled=state.config?.autonomous_dispatch;
 for(let k=0;k<n;k++){
  const speed=state.config.forklift_speed_mps;
  const track=enabled?((state.clock*speed*.10+k*17)%104):0;
  const step=track<52?track:104-track;
  const x=-26+step;
  const z=9.8+(k%2)*2.3;
  const direction=track<52?Math.PI/2:-Math.PI/2;
  forklift(x,z,direction,k)
 }
}
function addSensorGeometry(){
 // Example cameras positioned in synthetic hall with no face-identification features.
 const cams=[[-26,-13],[13,-13],[-12,12],[25,12]];
 for(const [x,z] of cams){box(I(),x,3.9,z,.13,7.4,.13,COLOR.steel);box(I(),x,7.4,z,.65,.28,.36,COLOR.silver);ball(I(),x+.12,7.36,z,.21,COLOR.dark,.5)}
 if(state.view==='thermal'){const loc=[-18,.95,10.5];for(const x of [-25,0,25]){box(I(),x,2.4,14,.11,4.6,.11,COLOR.cyan);ball(I(),x,4.75,14,.35,COLOR.cyan,.7);line3(loc,[x,2.9,14],.028,COLOR.cyan)}}
 for(const x of [-25,25]){for(const z of [9,12.5])box(I(),x,1.85,z,.14,3.7,.14,COLOR.cyan);box(I(),x,3.77,10.75,.2,.18,3.7,COLOR.cyan);ball(I(),x,3.8,10.75,.16,COLOR.green,.5)}
}
function buildFrame(){if(!state.data)return;drawCalls=[];drawHall();connectFlow();for(const st of state.data.stages)stationGeometry(st);allWorkers();vehicles();addSensorGeometry()}
function labels(){const root=$('labels');root.replaceChildren();if(!state.data)return;const canvas=$('plant3d'),camera=viewCamera();for(const st of state.data.stages){const p=pose(st.id);if(!p)continue;const pos=projectedPoint([p.x,4.0,p.z],canvas,camera);if(!pos)continue;const l=document.createElement('span');l.className='scene-label'+(st.id===state.selected?' active':'');l.textContent=st.name;l.style.left=pos[0]+'px';l.style.top=pos[1]+'px';root.append(l)} }
function updateLabels(){labels()}
function fmtClock(t){const sec=Math.floor(t);return [Math.floor(sec/3600),Math.floor(sec/60)%60,sec%60].map(x=>String(x).padStart(2,'0')).join(':')}
let ftLastDraw110=0;function tick(ts){if(!FTGraphics.visible()){last=ts;requestAnimationFrame(tick);return}if(ts-ftLastDraw110<(main?.software?160:45)){requestAnimationFrame(tick);return}ftLastDraw110=ts;const dt=last?Math.min(.25,Math.max(0,(ts-last)/1000)):0;last=ts;
 if(state.playing){state.clock=(state.clock+dt*state.speed)%86400}
 $('clock').textContent=fmtClock(state.clock);
 if(state.data&&main){buildFrame();renderGL(main,viewCamera())}
 if(Math.floor(ts/1000)%3===0&&state.data&&ts-state.lastPoll>2600){state.lastPoll=ts;labels()}
 requestAnimationFrame(tick)
}
function pick(x,y){let best=null,dmin=70,c=$('plant3d'),r=c.getBoundingClientRect();if(!state.data)return null;
 for(const st of state.data.stages){const p=pose(st.id),v=projectedPoint([p.x,1.5,p.z],c,viewCamera());if(!v)continue;const d=Math.hypot(v[0]-(x-r.left),v[1]-(y-r.top));if(d<dmin){dmin=d;best=st.id}}return best
}
function setupInput(){const c=$('plant3d');c.oncontextmenu=e=>e.preventDefault();c.addEventListener('pointerdown',e=>{c.setPointerCapture(e.pointerId);state.drag={x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,button:e.button,shift:e.shiftKey,moved:false};c.classList.add('dragging')});c.addEventListener('pointermove',e=>{const o=state.drag;if(!o)return;const dx=e.clientX-o.x,dy=e.clientY-o.y;o.x=e.clientX;o.y=e.clientY;o.moved ||=Math.hypot(e.clientX-o.startX,e.clientY-o.startY)>5;if(!o.moved)return;
  if(o.button===2){state.cameraView=null;state.cam.target[0]-=dx*.055;state.cam.target[2]+=dy*.055}
  else if(o.shift){const point=pointOnFloor(e.clientX,e.clientY);if(point){const p=pose(state.selected);p.x=Math.round(Math.max(-27,Math.min(27,point[0]))*4)/4;p.z=Math.round(Math.max(-13,Math.min(13,point[1]))*4)/4;dirty()}}
  else{state.cameraView=null;state.cam.yaw-=dx*.005;state.cam.pitch=Math.max(.1,Math.min(1.51,state.cam.pitch+dy*.006))}
 });c.addEventListener('pointerup',e=>{if(state.drag&&!state.drag.moved){const id=pick(e.clientX,e.clientY);if(id)select(id)}state.drag=null;c.classList.remove('dragging')});c.addEventListener('pointercancel',()=>{state.drag=null;c.classList.remove('dragging')});c.addEventListener('wheel',e=>{e.preventDefault();state.cameraView=null;state.cam.dist=Math.max(7,Math.min(130,state.cam.dist*Math.exp(e.deltaY*.001)))},{passive:false});
 document.querySelectorAll('#nav button').forEach(b=>b.onclick=()=>setView(b.dataset.view));$('save').onclick=save;$('evaluate').onclick=()=>evaluate();$('discard').onclick=discard;$('reset').onclick=reset;
 $('exportObj').onclick=exportSceneOBJ;
 $('export').onclick=()=>{const data={schema_version:'forge-fries-report-v1',created_at:new Date().toISOString(),origin:'SIMULATED',revision:state.revision,analysis:state.data,limitations:['NOT validated for industrial design or food safety','NO real staff records, cameras or biometrics']};download(JSON.stringify(data,null,2),'forgetwin-fries-factory-report.json');record('Synthetic engineering report exported')};
 $('play').onclick=()=>{state.playing=!state.playing;$('play').textContent=state.playing?'Ⅱ Pause':'▶ Play';record(state.playing?'Virtual clock resumed':'Virtual clock paused')};
 $('step').onclick=()=>{state.playing=false;$('play').textContent='▶ Play';state.clock+=60;evaluate(false);record('Advanced process clock 60 seconds')};
 $('rate').onchange=()=>{state.speed=Number($('rate').value);record(`Playback speed ${state.speed}×`)};
 $('focus').onclick=focus;$('home').onclick=()=>{state.cameraView=null;state.cam={yaw:.78,pitch:.77,dist:72,target:[0,1.5,0]};notify('Camera reset')};
 $('overhead').onclick=()=>{state.cameraView=null;state.cam.yaw=.01;state.cam.pitch=1.49;state.cam.dist=68;state.cam.target=[0,0,0]};
 window.addEventListener('beforeunload',e=>{if(state.dirty){e.preventDefault();e.returnValue=''}});
}
let booted=false;async function boot(){if(booted)return;booted=true;setupInput();try{main=makeRenderer($('plant3d'));if(!main)throw Error('Neither WebGL2 nor 2D Canvas is supported');if(main.software){$('renderMode').textContent='● CANVAS SOFTWARE 3D';record('WebGL unavailable; slower 3D software rasterizer active')}else record('GPU WebGL 3D initialized');renderReady=true}catch(e){$('noGL').hidden=false;$('noGL').textContent='3D rendering unavailable: '+e.message;record(e.message,'warning')}
 try{apply(await get('/api/v1/fries?time_s=3600'));record('18-station French fries demonstration plant loaded');record('All workers, forklifts, cameras and process signals are synthetic')}
 catch(e){notify('Cannot load food plant: '+e.message,true);record('Failed to load plant: '+e.message,'warning')}
 requestAnimationFrame(tick)
}
document.addEventListener('DOMContentLoaded',boot);

function makeRenderer(canvas){return FTGraphics.create(canvas,buildRenderer110,()=>{});}
