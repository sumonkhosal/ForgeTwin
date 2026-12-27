/* ForgeTwin World Engine 0.4 - standalone offline WebGL 3D factory workspace.
   The geometry, cameras, RFID and vehicle motion are SIMULATED, NOT hardware interfaces.
   MIT-licensed application-owned source, no external JS or network dependency. */
'use strict';
const $=id=>document.getElementById(id);
const T={cnc:'CNC machining',conveyor:'Motorized belt',cobot:'6-axis cobot',forklift:'Forklift / AGV',packager:'Packaging machine',rfid:'RFID reader',camera:'CCTV camera',rack:'Storage rack',gantry:'XYZ overhead gantry',press_brake:'CNC press brake',column_drill:'Column drill',robot_heavy:'Heavy industrial robot cell',cobot_oem:'Imported original cobot CAD'};
const ICONS={cnc:'▣',conveyor:'▰',cobot:'◈',forklift:'⇢',packager:'▧',rfid:'⌁',camera:'◎',rack:'▤',gantry:'▥',press_brake:'▣',column_drill:'◉',robot_heavy:'⬡',cobot_oem:'◈'};
const COLOR={cyan:[.23,.78,.94],silver:[.67,.77,.84],white:[.83,.91,.95],navy:[.13,.22,.31],dark:[.08,.135,.19],black:[.035,.075,.10],blue:[.14,.38,.62],steel:[.26,.4,.52],orange:[1,.49,.16],yellow:[.96,.72,.21],green:[.17,.84,.55],red:[.91,.3,.29],pale:[.49,.71,.83],glass:[.21,.39,.48],wood:[.6,.36,.18]};
const PARAM_LABEL={width:'Overall width',depth:'Machine depth',height:'Overall height',length:'Belt length',speed_mps:'Belt speed',direction:'Belt direction',roller_pitch:'Roller spacing',cycle_s:'Processing cycle',door_open:'Door opening',reach_m:'Nominal reach',speed_pct:'Joint speed',payload_kg:'Payload limit',base_height:'Base height',max_speed_mps:'Vehicle speed',fork_height_m:'Forklift mast lift',load_kg:'Cargo mass',carton_width:'Carton width',seal_delay_s:'Sealing dwell',range_m:'Sensor range',read_interval_s:'Read period',antenna_count:'RFID antennas',fov_deg:'Camera FOV',privacy_mode:'Privacy mode',shelves:'Shelf levels',travel_x_m:'X-axis travel',travel_y_m:'Y-axis travel',travel_z_m:'Z-axis travel',stroke_mm:'Stroke',spindle_rpm:'Spindle RPM',table_height_m:'Table height',cage_size_m:'Guarding size',gate_state:'Gate (0=closed)'};
const UNITS={width:'m',depth:'m',height:'m',length:'m',speed_mps:'m/s',roller_pitch:'m',cycle_s:'s',reach_m:'m',speed_pct:'%',payload_kg:'kg',base_height:'m',max_speed_mps:'m/s',fork_height_m:'m',load_kg:'kg',carton_width:'m',seal_delay_s:'s',range_m:'m',read_interval_s:'s',fov_deg:'°'};
const CLAMP={x:[-11.5,11.5],z:[-7.5,7.5],yaw:[-360,360],length:[1.5,10],width:[.5,6],depth:[.5,5],height:[.2,8],speed_mps:[0,2.5],direction:[-1,1],roller_pitch:[.15,.6],cycle_s:[1,300],door_open:[0,1],reach_m:[.7,2.4],speed_pct:[1,100],payload_kg:[0,16],base_height:[.2,1.1],max_speed_mps:[.1,2],fork_height_m:[0,2.2],load_kg:[0,1800],carton_width:[.3,1.4],seal_delay_s:[0,30],range_m:[.5,20],read_interval_s:[.1,30],antenna_count:[1,4],fov_deg:[30,130],shelves:[1,6],travel_x_m:[1,8],travel_y_m:[1,4.5],travel_z_m:[.5,2.8],stroke_mm:[30,500],spindle_rpm:[100,4500],table_height_m:[.4,1.4],cage_size_m:[4,12],gate_state:[0,1]};
let heavyModels={},oemModels={};
const state={revision:0,assets:[],selected:'cnc-01',activeView:'factory',tab:'properties',clock:0,playing:true,speed:1,grid:true,sensors:true,labels:true,mode:'orbit',dirty:false,
  cam:{yaw:.73,pitch:.71,dist:28,target:[0,1.0,0]},robot:{joints:[0,24,-48,0,24,0],dest:null,pose:null},fleet:{route:null,segments:[],distance:0,progress:0,pos:null,heading:0},
  cctv:'camera-01',eventCount:0,lastSensorBucket:-1,workerBadge:'W-001',legacy:null,artifacts:{},customMeshes:{},sensorAudit:{rfid:new Set(),optical:new Set(),last:null},frames:0,lastFps:0,preview:false};
let main=null, preview=null, ready=false, lastTime=0, pointer=null, menuMessage='', motionTween=null;
let activeBridge=null,bridgeElapsed=0,bridgePlaying=false;
let factoryMotion=null, factoryMotionRequest=null, selectedMotionTrack=null;
let fiInterference=null,fiPerformance=null,fiGodot=null;
function factoryXYZ(point){const o=factoryMotion.factory_origin_m;return [o[0]+point[0],o[1]+point[2],o[2]-point[1]];}
function interpMotion(track,t){const a=track.samples;if(!a.length)return null;if(t<=a[0].t_s)return a[0];if(t>=a[a.length-1].t_s)return a[a.length-1];let lo=0,hi=a.length-1;while(hi-lo>1){let m=(hi+lo)>>1;if(a[m].t_s<=t)lo=m;else hi=m;}const x=a[lo],y=a[hi],f=Math.max(0,Math.min(1,(t-x.t_s)/(y.t_s-x.t_s||1)));const mix=(q,r)=>q.map((v,i)=>v+(r[i]-v)*f);return {t_s:t,link_points_m:x.link_points_m.map((p,i)=>mix(p,y.link_points_m[i])),tcp_m:mix(x.tcp_m,y.tcp_m),base_m:x.base_m&&y.base_m?mix(x.base_m,y.base_m):null,external_axes_m:x.external_axes_m&&y.external_axes_m?mix(x.external_axes_m,y.external_axes_m):null,joints_rad:mix(x.joints_rad,y.joints_rad)};}
function drawFactoryMotion(){if(!factoryMotion)return;
  for(const fixture of factoryMotion.scene_proxies||[]){const center=fixture.min_m.map((v,i)=>(v+fixture.max_m[i])/2),extent=fixture.min_m.map((v,i)=>fixture.max_m[i]-v),p=factoryXYZ(center);box(I(),p[0],p[1],p[2],extent[0],extent[2],extent[1],fixture.name.toLowerCase().includes('table')?COLOR.wood:COLOR.red)}
  for(const track of factoryMotion.tracks){let sample=interpMotion(track,state.clock);if(!sample)continue;const color=track.review_status==='PROXY_CONTACT'?COLOR.red:track.kind==='external_axis'?COLOR.orange:COLOR.cyan;
  if(track.samples.length>1){const step=Math.max(1,Math.ceil(track.samples.length/100));for(let i=step;i<track.samples.length;i+=step){line3(factoryXYZ(track.samples[i-step].tcp_m),factoryXYZ(track.samples[i].tcp_m),.022,selectedMotionTrack===track.id?COLOR.green:COLOR.blue)}}
  const points=sample.link_points_m.map(factoryXYZ);for(let i=1;i<points.length;i++){line3(points[i-1],points[i],i%2?.12:.105,COLOR.white);ball(I(),...points[i],.11,i%2?COLOR.orange:COLOR.silver,.1)}
  if(points.length)ball(I(),...points[0],.16,COLOR.blue,.14);ball(I(),...factoryXYZ(sample.tcp_m),.13,color,.35);
  if(sample.base_m&&track.kind==='external_axis'){const c=factoryXYZ(sample.base_m);box(I(),c[0],c[1]-.10,c[2],.65,.20,.55,COLOR.steel);const a=track.samples[0],b=track.samples.at(-1);line3(factoryXYZ(a.base_m),factoryXYZ(b.base_m),.09,COLOR.orange)}
}}
function fmSeconds(s){let t=Math.max(0,Number(s)||0);return String(Math.floor(t/60)).padStart(2,'0')+':'+(t%60).toFixed(2).padStart(5,'0');}
function refreshFactoryMotion(){const have=!!factoryMotion;const badge=$('fmStatus');badge.textContent=have?'SIMULATION ONLY · '+factoryMotion.tracks.length+' TRACKS':'NO PLAN';badge.classList.toggle('ready',have);$('fmCompile').disabled=!factoryMotionRequest;$('fmDownload').disabled=!have;$('fmTime').textContent=fmSeconds(state.clock)+' / '+fmSeconds(have?factoryMotion.duration_s:0);$('fmSeek').value=have&&factoryMotion.duration_s?Math.round(Math.min(1,state.clock/factoryMotion.duration_s)*1000):0;const host=$('fmTracks');host.replaceChildren();if(!have){$('fmTaskStrip').replaceChildren();let txt=document.createElement('span');txt.textContent='Load a motion plan to display robot and gantry tracks';host.append(txt);return}for(const track of factoryMotion.tracks){const btn=document.createElement('button');btn.className='fm-track'+(selectedMotionTrack===track.id?' active':'')+(track.review_status==='PROXY_CONTACT'?' error':'');btn.textContent=(track.kind==='external_axis'?'GANTRY · ':'ROBOT · ')+track.robot_id;btn.title=track.name+' — '+track.review_status;btn.onclick=()=>{selectedMotionTrack=track.id;state.clock=Math.min(track.start_s,factoryMotion.duration_s);state.playing=false;updatePlaybackUI();const sample=interpMotion(track,state.clock);if(sample)state.cam.target=factoryXYZ(sample.tcp_m);state.cam.dist=7.5;refreshFactoryMotion()};host.append(btn)}for(const task of factoryMotion.tasks){const b=document.createElement('span');b.textContent=task.name+' '+fmSeconds(task.start_s)+'–'+fmSeconds(task.end_s);host.append(b)}const strip=$('fmTaskStrip');strip.replaceChildren();if(have&&factoryMotion.duration_s>0){for(const task of factoryMotion.tasks){const bar=document.createElement('div');bar.className='fm-task-block';bar.style.left=(100*task.start_s/factoryMotion.duration_s)+'%';bar.style.width=(100*(task.end_s-task.start_s)/factoryMotion.duration_s)+'%';bar.title=task.name+' '+fmSeconds(task.start_s)+'–'+fmSeconds(task.end_s);strip.append(bar)}for(const track of factoryMotion.tracks.filter(t=>t.kind==='external_axis')){const bar=document.createElement('div');bar.className='fm-task-block axis';bar.style.top='8px';bar.style.height='5px';bar.style.left=(100*track.start_s/factoryMotion.duration_s)+'%';bar.style.width=(100*(track.end_s-track.start_s)/factoryMotion.duration_s)+'%';bar.title='External axis: '+track.name;strip.append(bar)}}}
async function compileFactoryMotion(){if(!factoryMotionRequest)throw Error('Choose a station first');const mx=Number($('fmMountX').value),mz=Number($('fmMountZ').value);if(!Number.isFinite(mx)||!Number.isFinite(mz)||Math.abs(mx)>10||Math.abs(mz)>7)throw Error('Mount coordinates must be finite and within factory hall');factoryMotionRequest.factory_origin_m=[mx,0,mz];const result=await postJSON('/api/v1/factory-motion/compile',factoryMotionRequest);factoryMotion=result;invalidateFactoryStudies();selectedMotionTrack=result.tracks[0]?.id||null;state.clock=0;state.playing=false;activeBridge=null;bridgePlaying=false;motionTween=null;state.fleet.route=null;
if(result.tracks[0]?.samples.length){state.cam.target=factoryXYZ(result.tracks[0].samples[0].tcp_m);state.cam.dist=10.5;state.cam.yaw=.4;state.cam.pitch=.54;}
updatePlaybackUI();refreshFactoryMotion();$('fmNotice').textContent=`${result.station_name}: ${result.sample_count} joint samples, ${result.tasks.length} scheduled tasks. ${result.warnings[0]||'Simulated only; no physical safety approval'}`;event('v0.48 motion compiled · '+result.tracks.length+' tracks, '+fmSeconds(result.duration_s),'ok');}
function clearFactoryMotion(){factoryMotion=null;factoryMotionRequest=null;invalidateFactoryStudies();selectedMotionTrack=null;state.clock=0;state.playing=false;refreshFactoryMotion();updatePlaybackUI();$('fmNotice').textContent='No motion linked. Generic virtual factory animations only.';}
function factoryMotionInit(){const handle=(fn)=>async()=>{try{await fn()}catch(err){toast(err.message,true);event('Factory motion: '+err.message,'warn')}};
 $('fmLoadDemo').onclick=handle(async()=>{factoryMotionRequest=await getJSON('/api/v1/factory-motion/demo');$('fmMountX').value=factoryMotionRequest.factory_origin_m[0];$('fmMountZ').value=factoryMotionRequest.factory_origin_m[2];await compileFactoryMotion();});
 $('fmStationFile').onclick=()=>$('fmJson').click();$('fmJson').onchange=handle(async()=>{const file=$('fmJson').files[0];if(!file)return;if(file.size>450000)throw Error('Station file too large');let parsed=JSON.parse(await file.text());factoryMotionRequest={station:parsed.station||parsed,factory_origin_m:[Number($('fmMountX').value),0,Number($('fmMountZ').value)],axis_studies:[]};await compileFactoryMotion();$('fmJson').value='';});
 $('fmCompile').onclick=handle(compileFactoryMotion);$('fmClear').onclick=clearFactoryMotion;
 $('fmAlign').onclick=()=>{const target=asset('cobot-01');if(!target){toast('No cobot-01 asset in this scene',true);return;}$('fmMountX').value=target.x;$('fmMountZ').value=target.z;if(factoryMotion){factoryMotion=null;invalidateFactoryStudies();state.clock=0;state.playing=false;updatePlaybackUI();refreshFactoryMotion();}$('fmNotice').textContent='Mount aligned with saved cobot-01 location. Recompile. The surrounding factory geometry is NOT collision validated.'};
 $('fmDownload').onclick=()=>{if(factoryMotion)saveFile(JSON.stringify(factoryMotion,null,2),'ForgeTwin_Factory_Motion_v045_evidence.json')};
 for(const id of ['fmMountX','fmMountZ'])$(id).onchange=()=>{if(factoryMotion){factoryMotion=null;invalidateFactoryStudies();state.clock=0;state.playing=false;updatePlaybackUI();refreshFactoryMotion();$('fmNotice').textContent='Factory mount edited. Recompile before previewing or exporting motion.'}};
 $('fmSeek').oninput=()=>{if(!factoryMotion)return;state.clock=factoryMotion.duration_s*Number($('fmSeek').value)/1000;state.playing=false;updatePlaybackUI();refreshFactoryMotion()};
 factoryIntelligenceInit(handle);
}

function invalidateFactoryStudies(){
 fiInterference=null;fiPerformance=null;fiGodot=null;
 const available=!!factoryMotion;
 for(const id of ['fiVerify','fiGodot','fiAnalyze']){if($(id))$(id).disabled=!available;}
 if($('fiReport'))$('fiReport').disabled=true;
 if($('fiSummary'))$('fiSummary').textContent='Compile a factory motion plan to enable the research studies. Results do not establish machine safety or production readiness.';
 if($('fiResults'))$('fiResults').replaceChildren();
 if($('fiTask')){$('fiTask').replaceChildren();const o=document.createElement('option');o.value='';o.textContent='All tasks / baseline';$('fiTask').append(o);if(factoryMotion)for(const t of factoryMotion.tasks){const opt=document.createElement('option');opt.value=t.id;opt.textContent=t.name;$('fiTask').append(opt)}}
}
function fiMetric(name,value,tone=''){
 const e=document.createElement('div');e.className='fi-kpi '+tone;
 const number=document.createElement('strong');number.textContent=value;
 const label=document.createElement('span');label.textContent=name;
 e.append(number,label);$('fiResults').append(e);
}
function fiEvent(label,at){
 const b=document.createElement('button');b.className='fi-event';b.textContent=label;
 b.onclick=()=>{if(!factoryMotion)return;state.playing=false;state.clock=Math.min(factoryMotion.duration_s,Math.max(0,at));updatePlaybackUI();refreshFactoryMotion()};
 $('fiResults').append(b);
}
function factoryIntelligenceInit(handle){
 invalidateFactoryStudies();
 $('fiStep').onchange=()=>{if(fiInterference){invalidateFactoryStudies();$('fiSummary').textContent='Sampling changed; rerun interference study.';}};
 $('fiFactor').onchange=()=>{if(fiPerformance){fiPerformance=null;$('fiReport').disabled=!fiInterference&&!fiGodot;$('fiSummary').textContent='Duration assumption edited; rerun Analyze Schedule.';$('fiResults').replaceChildren();}};
 $('fiTask').onchange=()=>{if(fiPerformance){fiPerformance=null;$('fiReport').disabled=!fiInterference&&!fiGodot;$('fiSummary').textContent='Scenario task changed; rerun Analyze Schedule.';$('fiResults').replaceChildren();}};
 $('fiVerify').onclick=handle(async()=>{
  if(!factoryMotion)throw Error('Compile motion first');
  const step=Number($('fiStep').value);
  fiInterference=await postJSON('/api/v1/factory-motion/interference',{
   motion:factoryMotion,assets:state.assets,sample_interval_s:step,link_radius_m:0.085,margin_m:0.05,
   exclude_asset_ids:state.assets.some(a=>a.id==='cobot-01'&&Math.hypot(a.x-factoryMotion.factory_origin_m[0],a.z-factoryMotion.factory_origin_m[2])<0.55)?['cobot-01']:[]
  });
  $('fiResults').replaceChildren();
  fiMetric('SAMPLED CONTACT CHECKS',String(fiInterference.sampled_contacts),fiInterference.sampled_contacts?'warning':'ok');
  fiMetric('CLOSE APPROACHES',String(fiInterference.sampled_margin_violations),fiInterference.sampled_margin_violations?'warning':'');
  fiMetric('MIN MODEL GAP',fiInterference.minimum_clearance_mm===null?'—':fiInterference.minimum_clearance_mm.toFixed(1)+' mm');
  fiMetric('CHECK TIMES',String(fiInterference.sampled_times));
  fiInterference.events.slice(0,6).forEach(x=>fiEvent(x.severity+' · '+x.source+' / '+x.target+' @ '+fmSeconds(x.start_s),x.start_s));
  $('fiSummary').textContent='v0.46 · '+fiInterference.status+' — sampled capsule/AABB geometry only. Click a reported event to seek the global clock. Motion outside its track holds its last pose.';
  $('fiReport').disabled=false;
  event('v0.46 sampled interference study: '+fiInterference.status,fiInterference.sampled_contacts?'warn':'ok');
 });
 $('fiGodot').onclick=handle(async()=>{
  if(!factoryMotion)throw Error('Compile motion first');
  fiGodot=await postJSON('/api/v1/factory-motion/godot-export',{motion:factoryMotion});
  saveFile(JSON.stringify(fiGodot,null,2),'factory_motion_v047.json');
  $('fiSummary').textContent='v0.47 · Portable Godot Y-up JSON downloaded. To use in Godot, place it at godot_factory/data/factory_motion_v047_demo.json, or use the Godot application user://factory_motion_v047.json import path, and refresh playback. Simulation only.';
  $('fiReport').disabled=false;
  event('v0.47 Godot visual playback exported · '+fiGodot.tracks.length+' tracks','ok');
 });
 $('fiAnalyze').onclick=handle(async()=>{
  if(!factoryMotion)throw Error('Compile motion first');
  const taskid=$('fiTask').value,scale=Number($('fiFactor').value);
  fiPerformance=await postJSON('/api/v1/factory-motion/performance',{motion:factoryMotion,station:factoryMotionRequest?.station||null,task_duration_factors:taskid?{[taskid]:scale}:{}});
  const b=fiPerformance.baseline;
  $('fiResults').replaceChildren();
  fiMetric('MODELED MAKESPAN',b.makespan_s.toFixed(2)+' s');
  fiMetric('SCHEDULE TASKS',String(b.task_count));
  for(const r of b.robot_utilization.slice(0,4))fiMetric(r.id+' OCCUPANCY',r.utilization_pct.toFixed(1)+'%');
  if(fiPerformance.scenario&&taskid)fiMetric('TASK-ONLY WHAT-IF',fiPerformance.scenario.makespan_s.toFixed(2)+' s');
  b.timeline.slice(0,6).forEach(t=>fiEvent(t.id+' · '+fmSeconds(t.start_s)+'–'+fmSeconds(t.end_s),t.start_s));
  $('fiSummary').textContent='v0.48 · Task occupancy and modeled makespan; optional '+(taskid?scale+'× task duration scenario':'baseline scheduling')+'. Not measured OEE or throughput. What-if does not regenerate robot trajectories.';
  $('fiReport').disabled=false;
  event('v0.48 synthetic factory performance study complete','ok');
 });
 $('fiReport').onclick=()=>{
  if(!factoryMotion)return;
  saveFile(JSON.stringify({version:'0.48',source_sha256:factoryMotion.source_sha256,simulation_only:true,
   motion:factoryMotion,interference:fiInterference,godot_export:fiGodot,performance:fiPerformance},null,2),'ForgeTwin_Factory_Studies_v048.json');
 };
}

function num(n,d=2){return Number(n).toFixed(d)}
function asset(id){return state.assets.find(x=>x.id===id)}
function sel(){return asset(state.selected)}
function toast(message,bad=false){const hint=$('hint');hint.textContent=message;hint.style.color=bad?'#f5a1a4':'#a4e1f0';clearTimeout(toast.timer);toast.timer=setTimeout(()=>{hint.textContent='Drag to orbit · Wheel to zoom · Click machine to inspect · Right drag to pan';hint.style.color='';},3800)}
function event(message,type='info'){state.eventCount++;const box=$('eventFeed'),e=document.createElement('div');e.className='event';const t=document.createElement('span');t.className='t';const h=Math.floor(state.clock/3600),m=Math.floor(state.clock/60)%60,s=Math.floor(state.clock)%60;t.textContent=[h,m,s].map(x=>String(x).padStart(2,'0')).join(':');const v=document.createElement('span');v.textContent=message;v.style.color=type==='warn'?'#e9bb7d':type==='ok'?'#a5ddc7':'';e.append(t,v);box.prepend(e);while(box.children.length>17)box.lastChild.remove()}
async function getJSON(url){const r=await fetch(url,{cache:'no-store'});const data=await r.json();if(!r.ok)throw Error(data.error||`Request error ${r.status}`);return data}
async function postJSON(url,body){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await r.json();if(!r.ok)throw Error(data.error||`Request error ${r.status}`);return data}
function markDirty(){if(factoryMotion)invalidateFactoryStudies();state.dirty=true;$('saveBadge').textContent=`REVISION ${state.revision} · UNSAVED`;$('saveBadge').style.color='#e9ba74'}
function applyScene(doc){if(factoryMotion)invalidateFactoryStudies();state.assets=doc.assets;state.revision=doc.revision;state.dirty=false;$('saveBadge').textContent='REVISION '+state.revision;$('saveBadge').style.color='';if(!sel())state.selected=state.assets[0].id;rebuildCatalog();renderInspector();}
async function save(){try{const result=await postJSON('/api/v1/world3d/save',{assets:state.assets,expected_revision:state.revision});applyScene(result);toast('3D layout and equipment parameters saved');event('Workspace geometry saved, revision '+state.revision,'ok')}catch(e){toast(e.message,true);event('Save rejected: '+e.message,'warn')}}
async function reload(){if(state.dirty&&!confirm('Discard unsaved 3D geometry edits?'))return;try{applyScene(await getJSON('/api/v1/world3d'));toast('Loaded saved workspace')}catch(e){toast(e.message,true)}}
function saveFile(text,filename,mime='application/json'){const blob=new Blob([text],{type:mime});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)}
function exportWorld(){saveFile(JSON.stringify({schema_version:'forge-3d-world-1',revision:state.revision,origin:'SIMULATED',units:'metres',assets:state.assets},null,2),'forgetwin-world3d.json')}
function focusSelected(){const a=sel();if(!a)return;const pos=(a.type==='forklift'&&state.fleet.pos)?state.fleet.pos:[a.x,a.z];state.cam.target=[pos[0],Math.min(1.45,(a.params.height||2)*.5),pos[1]];state.cam.dist=a.type==='conveyor'?9:7.9;state.cam.pitch=.49;if(a.type==='cnc'||a.type==='packager')state.cam.yaw=2.70;toast('Camera focused on '+a.name)}
function addNewAsset(){if(state.assets.length>=64){toast('64-asset pilot limit reached',true);return}const typ=$('newAssetType').value,source=state.assets.find(a=>a.type===typ);if(!source&&!['gantry','press_brake','column_drill','robot_heavy','cobot_oem'].includes(typ)){toast('No template for this machine class',true);return}const templates={gantry:{type:'gantry',name:'Overhead XYZ Gantry',params:{travel_x_m:8,travel_y_m:4.5,travel_z_m:2.8,speed_mps:.8}},press_brake:{type:'press_brake',name:'CNC Biegemaschine',params:{width:4,depth:2.1,height:2.55,stroke_mm:240}},column_drill:{type:'column_drill',name:'Column Bohrmaschine',params:{spindle_rpm:1400,stroke_mm:140,table_height_m:.85}},robot_heavy:{type:'robot_heavy',name:'Fenced heavy industrial robot',params:{reach_m:2.701,payload_kg:120,cage_size_m:6.5,gate_state:0}},cobot_oem:{type:'cobot_oem',name:'Imported original cobot',params:{oem_model_id:'ur10e',base_height:0,speed_pct:55}}};const base=source?JSON.parse(JSON.stringify(source)):{...templates[typ],id:typ+'-new',x:0,z:0,yaw:0};let n=1;while(state.assets.some(a=>a.id===`${typ}-custom-${n}`))n++;base.id=`${typ}-custom-${n}`;base.name=`${T[typ]} ${n+1}`;base.x=0;base.z=0;base.yaw=0;
 if(typ==='cobot_oem'){
   const m=oemModels[$('oemModelSelect').value];
   if(!m||!m.imported){toast('Import a lawfully obtained original CAD model first in the Cobot CAD Library',true);return}
   base.name=m.vendor+' '+m.model;base.params={oem_model_id:m.id,base_height:0,speed_pct:55};
 }
 if(typ==='robot_heavy'){
   const m=heavyModels[$('robotModelSelect').value];
   if(!m){toast('Select an industrial robot from the catalog',true);return}
   base.name=m.name;base.params={robot_model_id:m.id,reach_m:m.reach_m,payload_kg:m.payload_kg,cage_size_m:m.suggested_cell_size_m,gate_state:0}
 }
 if(typ==='conveyor'){base.x=0;base.z=5.5;base.params.length=3}else if(typ==='cnc'){base.x=6;base.z=-3.9}else if(typ==='rack'){base.x=-2;base.z=-5.3}else if(typ==='camera'){base.x=0;base.z=-6.4}
 state.assets.push(base);state.selected=base.id;markDirty();rebuildCatalog();renderInspector();toast(`Added ${base.name}; move it to a clear position before saving`)}
function setSelected(id){if(!asset(id))return;state.selected=id;rebuildCatalog();renderInspector();for(const el of $('sceneLabels').children)el.classList.toggle('selected',el.dataset.asset===id)}
function rebuildCatalog(){const root=$('catalog');root.replaceChildren();$('assetTotal').textContent=String(state.assets.length);for(const a of state.assets){let line=document.createElement('div');line.className='catalog-row'+(a.id===state.selected?' selected':'');line.innerHTML=`<div class="catalog-icon">${ICONS[a.type]||'◇'}</div><div style="min-width:0"><strong></strong><small></small></div>`;line.querySelector('strong').textContent=a.name;line.querySelector('small').textContent=a.id+' · '+T[a.type];line.addEventListener('click',()=>setSelected(a.id));root.append(line)}}
function field(name,value,kind='number',opts){const wrap=document.createElement('div');wrap.className='field';const l=document.createElement('label');l.textContent=PARAM_LABEL[name]||name.replaceAll('_',' ');wrap.append(l);let input;if(opts){input=document.createElement('select');for(const [v,t] of opts){const o=document.createElement('option');o.value=v;o.textContent=t;input.append(o)}input.value=String(value)}else{input=document.createElement('input');input.type=kind;input.value=String(value);if(kind==='number'){input.step='any';if(CLAMP[name]){input.min=CLAMP[name][0];input.max=CLAMP[name][1]}}}wrap.append(input);if(UNITS[name]){const u=document.createElement('span');u.className='unit';u.textContent=UNITS[name];wrap.append(u)}return {wrap,input}}
function section(txt){const el=document.createElement('div');el.className='section-heading';el.textContent=txt;return el}
function info(txt,cls='message'){const el=document.createElement('div');el.className=cls;el.textContent=txt;return el}
function controlButton(label,fn,cl='action-button'){const b=document.createElement('button');b.className=cl;b.textContent=label;b.onclick=fn;return b}
function heading(txt){const e=document.createElement('h3');e.style.cssText='font-size:12px;margin:15px 0 8px';e.textContent=txt;return e}
function renderInspector(){const a=sel();if(!a)return;const root=$('inspectorContent');root.replaceChildren();$('inspectTitle').textContent=a.name;$('inspectSub').textContent=T[a.type]+' · '+a.id;
for(const [id,tab] of [['propertiesTab','properties'],['logicTab','operations'],['evidenceTab','evidence']])$(id).classList.toggle('active',state.tab===tab);
if(state.tab==='properties'){
  root.append(section('TRANSFORM / METRES'));const grid=document.createElement('div');grid.className='form-grid';for(const key of ['x','z','yaw']){const {wrap,input}=field(key,a[key]);grid.append(wrap);input.addEventListener('change',()=>{let v=Number(input.value);if(!Number.isFinite(v)){toast('Invalid numeric value',true);input.value=a[key];return}v=Math.min(CLAMP[key][1],Math.max(CLAMP[key][0],v));a[key]=v;markDirty();input.value=v})}root.append(grid);
  if(a.type==='cobot_oem'){
   const m=oemModels[a.params.oem_model_id];root.append(section('IMPORTED COBOT CAD'));
   root.append(info((m?.vendor||'Unknown')+' '+(m?.model||a.params.oem_model_id)+'\nVisual source: '+(m?.import?.source_label||'UNAVAILABLE')+'\nNo manufacturer calibration, articulation or certified clearance.','message warning'));
   root.append(controlButton('View original CAD source / import →',()=>location.href='/oem-cobots','action-button secondary'));
 }
 if(a.type==='robot_heavy'&&a.params.robot_model_id){
 const m=heavyModels[a.params.robot_model_id];root.append(section('HIGH-PAYLOAD ROBOT'));
 const input=field('Model',a.params.robot_model_id,'text',Object.values(heavyModels).map(x=>[x.id,x.name]));root.append(input.wrap);
 input.input.onchange=()=>{const r=heavyModels[input.input.value];if(!r)return;a.params={robot_model_id:r.id,reach_m:r.reach_m,payload_kg:r.payload_kg,cage_size_m:r.suggested_cell_size_m,gate_state:0};a.name=r.name;markDirty();rebuildCatalog();renderInspector()};
 if(m)root.append(info('Nominal: '+m.payload_kg+' kg, reach '+m.reach_m+' m, '+m.axes+' axes. Geometry SCHEMATIC, not OEM CAD.'));
 }
 root.append(section('EQUIPMENT PARAMETERS'));const params=document.createElement('div');params.className='form-grid';for(const [key,value] of Object.entries(a.params)){if(key==='robot_model_id'||key==='oem_model_id')continue;const options=key==='direction'?[['1','Forward →'],['-1','Reverse ←']]:null;
    if(a.type==='robot_heavy'&&a.params.robot_model_id&&['reach_m','payload_kg'].includes(key)){params.append(info(PARAM_LABEL[key]+': '+value+' (locked reference)'));continue}
    if(key==='privacy_mode'){const v=document.createElement('label');v.className='checkboxrow';v.textContent='Privacy-by-default camera: ON (locked)';params.append(v);continue}
    let {wrap,input}=field(key,value,'number',options);params.append(wrap);input.addEventListener('change',()=>{let v=Number(input.value);if(!Number.isFinite(v)){toast('Invalid value',true);input.value=a.params[key];return}if(CLAMP[key])v=Math.max(CLAMP[key][0],Math.min(CLAMP[key][1],v));if(['shelves','antenna_count','direction'].includes(key))v=Math.round(v);a.params[key]=v;input.value=String(v);markDirty();if(key==='length'||key==='width')toast('Geometry updated. Save to persist.')})}root.append(params);
  root.append(controlButton('⌖ Focus selected machine in 3D',focusSelected,'action-button secondary'));
  root.append(info('Geometry and motion update immediately in this 3D viewport. Save workspace to persist across launches. These are generic machine dimensions, not vendor certified CAD.', 'callout'));
  if(!['camera','rfid','cobot_oem'].includes(a.type)){
    root.append(section('OPTIONAL LOCAL CAD MESH'));
    const meshInput=document.createElement('input');meshInput.type='file';meshInput.accept='.obj';meshInput.setAttribute('aria-label','Import an OBJ mesh for the selected asset');meshInput.style.cssText='width:100%;font-size:11px;margin:0 0 8px;';
    meshInput.onchange=async()=>{try{const file=meshInput.files[0];if(!file)return;if(file.size>8_000_000)throw Error('OBJ file exceeds 8 MB pilot limit');const parsed=parseOBJ(await file.text());if(main&&main.software&&parsed.triangles>4000)throw Error('Software 3D renderer limits imported OBJ to 4000 triangles; enable GPU WebGL to import larger meshes');state.customMeshes[a.id]=parsed.shape;G[parsed.shape]=parsed.vertices;registerCustomMesh(parsed.shape,parsed.vertices);toast(`Imported ${parsed.triangles} OBJ triangles (current session only)`);event(`Local geometry preview loaded for ${a.id}`,'ok');renderInspector()}catch(e){toast(e.message,true)}};root.append(meshInput);
    if(state.customMeshes[a.id])root.append(controlButton('Restore procedural equipment mesh',()=>{delete state.customMeshes[a.id];renderInspector()},'action-button secondary'));
    root.append(info('OBJ imports are browser-local session previews and are not saved to the Python database. No STEP, IFC, joint structure, or vendor kinematics import is implied.','callout'));
  }
  if(state.assets.length>1)root.append(controlButton('Remove this virtual asset',()=>{if(!confirm('Delete the selected virtual asset from the unsaved 3D layout?'))return;state.assets=state.assets.filter(b=>b.id!==a.id);state.selected=state.assets[0].id;markDirty();rebuildCatalog();renderInspector()},'action-button danger'));
  if(a.type==='gantry')root.append(controlButton('Optimize gantry route →',()=>location.href='/manufacturing#gantry','action-button secondary'));
  if(a.type==='cnc')root.append(controlButton('Open CNC CAM Studio →',()=>location.href='/manufacturing#cam','action-button secondary'));
  if(a.type==='cobot')root.append(controlButton('Open inverse kinematics workspace →',()=>changeView('robotics'),'action-button secondary'));
  if(a.type==='forklift')root.append(controlButton('Open vehicle routing →',()=>changeView('fleet'),'action-button secondary'));
  if(a.type==='camera'||a.type==='rfid')root.append(controlButton('Open virtual sensor lab →',()=>changeView('vision'),'action-button secondary'));
 }else if(state.tab==='operations'){renderOperations(root,a)}else{root.append(section('ENGINEERING PROVENANCE'));for(const [k,v] of [['Source','SIMULATED / PROCEDURAL'],['CAD status','Generic modeled geometry'],['Geometry version','forge-3d-world-1'],['Physical connection','None'],['Biometrics','Not implemented'],['Certification','Not safety rated']]){const row=document.createElement('div');row.className='kv';row.innerHTML='<span></span><strong></strong>';row.children[0].textContent=k;row.children[1].textContent=v;root.append(row)}root.append(info(a.type==='cobot_oem'?'The model is supplied by the user; imported appearance is not authenticated, calibrated, or articulated.':'Built-in geometry is approximate and not OEM-certified.', 'message warning'));root.append(controlButton('Download saved scene JSON',exportWorld,'action-button secondary'));root.append(controlButton('Open event evidence dashboard ↗',()=>location.assign('/'),'action-button secondary'))}
}
function renderOperations(root,a){
  if(state.activeView==='robotics'||a.type==='cobot'){renderRobotLab(root);return}
  if(state.activeView==='fleet'||a.type==='forklift'){renderFleetLab(root);return}
  if(state.activeView==='vision'||a.type==='camera'||a.type==='rfid'){renderSensorLab(root);return}
  if(state.activeView==='packaging'||a.type==='packager'){renderPackagingLab(root,a);return}
  root.append(section('MACHINE OPERATIONS'));root.append(info('All movement is virtual; the Python core maintains a separate synthetic production model. No machinery output is enabled.'));
  if(a.type==='conveyor'){const t=document.createElement('div');t.className='kv';t.innerHTML='<span>Belt speed</span><strong></strong>';t.querySelector('strong').textContent=a.params.speed_mps+' m/s';root.append(t);root.append(controlButton('Reverse belt direction',()=>{a.params.direction*=-1;markDirty();renderInspector();event(a.id+' belt direction reversed')},'action-button secondary'))}
  root.append(controlButton(state.playing?'Pause simulated motion':'Resume simulated motion',()=>{state.playing=!state.playing;updatePlaybackUI();renderInspector()}));
}
async function loadRobotBridge(planId=null){
 try{let link=planId?'/api/v1/robotcells/latest?workspace=browser&asset_id='+encodeURIComponent(sel()?.id||'cobot-01'): '/api/v1/robotcells/latest?workspace=browser&asset_id='+encodeURIComponent(sel()?.type==='cobot'?sel().id:'cobot-01');
 if(planId){const registry=await getJSON('/api/v1/robotcells/export?workspace=browser');const record=(registry.records||[]).find(r=>r.plan_id===planId);if(!record)throw Error('Plan ID not found for browser factory');activeBridge=record;}
 else {let r=await getJSON(link);activeBridge=r.plan_id?r:null;}
 bridgeElapsed=0;bridgePlaying=false;state.selected=activeBridge?.asset_id||state.selected;renderInspector();
 if(activeBridge)event('Loaded Robotics Lab plan '+activeBridge.plan_id+' · '+activeBridge.chosen_strategy,'ok');
 else toast('No stored plan for this cobot');
 }catch(err){toast(err.message,true);event('Path synchronization error: '+err.message,'warn')}
}
function selectedBridgeCandidate(){return activeBridge?.result?.candidates.find(c=>c.feasible&&c.strategy===activeBridge.chosen_strategy)||null;}
function robotWorld(a,local){let base=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));return transform(base,[local[0],local[2],-local[1]])}
function drawRobotBridge(a){const chosen=selectedBridgeCandidate();if(!chosen)return;
 const t=Math.min(bridgeElapsed,chosen.duration_s),samples=chosen.trajectory;let ix=0;while(ix<samples.length-2&&samples[ix+1].t_s<t)ix++;
 const lo=samples[ix],hi=samples[Math.min(ix+1,samples.length-1)],r=hi.t_s>lo.t_s?Math.max(0,Math.min(1,(t-lo.t_s)/(hi.t_s-lo.t_s))):0;
 for(const c of activeBridge.result.candidates){if(!c.feasible)continue;const col=c.strategy===activeBridge.chosen_strategy?COLOR.cyan:COLOR.navy;
  for(let j=1;j<c.trajectory.length;j++)line3(robotWorld(a,c.trajectory[j-1].tcp_m),robotWorld(a,c.trajectory[j].tcp_m),c.strategy===activeBridge.chosen_strategy?.035:.014,col)}
 if(lo.link_points_m&&hi.link_points_m){const links=lo.link_points_m.map((v,i)=>robotWorld(a,v.map((x,k)=>x+(hi.link_points_m[i][k]-x)*r)));
  for(let k=1;k<links.length;k++)line3(links[k-1],links[k],k<4?.12:.085,k<4?COLOR.white:COLOR.blue);
  for(let k=0;k<links.length;k++)ball(I(),...links[k],k<4?.15:.12,k%2===0?COLOR.blue:COLOR.silver,.2);
 }
 const tip=lo.tcp_m.map((v,k)=>v+(hi.tcp_m[k]-v)*r);ball(I(),...robotWorld(a,tip),.18,COLOR.green,.6);
 for(const o of activeBridge.result.obstacles||[]){const c=o.min_m.map((v,i)=>(v+o.max_m[i])/2),dim=o.min_m.map((v,i)=>o.max_m[i]-v),pos=robotWorld(a,c);box(I(),pos[0],pos[1],pos[2],dim[0],dim[2],dim[1],COLOR.red)}
}
function renderBridgeControls(root,a){root.append(section('ROBOTICS LAB → LIVE 3D PATH'));
 root.append(info('Saved plans share the exact sampled trajectories, speed assumptions, target and obstacles. The 3D robot is an animated DH proxy, not a fully rigged manufacturer CAD assembly.','message warning'));
 root.append(controlButton('Refresh latest optimized path',()=>loadRobotBridge(), 'action-button secondary'));
 root.append(controlButton('Open optimizer for this cobot',()=>{location.href='/robotpaths?workspace=browser&asset_id='+encodeURIComponent(a.id)},'action-button secondary'));
 if(!activeBridge||activeBridge.asset_id!==a.id||activeBridge.workspace!=='browser'){root.append(info('No path loaded for this cobot. Calculate one in the Robotics Lab.'));return;}
 const c=selectedBridgeCandidate();const r=activeBridge;
 root.append(info('Plan: '+r.plan_id+'\nModel: '+r.model.toUpperCase()+'\nStrategy: '+r.chosen_strategy+'\nEstimated time: '+(c?.duration_s??'—')+' s\nSource: '+r.validation));
 const options=r.result.candidates.filter(x=>x.feasible).map(x=>[x.strategy,x.strategy+' · '+x.duration_s+'s']);
 const choice=field('Candidate path',r.chosen_strategy,'text',options);root.append(choice.wrap);
 choice.input.onchange=async()=>{try{activeBridge=await postJSON('/api/v1/robotcells/select',{plan_id:r.plan_id,strategy:choice.input.value});bridgeElapsed=0;bridgePlaying=false;renderInspector();event('Selected candidate '+activeBridge.chosen_strategy,'ok')}catch(e){toast(e.message,true)}};
 root.append(controlButton(bridgePlaying?'Pause trajectory':'▶ Play optimized trajectory',()=>{bridgePlaying=!bridgePlaying;state.playing=true;renderInspector()}));
 root.append(controlButton('Reset trajectory to start',()=>{bridgePlaying=false;bridgeElapsed=0;renderInspector()},'action-button secondary'));
 const seek=field('Playback fraction (%)',c?Math.round(100*bridgeElapsed/Math.max(.01,c.duration_s)):0,'number');root.append(seek.wrap);
 seek.input.min=0;seek.input.max=100;seek.input.onchange=()=>{bridgeElapsed=c.duration_s*Math.min(100,Math.max(0,Number(seek.input.value)))/100;bridgePlaying=false;renderInspector()};
 root.append(info('Position-only IK · sampled capsule/AABB screening · NOT collision-certified · simulation use only','message warning'));
}
function renderRobotLab(root){const a=(sel()?.type==='cobot'?sel():asset('cobot-01'));renderBridgeControls(root,a);root.append(section('COBOT / INVERSE KINEMATICS'));root.append(info('6 articulated axes are visualized. Python solves a 2-branch position-only IK model and ranks valid candidates by joint travel. NOT a collision-safe robot optimizer.','message warning'));
  const target=state.robot.dest||[1.25,.95,-.25];let grid=document.createElement('div');grid.className='form-grid';const ins=[];
  for(const [i,n] of ['Target X (m)','Target Y (m)','Target Z (m)'].entries()){const {wrap,input}=field(n,target[i]);input.min='-3';input.max='3';wrap.querySelector('label').textContent=n;grid.append(wrap);ins.push(input)}root.append(grid);
  root.append(controlButton('Solve IK & animate six joints',async()=>{try{const t=ins.map(x=>Number(x.value));if(t.some(x=>!Number.isFinite(x)))throw Error('Expected numeric coordinates');const r=await postJSON('/api/v1/world3d/robot/solve',{target:t,current:state.robot.joints});state.robot.pose=r;if(!r.reachable){toast('Target unreachable / joint limits',true);renderInspector();return}state.robot.dest=t;motionTween={start:state.robot.joints.slice(),end:r.selected.joints_deg.slice(),elapsed:0,duration:Math.max(.8,3*(100-(a?.params?.speed_pct||55))/100+1)};event(`Cobot IK: ${r.selected.elbow} branch, TCP error ${r.selected.position_error_m}m`,'ok');renderInspector()}catch(e){toast(e.message,true)} }));
  root.append(controlButton('Home all joints',()=>{motionTween={start:state.robot.joints.slice(),end:[0,24,-48,0,24,0],elapsed:0,duration:2};state.robot.dest=null;state.robot.pose=null;renderInspector()},'action-button secondary'));
  root.append(section('CURRENT JOINT ANGLES'));for(const [i,v] of state.robot.joints.entries()){const row=document.createElement('div');row.className='kv';row.innerHTML='<span></span><strong></strong>';row.children[0].textContent='J'+(i+1);row.children[1].textContent=num(v,1)+'°';root.append(row)}
  if(state.robot.pose){const r=state.robot.pose;root.append(section('IK RESULT'));if(r.reachable){const text=`Status: REACHABLE\nSelected: ${r.selected.elbow}\nJoint travel score: ${r.selected.travel_score}\nTCP position error: ${r.selected.position_error_m} m\nAlternative branches: ${r.candidates.length}`;const v=document.createElement('pre');v.className='readout';v.textContent=text;root.append(v)}else root.append(info(r.reason,'message warning'))}
}
function renderFleetLab(root){root.append(section('FORKLIFT / CONTROLLED AISLE'));root.append(info('A* generates a virtual path using inflated static equipment footprints. This does not validate real forklift braking distances, turning circles, pedestrian exclusion or functional safety.','message warning'));
 const grid=document.createElement('div');grid.className='form-grid';const nodes=[['dock','Dock A'],['packout','Packaged Goods'],['storage','Storage'],['service','Service Aisle'],['infeed','Infeed'],['charging','Charging']];
 const from=field('Start location','dock','text',nodes);const to=field('Destination','packout','text',nodes);grid.append(from.wrap,to.wrap);root.append(grid);
 root.append(controlButton('Plan & dispatch virtual forklift',async()=>{try{const r=await postJSON('/api/v1/world3d/route',{from:from.input.value,to:to.input.value,assets:state.assets});state.fleet.route=r;state.fleet.progress=0;state.fleet.pos=r.waypoints[0];state.fleet.distance=0;event(`Forklift dispatch: ${r.from} → ${r.to} / ${r.distance_m}m`,'ok');renderInspector()}catch(e){toast(e.message,true);event('Route rejected: '+e.message,'warn')}}));
 root.append(controlButton('Stop virtual forklift',()=>{state.fleet.route=null;event('Virtual forklift held');renderInspector()},'action-button secondary'));
 if(state.fleet.route){const r=state.fleet.route;const p=document.createElement('pre');p.className='readout';p.textContent=`ROUTE ${r.from} → ${r.to}\nLength: ${r.distance_m} m\nWaypoints: ${r.waypoints.length}\nClearance proxy: ${r.clearance_m} m\nSimulation: ${r.planning}\nPhysical validation: NO`;root.append(p)}
}
function renderSensorLab(root){root.append(section('VIRTUAL CCTV & RFID FUSION'));root.append(info('CCTV cameras render this synthetic 3D scene from their own positions. RFID and optical observations are generated separately from virtual package positions using range/FOV checks. No actual CCTV video or biometric processing.','message warning'));
 const cams=state.assets.filter(x=>x.type==='camera');const cameraSelect=field('Virtual camera',state.cctv,'text',cams.map(c=>[c.id,c.name]));root.append(cameraSelect.wrap);cameraSelect.input.onchange=()=>{state.cctv=cameraSelect.input.value;renderInspector()};
 const c=document.createElement('canvas');c.id='cameraPreview';c.className='camera-preview';root.append(c);const lab=document.createElement('p');lab.className='picture-label';lab.textContent='SYNTHETIC 3D CAMERA RENDER · NO LIVE VIDEO';root.append(lab);setTimeout(()=>{setupPreview(c)},0);
 root.append(section('SENSOR VALIDATION CHECK'));let row=document.createElement('div');row.className='kv';row.innerHTML='<span>Visual counter</span><strong id="camCount">—</strong>';root.append(row);let row2=document.createElement('div');row2.className='kv';row2.innerHTML='<span>RFID tag reader</span><strong id="rfidCount">—</strong>';root.append(row2);let row3=document.createElement('div');row3.className='kv';row3.innerHTML='<span>Validation status</span><strong id="sensorMatch" class="statusok">SYNTHETIC</strong>';root.append(row3);
 root.append(controlButton('Reconcile observed virtual package IDs',()=>{auditSyntheticSensors();const r=state.sensorAudit,o=[...r.optical],ids=[...r.rfid];const common=ids.filter(id=>r.optical.has(id)),missed=ids.filter(id=>!r.optical.has(id));$('camCount').textContent=String(o.length);$('rfidCount').textContent=String(ids.length);$('sensorMatch').textContent=missed.length?`${missed.length} MISSING OPTICAL`:'NO UNMATCHED RFID';$('sensorMatch').className=missed.length?'statuswarn':'statusok';event(`Synthetic sensor fusion: ${common.length} tag IDs matched, ${missed.length} no optical counterpart`,'ok');root.append(info(`Simulated IDs: RFID ${ids.length}, optical ${o.length}, matched ${common.length}, unmatched RFID ${missed.length}. Single procedural source; not independent physical calibration.`,missed.length?'message warning':'message success'))}));
 root.append(section('PERSONNEL PRIVACY'));root.append(info('Virtual workers are represented by non-identifying avatars or access-badge tokens. Face matching of actual workers is disabled. Workplace use would require a separate legal basis, data-protection assessment, and technical controls.','callout'));
}
function renderPackagingLab(root,a){root.append(section('PACKAGING CYCLE'));root.append(info('3D carton sealer includes a reciprocating head and moving cartons. Adjust cycle time, carton width, and sealing dwell in Properties. Output is synthetic.'));
 const p=asset('packager-01')?.params||a.params;for(const [k,v] of [['Cycle duration',p.cycle_s+' s'],['Seal dwell',p.seal_delay_s+' s'],['Carton width',p.carton_width+' m'],['Simulated carton count',Math.floor(state.clock/Math.max(1,p.cycle_s))]]){const row=document.createElement('div');row.className='kv';row.innerHTML='<span></span><strong></strong>';row.children[0].textContent=k;row.children[1].textContent=v;root.append(row)}
 root.append(controlButton('Select packaging machine',()=>{setSelected('packager-01');state.tab='properties';renderInspector()},'action-button secondary'));
}
function changeView(view){state.activeView=view;const defs={factory:['Factory World','Interactive 3D Factory','CAD-inspired machine models · configurable motion · virtual sensor overlays'],layout:['Layout Editor','Facility Layout & Geometry','Move equipment in the 3D scene · edit dimensions · save versioned positions'],fleet:['Fleet & Logistics','Virtual Vehicle Routing','Grid A* routes between approved locations · synthetic collision envelopes'],robotics:['Robotics Lab','6-Axis Cobot Kinematics','Analytic inverse position kinematics · joint-travel branch comparison'],vision:['CCTV & RFID','Virtual Sensor Validation','3D camera preview, simulated RFID tags and count reconciliation'],packaging:['Packaging Cell','Packaging & End-of-Line','Carton flow, seal-head animation and parameterized processing']};const [name,title,sub]=defs[view];$('viewName').textContent=name.toUpperCase();$('sectionTitle').textContent=title;$('sectionSubtitle').textContent=sub;for(const b of document.querySelectorAll('#workspaceNav button'))b.classList.toggle('active',b.dataset.view===view);
 if(view==='robotics')state.selected='cobot-01';if(view==='fleet')state.selected='forklift-01';if(view==='vision')state.selected='camera-01';if(view==='packaging')state.selected='packager-01';if(view==='layout')state.mode='move';if(view==='factory')state.mode='orbit';state.tab=view==='factory'||view==='layout'?'properties':'operations';updateToolButtons();rebuildCatalog();renderInspector()}
function updateToolButtons(){for(const [id,mode] of [['orbitMode','orbit'],['moveMode','move'],['targetMode','target']])$(id).classList.toggle('selected',state.mode===mode);$('glscene').classList.toggle('move-cursor',state.mode==='move')}
function updatePlaybackUI(){$('playPause').textContent=state.playing?'Ⅱ Pause':'▶ Play'}
// ======= compact 4x4 column-major vector-matrix WebGL maths =======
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
function viewCamera(){const c=state.cam;return {eye:[c.target[0]+c.dist*Math.cos(c.pitch)*Math.sin(c.yaw),c.target[1]+c.dist*Math.sin(c.pitch),c.target[2]+c.dist*Math.cos(c.pitch)*Math.cos(c.yaw)],target:c.target.slice(),up:[0,1,0]}}
function pvMat(cam,aspect){return mul(perspective(50*Math.PI/180,aspect,.12,140),lookAt(cam.eye,cam.target,cam.up||[0,1,0]))}
function pointOnFloor(clientX,clientY){let rect=$('glscene').getBoundingClientRect(),x=(clientX-rect.left)/rect.width*2-1,y=1-(clientY-rect.top)/rect.height*2,c=viewCamera(),forward=norm(sub(c.target,c.eye)),right=norm(cross(forward,[0,1,0])),up=cross(right,forward),d=norm(add(add(forward,right.map(v=>v*x*Math.tan(25*Math.PI/180)*rect.width/rect.height)),up.map(v=>v*y*Math.tan(25*Math.PI/180))));if(d[1]>=-1e-5)return null;let t=-c.eye[1]/d[1];return [c.eye[0]+d[0]*t,c.eye[2]+d[2]*t]}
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
let drawCalls=[];
function prim(parent,shape,x,y,z,sx,sy,sz,color,rot=null,glow=0){let m=xform(parent,tr(x,y,z));if(rot){if(rot[0])m=mul(m,rx(rot[0]));if(rot[1])m=mul(m,ry(rot[1]));if(rot[2])m=mul(m,rz(rot[2]))}m=mul(m,sc(sx,sy,sz));drawCalls.push({shape,m,color:Array.isArray(color)?color:COLOR[color]||COLOR.silver,glow})}
const box=(m,x,y,z,w,h,d,col)=>prim(m,'box',x,y,z,w,h,d,col),cyl=(m,x,y,z,w,h,d,col,rot=null)=>prim(m,'cylinder',x,y,z,w,h,d,col,rot),ball=(m,x,y,z,d,col,glow=0)=>prim(m,'sphere',x,y,z,d,d,d,col,null,glow);
function line3(a,b,width,col){const mid=a.map((v,i)=>(v+b[i])/2),dir=sub(b,a),len=Math.hypot(...dir);if(len<1e-6)return;const rotation=Math.atan2(dir[0],dir[2]);let base=xform(tr(...mid),ry(rotation));let phi=-Math.atan2(dir[1],Math.hypot(dir[0],dir[2]));prim(base,'box',0,0,0,width,width,len,col,[phi,0,0],.06)}
function drawHall(){const m=I();box(m,0,-.22,0,24,.35,16,[.12,.19,.255]);box(m,0,-.025,0,23.5,.024,15.5,[.17,.245,.30]);for(let x=-11.5;x<=11.5;x+=1){if(state.grid)box(m,x,-.002,0,.012,.004,15.5,[.23,.35,.405])}for(let z=-7.5;z<=7.5;z+=1){if(state.grid)box(m,0,-.002,z,23.5,.004,.012,[.23,.35,.405])}
 // circulation route paint, loading zones and lane boundaries
 for(let x=-11;x<=10.5;x+=.75){box(m,x,.01,6.3,.32,.006,.035,COLOR.yellow);box(m,x,.01,-6.4,.32,.006,.035,COLOR.yellow)}for(let z=-6;z<=6;z+=.75){box(m,-10.9,.01,z,.035,.006,.30,COLOR.yellow);box(m,10.9,.01,z,.035,.006,.30,COLOR.yellow)}
 for(let x of [-11.6,11.6])for(let z of [-7.6,7.6]){box(m,x,2.85,z,.22,5.7,.22,COLOR.steel);box(m,x,5.69,z,.38,.26,.38,COLOR.silver)}
 for(let z of [-7.58,7.58])box(m,0,5.55,z,23.2,.16,.16,COLOR.steel);for(let x of [-11.58,11.58])box(m,x,5.55,0,.16,.16,15.2,COLOR.steel);
 for(let x=-8;x<=8;x+=4){box(m,x,5.52,0,.18,.17,15.3,COLOR.steel);for(let z=-4;z<=4;z+=4)box(m,x,5.44,z,1.4,.08,.42,[.5,.7,.72])}
 // Safety / inspection area hatch (informative only)
 for(let k=0;k<7;k++){let x=-1.9+k*.5;box(m,x,.015,-4.4,.22,.01,.038,[.83,.63,.25])}
 // floor dock / storage markers
 box(m,-9,.014,5.5,1.5,.01,1.5,[.23,.34,.42]);box(m,9.8,.014,5.5,1.5,.01,1.5,[.23,.34,.42]);
}
function drawCNC(a){const p=a.params,m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),w=p.width,d=p.depth,h=p.height,t=state.clock;
  box(m,0,.19,0,w,.38,d,COLOR.dark);box(m,0,h-.19,.0,w,.38,d,COLOR.white);
  for(const s of [-1,1]){box(m,s*(w/2-.12),h/2,0,.24,h-.35,d,COLOR.white)}box(m,0,h/2,d/2-.12,w-.35,h-.35,.24,COLOR.silver);box(m,0,h-.43,-d/2+.08,w-.35,.25,.18,COLOR.white);box(m,0,.47,-d/2+.08,w-.35,.32,.19,COLOR.silver)
  box(m,0,h/2,-d/2+.13,w-.42,h-.52,.12,COLOR.navy);box(m,-.04,h/2,-d/2+.09,w*.73,h*.58,.09,COLOR.glass);
  box(m,-w*.28,h*.53,-d/2+.026,.08,h*.65,.08,COLOR.silver);box(m,w*.28,h*.53,-d/2+.026,.08,h*.65,.08,COLOR.silver);
  const doorShift=Math.min(.42,p.door_open)*w;box(m,-w*.08+doorShift,h*.55,-d/2-.004,w*.35,h*.49,.06,COLOR.steel);
  box(m,0,.66,-.05,w*.62,.16,d*.53,COLOR.steel);box(m,0,.80,-.04,w*.48,.08,d*.30,COLOR.silver);
  for(let i=-2;i<=2;i++)box(m,i*w*.08,.855,-.04,.035,.05,d*.28,COLOR.navy);
  box(m,.14,.89,0,.63,.20,.37,COLOR.silver);box(m,.14,1.035,0,.56,.09,.36,COLOR.orange);
  box(m,.0,h-.71,.20,.6,.42,.57,COLOR.blue);cyl(m,0,h-.99+.04*Math.sin(t*3),.08,.22,.54,.22,COLOR.silver);cyl(m,0,h-1.27+.04*Math.sin(t*3),.08,.10,.26,.10,COLOR.dark);
  box(m,w/2+.13,h*.69,-d*.43,.34,.64,.2,COLOR.steel);box(m,w/2+.15,h*.73,-d*.55,.28,.34,.09,COLOR.black);box(m,w/2+.15,h*.72,-d*.61,.22,.16,.02,COLOR.cyan);
  for(let s of [-1,1]){ball(m,s*(w/2-.2),h-.31,-d/2-.03,.09,s===1?'green':'yellow',.9)}
  for(let x=-w/2+.24;x<w/2-.2;x+=.6)box(m,x,.15,-d/2-.03,.30,.05,.03,COLOR.yellow);
}
function drawConveyor(a){const p=a.params,m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),l=p.length,w=p.width,t=state.clock*p.speed_mps*p.direction;
 box(m,0,.76,0,l,.24,w,COLOR.steel);box(m,0,.90,0,l,.035,w-.16,COLOR.black);
 for(let z of [-w/2+.04,w/2-.04]){box(m,0,.91,z,l,.19,.08,COLOR.silver);box(m,0,1.09,z,l,.035,.065,COLOR.blue)}
 for(let x=-l/2+.3;x<l/2-.05;x+=p.roller_pitch){cyl(m,x,.91,0,.10,w*.72,.10,COLOR.steel,[Math.PI/2,0,0])}
 for(let x=-l/2+.25;x<l/2;x+=1.1){box(m,x,.40,-w*.32,.09,.78,.08,COLOR.silver);box(m,x,.40,w*.32,.09,.78,.08,COLOR.silver);box(m,x,.1,0,.18,.11,w*.95,COLOR.navy)}
 // moving slats on top of the belt
 for(let i=0;i<24;i++){let offset=((i/24*l+t)%l+l)%l-l/2;box(m,offset,.935,0,.033,.012,w-.20,[.17,.29,.33])}
 for(let i=0;i<3;i++){let x=((t+i*l/3)%l+l)%l-l/2;box(m,x,1.11,0,.57,.34,Math.min(.56,w*.59),COLOR.wood);box(m,x,1.29,0,.48,.035,Math.min(.52,w*.52),COLOR.orange);box(m,x,1.29,-.23,.14,.038,.06,COLOR.cyan)}
 // photoeye pair at output
 if(state.sensors){let exit=l/2-.18;box(m,exit,1.29,-w/2,.10,.43,.10,COLOR.blue);ball(m,exit,1.48,-w/2,.095,'cyan',.6);box(m,exit,1.29,w/2,.10,.43,.10,COLOR.blue);box(m,exit,1.48,w/2,.095,'green',.6)}
}
function drawCobot(a){if(activeBridge?.asset_id===a.id&&selectedBridgeCandidate()){const m0=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));box(m0,0,.12,0,.92,.23,.85,COLOR.dark);drawRobotBridge(a);return;}const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),q=state.robot.joints.map(v=>v*Math.PI/180);box(m,0,.12,0,.92,.23,.85,COLOR.dark);cyl(m,0,.31,0,.48,.42,.48,COLOR.white);cyl(m,0,.53,0,.34,.19,.34,COLOR.blue);
 let k=xform(m,tr(0,.55,0),ry(q[0]));ball(k,0,0,0,.39,COLOR.silver);box(k,0,.12,0,.35,.24,.32,COLOR.blue);
 k=mul(k,rz(q[1]));prim(k,'cylinder',.95/2,0,0,.22,.95,.22,COLOR.white,[0,0,-Math.PI/2]);cyl(k,.95/2,.01,.0,.11,.85,.11,COLOR.blue,[0,0,-Math.PI/2]);k=mul(k,tr(.95,0,0));ball(k,0,0,0,.36,COLOR.steel);
 k=mul(k,rz(q[2]));prim(k,'cylinder',.8/2,0,0,.19,.8,.19,COLOR.white,[0,0,-Math.PI/2]);k=mul(k,tr(.8,0,0));ball(k,0,0,0,.28,COLOR.blue);
 k=mul(k,rx(q[3]));k=mul(k,rz(q[4]));prim(k,'cylinder',.32/2,0,0,.13,.32,.13,COLOR.silver,[0,0,-Math.PI/2]);k=mul(k,tr(.32,0,0));ball(k,0,0,0,.22,COLOR.steel);k=mul(k,rx(q[5]));
 for(let s of [-1,1])box(k,.13,s*.09,0,.3,.06,.10,COLOR.dark);
 if(state.robot.dest){const tgt=state.robot.dest;ball(m,tgt[0],tgt[1],tgt[2],.12,COLOR.green,.8);line3(transform(m,[tgt[0],0,tgt[2]]),transform(m,tgt),.017,COLOR.cyan)}
}
function drawForklift(a){const pos=state.fleet.pos||[a.x,a.z],yaw=state.fleet.route?state.fleet.heading:a.yaw*Math.PI/180,m=xform(tr(pos[0],0,pos[1]),ry(yaw)),p=a.params,t=state.clock;
 box(m,0,.36,0,2.04,.42,1.3,COLOR.orange);box(m,-.35,.69,0,.8,.33,1.11,COLOR.orange);box(m,-.32,.98,0,.54,.14,.55,COLOR.dark);
 for(const x of [-.67,.72])for(const z of [-.58,.58]){cyl(m,x,.25,z,.48,.20,.48,COLOR.black,[Math.PI/2,0,0]);cyl(m,x,.25,z+Math.sign(z)*.107,.24,.04,.24,COLOR.silver,[Math.PI/2,0,0])}
 for(const x of [-.78,.40])for(const z of [-.58,.58])box(m,x,1.52,z,.09,1.85,.09,COLOR.steel);box(m,-.19,2.45,0,1.28,.13,1.39,COLOR.steel);box(m,-.80,1.4,0,.1,2,.1,COLOR.silver);
 const lift=p.fork_height_m;for(let z of [-.42,.42]){box(m,1.06,1.12,z,.12,2.15,.12,COLOR.dark);box(m,1.17,.29+lift,z,.14,.52,.14,COLOR.silver);box(m,1.61,.1+lift,z,.9,.10,.11,COLOR.silver)}
 box(m,1.17,1.0+lift,0,.22,.08,.96,COLOR.steel);
 box(m,1.66,.20+lift,0,.73,.18,.72,COLOR.wood);box(m,1.66,.47+lift,0,.58,.33,.58,COLOR.wood);
 ball(m,.88,.64,-.42,.16,COLOR.yellow,.5);ball(m,.88,.64,.42,.16,COLOR.yellow,.5);
 if(state.sensors){ball(m,-.15,2.54,0,.18,COLOR.orange,.6)}
}
function drawPackager(a){const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),p=a.params,t=state.clock,period=p.cycle_s,phase=(t%period)/period,w=2.2;
 box(m,0,.65,0,w,.22,1.35,COLOR.steel);box(m,0,.81,0,w,.045,1.1,COLOR.black);
 for(let x of [-.88,.88])for(let z of [-.58,.58])box(m,x,.34,z,.10,.68,.10,COLOR.silver);
 for(let z of [-.73,.73]){box(m,0,1.4,z,.12,1.65,.11,COLOR.white);box(m,0,2.2,z,.18,.18,.16,COLOR.steel)}box(m,0,2.23,0,.30,.15,1.52,COLOR.blue);
 let lower=.17+.40*Math.max(0,Math.sin(2*Math.PI*phase));box(m,0,1.96-lower,0,.83,.18,1.3,COLOR.orange);box(m,0,1.78-lower,0,.65,.09,.88,COLOR.silver);
 for(let i=0;i<2;i++){let px=((t/p.cycle_s+i*.52)*2.2)%2.2-1.1;box(m,px,1.0,0,p.carton_width,.37,.7,COLOR.wood);box(m,px,1.22,0,p.carton_width*.82,.02,.61,COLOR.orange)}
 box(m,1.17,1.48,-.74,.27,.52,.14,COLOR.navy);box(m,1.17,1.5,-.83,.21,.24,.03,COLOR.cyan);ball(m,0,2.37,-.6,.12,COLOR.green,.7);
}
function drawRFID(a){if(!state.sensors)return;const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),p=a.params,t=state.clock;
 for(let z of [-1,1]){box(m,0,1.1,z,.18,2.2,.18,COLOR.silver);box(m,0,1.55,z,.21,.33,.22,COLOR.blue);ball(m,-.11,1.55,z,.12,COLOR.cyan,.6)}box(m,0,2.24,0,.2,.18,2.19,COLOR.silver);box(m,0,2.35,0,.44,.22,.52,COLOR.blue);
 const pulse=.1+.06*Math.sin(2*t);for(let z of [-.72,.72]){ball(m,0,1.3,z,.16+pulse,COLOR.cyan,.65)}
 for(let z=-.9;z<=.9;z+=.3)box(m,0,.018,z,.65,.012,.025,COLOR.cyan);
}
function drawCamera(a){if(!state.sensors)return;const p=a.params,m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),h=p.height;
 cyl(m,0,h/2,0,.08,h,.08,COLOR.steel);box(m,0,h,0,.24,.12,.24,COLOR.silver);box(m,0,h+.08,.24,.3,.25,.57,COLOR.white);cyl(m,0,h+.08,.59,.17,.15,.17,COLOR.black,[Math.PI/2,0,0]);ball(m,0,h+.08,.68,.12,COLOR.cyan,.6);
 if(state.activeView==='vision'){const f=p.fov_deg*Math.PI/180,dist=p.range_m*.42;line3(transform(m,[0,h,.6]),transform(m,[Math.tan(f/2)*dist,0,dist]),.018,COLOR.cyan);line3(transform(m,[0,h,.6]),transform(m,[-Math.tan(f/2)*dist,0,dist]),.018,COLOR.cyan)}
}
function drawRack(a){const p=a.params,m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),w=p.width,d=p.depth,h=p.height;
 for(let x of [-w/2,w/2])for(let z of [-d/2,d/2])box(m,x,h/2,z,.09,h,.09,COLOR.blue);for(let i=1;i<=p.shelves;i++){let y=.15+i*(h-.2)/(p.shelves+0.3);box(m,0,y,0,w,.10,d,COLOR.silver);for(let x=-w/2+.45;x<w/2;x+=.85){box(m,x,y+.25,0,.57,.40,d*.58,COLOR.wood);box(m,x,y+.46,0,.56,.07,d*.50,COLOR.orange)}}
}
function drawRoutes(){if(!state.fleet.route)return;const pts=state.fleet.route.waypoints;for(let i=0;i<pts.length-1;i++){line3([pts[i][0],.065,pts[i][1]],[pts[i+1][0],.065,pts[i+1][1]],.07,COLOR.cyan);ball(I(),pts[i][0],.08,pts[i][1],.14,COLOR.green,.65)}ball(I(),pts.at(-1)[0],.08,pts.at(-1)[1],.20,COLOR.yellow,.5)}

// --- Version 0.12: offline glTF binary reference-CAD importer (no third-party CDN). ---
// Supports the project's trusted, triangulated local GLB assets. Does not import STEP,
// skinning, animation, textures or arbitrary external URLs.
const cadLibrary={};
const CAD_FILES={cnc:'cnc_vertical_reference.glb', conveyor:'conveyor_pallet_reference.glb', cobot:'cobot_ur10e_reference.glb',gantry:'overhead_xyz_gantry_reference.glb',press_brake:'press_brake_reference.glb',column_drill:'column_drill_reference.glb',robot_heavy:'heavy_robot_fenced_reference.glb'};
function parseCADGlb(buffer,type){
 const dv=new DataView(buffer);
 if(dv.getUint32(0,true)!==0x46546c67||dv.getUint32(4,true)!==2)throw Error('Unsupported local GLB');
 let ptr=12,json=null,bin=null;
 while(ptr+8<=buffer.byteLength){const len=dv.getUint32(ptr,true),kind=dv.getUint32(ptr+4,true);ptr+=8;
  if(ptr+len>buffer.byteLength)throw Error('Truncated CAD geometry');
  if(kind===0x4e4f534a)json=JSON.parse(new TextDecoder().decode(new Uint8Array(buffer,ptr,len)));
  if(kind===0x004e4942)bin=new DataView(buffer,ptr,len);
  ptr+=len;
 }
 if(!json||!bin||!Array.isArray(json.meshes))throw Error('GLB missing geometry');
 function component(idx,row,j){const a=json.accessors[idx],v=json.bufferViews[a.bufferView],n={SCALAR:1,VEC2:2,VEC3:3,VEC4:4}[a.type]||1;
  const size={5121:1,5123:2,5125:4,5126:4}[a.componentType];if(!size)throw Error('Unexpected CAD component');
  const stride=v.byteStride||n*size,off=(v.byteOffset||0)+(a.byteOffset||0)+row*stride+j*size;
  if(off<0||off+size>bin.byteLength)throw Error('CAD accessor out of bounds');
  return a.componentType===5126?bin.getFloat32(off,true):a.componentType===5125?bin.getUint32(off,true):a.componentType===5123?bin.getUint16(off,true):bin.getUint8(off);
 }
 const parts=[],meshCache=new Map();
 function meshParts(meshIndex){if(meshCache.has(meshIndex))return meshCache.get(meshIndex);
  const output=[];
  for(const primitive of json.meshes[meshIndex].primitives||[]){if((primitive.mode??4)!==4||primitive.attributes.POSITION===undefined)continue;
   const positions=primitive.attributes.POSITION,a=json.accessors[positions],index=primitive.indices;
   const count=index===undefined?a.count:json.accessors[index].count;
   if(count>1200000)throw Error('CAD exceeds mesh budget');
   const flat=new Float32Array(count*6);let k=0;
   for(let i=0;i<count;i+=3){let p=[];for(let j=0;j<3;j++){let idx=index===undefined?i+j:component(index,i+j,0);p.push([0,1,2].map(c=>component(positions,idx,c)));}
    const u=sub(p[1],p[0]),v=sub(p[2],p[0]),normal=norm([u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]);
    for(const vertex of p){flat.set([...vertex,...normal],k);k+=6}
   }
   let color=json.materials?.[primitive.material??-1]?.pbrMetallicRoughness?.baseColorFactor?.slice(0,3)||[.68,.78,.84];
   output.push({vertices:flat,color});
  }
  meshCache.set(meshIndex,output);return output;
 }
 function qmat(q){const [x,y,z,w]=q;return [1-2*(y*y+z*z),2*(x*y+z*w),2*(x*z-y*w),0,
 2*(x*y-z*w),1-2*(x*x+z*z),2*(y*z+x*w),0,
 2*(x*z+y*w),2*(y*z-x*w),1-2*(x*x+y*y),0,0,0,0,1]}
 function nodeLocal(n){if(n.matrix)return n.matrix;let m=tr(...(n.translation||[0,0,0]));if(n.rotation)m=mul(m,qmat(n.rotation));if(n.scale)m=mul(m,sc(...n.scale));return m}
 function traverse(id,parent){const node=json.nodes[id],transformLocal=mul(parent,nodeLocal(node));
  if(node.mesh!==undefined){for(const part of meshParts(node.mesh)){const shape=`cad_${type}_${parts.length}`;G[shape]=part.vertices;parts.push({shape,transform:transformLocal,color:part.color})}}
  for(const child of node.children||[])traverse(child,transformLocal);
 }
 const scene=json.scenes?.[json.scene||0];if(!scene)throw Error('Missing CAD scene');
 for(const id of scene.nodes||[])traverse(id,I());
 return parts;
}
function bindCadMesh(renderer,name,data){if(renderer)FTGraphics.activateMesh(renderer,name,data);}
async function loadReferenceCad(){if(!main||main.software){$('cadAssetStatus').textContent='LOW-DETAIL SOFTWARE FALLBACK';return;}
 const target={...CAD_FILES};for(const m of Object.values(heavyModels))target['heavy_'+m.id]=m.id+'.glb';
 for(const m of Object.values(oemModels))if(m.imported)target['oem_'+m.id]='@oem:'+m.id;
 for(const [type,name] of Object.entries(target)){
  try{const response=await fetch(name.startsWith('@oem:')?'/api/v1/cobots/model?id='+encodeURIComponent(name.slice(5)):'/cad_models/'+name);if(!response.ok)throw Error('HTTP '+response.status);
   const pieces=parseCADGlb(await response.arrayBuffer(),type);cadLibrary[type]=pieces;
   
   event('Loaded original '+type+' reference CAD: '+pieces.length+' parts','ok');
  }catch(error){event('Reference CAD unavailable for '+type+': '+error.message,'warn')}
 }
 const types=Object.keys(cadLibrary).length;$('cadAssetStatus').textContent=types+'/'+Object.keys(target).length+' CAD ASSEMBLIES';
}
function drawReferenceCad(a){const k=a.type==='robot_heavy'&&a.params.robot_model_id?'heavy_'+a.params.robot_model_id:a.type==='cobot_oem'?'oem_'+a.params.oem_model_id:a.type;const pieces=cadLibrary[k];if(!pieces)return false;
 const base=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));
 for(const part of pieces)drawCalls.push({shape:part.shape,m:mul(base,part.transform),color:part.color,glow:0});
 return true;
}
function drawReferenceConveyorProducts(a){const p=a.params,m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),t=state.clock*p.speed_mps*p.direction;
 for(let i=0;i<2;i++){const x=((t+i*p.length*.5)%p.length+p.length)%p.length-p.length/2;
 box(m,x,1.02,0,.43,.22,.43,COLOR.wood);box(m,x,1.15,0,.35,.03,.35,COLOR.orange)}
}

function drawGantryProxy(a){const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));for(const x of [-4.1,4.1])for(const z of [-2.4,2.4])box(m,x,1.6,z,.24,3.2,.24,COLOR.steel);for(const z of [-2.4,2.4])box(m,0,3.38,z,8.6,.37,.3,COLOR.silver);box(m,1.15,3.7,0,.35,.28,5.0,COLOR.blue);box(m,1.15,2.85,.64,.28,1.55,.28,COLOR.orange)}
function drawSpecialFallback(a){
 const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));
 if(a.type==='press_brake'){
  for(const x of [-1.7,1.7])box(m,x,1.25,0,.38,2.5,1.7,COLOR.steel);
  box(m,0,2.3,0,3.9,.35,1.65,COLOR.blue);box(m,0,1.45,0,3.7,.25,.36,COLOR.silver);
  box(m,0,.82,0,3.8,.2,1.7,COLOR.dark);return;
 }
 if(a.type==='column_drill'){
  box(m,0,.13,0,.8,.26,.9,COLOR.steel);prim(m,'cylinder',0,1.03,-.16,.21,1.8,.21,COLOR.silver);
  box(m,0,1.88,.04,.59,.37,.71,COLOR.blue);box(m,.06,.9,.12,.62,.09,.61,COLOR.steel);return;
 }
 if(a.type==='robot_heavy'){
  const side=a.params.cage_size_m;
  box(m,0,-.025,0,side,.05,side,COLOR.steel);
  for(const x of [-side/2,side/2])for(const z of [-side/2,side/2])box(m,x,1.4,z,.09,2.8,.09,COLOR.yellow);
  for(const z of [-side/2,side/2])box(m,0,2.75,z,side,.07,.06,COLOR.silver);
  for(const x of [-side/2,side/2])box(m,x,2.75,0,.06,.07,side,COLOR.silver);
  box(m,0,.40,0,.78,.8,.76,COLOR.orange);box(m,.35,1.4,0,.32,1.6,.35,COLOR.orange);
  box(m,1.1,2.0,0,1.1,.28,.3,COLOR.orange);return;
 }
}
function drawVisualFence(a){const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),s=a.params.cage_size_m,half=s/2,h=2.7;
 for(const x of [-half,half])for(const z of [-half,half])box(m,x,h/2,z,.09,h,.09,COLOR.yellow);
 for(const x of [-half,half])for(const y of [.2,1.4,h-.12])box(m,x,y,0,.04,.045,s,COLOR.steel);
 for(const z of [-half,half])for(const y of [.2,1.4,h-.12])box(m,0,y,z,s,.045,.04,COLOR.steel);
 box(m,half-.1,1.1,half*.45,.14,2.2,.38,a.params.gate_state===0?COLOR.green:COLOR.red)}
function createDrawCalls(){drawCalls=[];drawHall();for(const a of state.assets){if(factoryMotion&&a.id==='cobot-01'&&Math.hypot(a.x-factoryMotion.factory_origin_m[0],a.z-factoryMotion.factory_origin_m[2])<.1&&factoryMotion.tracks.some(t=>t.robot_id==='robot_1'))continue;if(state.customMeshes[a.id]){const p=a.params,dim={x:p.width||p.length||2,y:p.height||2,z:p.depth||p.width||1.3};prim(xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180)),state.customMeshes[a.id],0,dim.y/2,0,dim.x,dim.y,dim.z,COLOR.silver)}else if(a.type==='cnc'){if(!drawReferenceCad(a))drawCNC(a)}else if(a.type==='conveyor'){if(drawReferenceCad(a))drawReferenceConveyorProducts(a);else drawConveyor(a)}else if(a.type==='cobot'){if(activeBridge?.asset_id===a.id&&selectedBridgeCandidate())drawCobot(a);else if(!drawReferenceCad(a))drawCobot(a)}else if(a.type==='forklift')drawForklift(a);else if(a.type==='packager')drawPackager(a);else if(a.type==='rfid')drawRFID(a);else if(a.type==='camera')drawCamera(a);else if(a.type==='rack')drawRack(a);else if(a.type==='gantry'){if(!drawReferenceCad(a))drawGantryProxy(a)}else if(a.type==='robot_heavy'){if(drawReferenceCad(a))drawVisualFence(a);else drawSpecialFallback(a)}else if(a.type==='cobot_oem'){if(!drawReferenceCad(a)){const m=xform(tr(a.x,0,a.z),ry(a.yaw*Math.PI/180));box(m,0,.14,0,1.1,.28,1.1,COLOR.orange);box(m,0,.40,0,.45,.5,.45,COLOR.silver)}}else if(['press_brake','column_drill'].includes(a.type)){if(!drawReferenceCad(a))drawSpecialFallback(a)}}drawRoutes();drawFactoryMotion()}
function renderGL(ctx,cam){if(!FTGraphics.canRender(ctx))return;if(ctx.software){renderSoftware(ctx,cam);return}const {gl,canvas,prog,u,meshes}=ctx,rect=canvas.getBoundingClientRect(),{w,h}=FTGraphics.size(rect);if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}gl.viewport(0,0,w,h);gl.disable(gl.CULL_FACE);gl.clearColor(233/255,237/255,241/255,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(prog);gl.uniformMatrix4fv(u.pv,false,new Float32Array(pvMat(cam,w/h)));for(const d of drawCalls){if(!meshes[d.shape]&&G[d.shape])bindCadMesh(ctx,d.shape,G[d.shape]);const mesh=meshes[d.shape]||FTGraphics.activateMesh(ctx,d.shape,G[d.shape]);if(!mesh)continue;if(!mesh)continue;gl.bindVertexArray(mesh.vao);gl.uniformMatrix4fv(u.model,false,new Float32Array(d.m));gl.uniform3fv(u.color,new Float32Array(d.color));gl.uniform1f(u.glow,d.glow);gl.drawArrays(gl.TRIANGLES,0,mesh.count)}gl.bindVertexArray(null)}

/* Full procedural-mesh perspective software renderer when the browser blocks GPU WebGL.
   This renders the SAME triangles, world transforms, and cameras as WebGL; it is not a
   flat 2D hall drawing. Lower frame rate is expected without GPU acceleration. */

function parseOBJ(text){
 const pts=[],tri=[],lines=text.split(/\r?\n/);let faces=0;
 for(const raw of lines){const line=raw.trim();if(!line||line.startsWith('#'))continue;const words=line.split(/\s+/);
  if(words[0]==='v'&&words.length>=4){const p=words.slice(1,4).map(Number);if(p.some(x=>!Number.isFinite(x)))throw Error('Invalid OBJ vertex');pts.push(p);if(pts.length>100000)throw Error('OBJ vertex limit exceeded')}
  else if(words[0]==='f'&&words.length>=4){const ids=words.slice(1).map(v=>{const index=parseInt(v.split('/')[0],10);if(!Number.isInteger(index)||index===0)throw Error('Invalid OBJ face index');const id=index<0?pts.length+index:index-1;if(id<0||id>=pts.length)throw Error('OBJ references a missing vertex');return id});for(let i=1;i<ids.length-1;i++){tri.push([pts[ids[0]],pts[ids[i]],pts[ids[i+1]]]);faces++;if(faces>50000)throw Error('OBJ >50k triangles is not supported')}}
 }
 if(!tri.length)throw Error('OBJ has no triangulatable faces');
 const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];for(const pt of pts)for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],pt[k]);hi[k]=Math.max(hi[k],pt[k])}
 const center=lo.map((v,k)=>(v+hi[k])/2),dim=lo.map((v,k)=>Math.max(1e-8,hi[k]-v)),verts=[];
 for(const face of tri){const transformed=face.map(pt=>pt.map((v,k)=>(v-center[k])/dim[k]));const n=norm(cross(sub(transformed[1],transformed[0]),sub(transformed[2],transformed[0])));for(const p of transformed)verts.push(...p,...n)}
 return {shape:'obj_'+(Object.keys(G).length+1),vertices:new Float32Array(verts),triangles:faces};
}
function registerCustomMesh(key,vertices){G[key]=vertices;}
function exportOBJ(){createDrawCalls();const chunks=['# ForgeTwin World Engine 0.4 procedural world snapshot','# metres | Y up | all equipment simulated'];let count=0;
 for(const [i,d] of drawCalls.entries()){const verts=G[d.shape];if(!verts)continue;chunks.push('g primitive_'+i);for(let k=0;k<verts.length;k+=6){const p=transform(d.m,[verts[k],verts[k+1],verts[k+2]]);chunks.push('v '+p.map(x=>x.toFixed(5)).join(' '))}for(let j=0;j<verts.length/6;j+=3){chunks.push(`f ${count+j+1} ${count+j+2} ${count+j+3}`)}count+=verts.length/6}
 saveFile(chunks.join('\n'),'forgetwin-factory-world.obj','text/plain');event('Procedural 3D world OBJ snapshot exported','ok')
}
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
function cameraFromAsset(){const a=asset(state.cctv);if(!a)return null;const yaw=a.yaw*Math.PI/180,range=a.params.range_m||10,h=a.params.height;return {eye:[a.x,h,a.z],target:[a.x+Math.sin(yaw)*Math.min(range,8),1.05,a.z+Math.cos(yaw)*Math.min(range,8)],up:[0,1,0]}}
function setupPreview(c){if(!c.isConnected)return;if(preview&&preview.canvas!==c){FTGraphics.release(preview);preview=null}try{preview=makeRenderer(c)}catch(e){console.error('camera preview renderer',e);preview=null}}
function updateLabels(){const root=$('sceneLabels');root.replaceChildren();if(!state.labels)return;const cv=$('glscene'),cam=viewCamera();for(const a of state.assets){const height={cnc:2.9,conveyor:1.7,cobot:2.1,forklift:2.75,packager:2.75,rfid:2.65,camera:5,rack:3.4,gantry:4.6}[a.type]||1.9;const loc=a.type==='forklift'&&state.fleet.pos?state.fleet.pos:[a.x,a.z];const pos=projectedPoint([loc[0],height,loc[1]],cv,cam);if(!pos)continue;const label=document.createElement('div');label.className='scene-label'+(a.id===state.selected?' selected':'');label.dataset.asset=a.id;label.style.left=pos[0]+'px';label.style.top=pos[1]+'px';label.textContent=a.id.toUpperCase();root.append(label)}}

function simulatedParcelPos(a,i){const p=a.params,t=state.clock*p.speed_mps*p.direction,travel=t+i*p.length/3,along=((travel%p.length+p.length)%p.length)-p.length/2,yaw=a.yaw*Math.PI/180;
 return {id:`${a.id}-PKG-${Math.floor(travel/p.length)}-${i}`,x:a.x+Math.cos(yaw)*along,z:a.z-Math.sin(yaw)*along};
}
function auditSyntheticSensors(){
 const r=state.sensorAudit,readers=state.assets.filter(a=>a.type==='rfid'),cameras=state.assets.filter(a=>a.type==='camera');
 for(const a of state.assets.filter(a=>a.type==='conveyor'))for(let i=0;i<3;i++){
   const pkg=simulatedParcelPos(a,i);
   for(const reader of readers){if(Math.hypot(pkg.x-reader.x,pkg.z-reader.z)<=reader.params.range_m)r.rfid.add(pkg.id)}
   for(const camera of cameras){const dx=pkg.x-camera.x,dz=pkg.z-camera.z,dist=Math.hypot(dx,dz),yaw=camera.yaw*Math.PI/180;
     if(dist<=camera.params.range_m&&dist>0.1){const forward=[Math.sin(yaw),Math.cos(yaw)],d=dx/dist*forward[0]+dz/dist*forward[1];if(d>=Math.cos(camera.params.fov_deg*Math.PI/360))r.optical.add(pkg.id)}
   }
 }
 // Bound memory; this is a disposable demonstration buffer, not a retention system.
 if(r.rfid.size>1500)r.rfid.clear();if(r.optical.size>1500)r.optical.clear();
}
function updateMotion(dt){if(!state.playing)return;state.clock+=dt*state.speed;if(factoryMotion&&state.clock>=factoryMotion.duration_s){state.clock=factoryMotion.duration_s;state.playing=false;updatePlaybackUI()}if(bridgePlaying&&selectedBridgeCandidate()){bridgeElapsed+=dt*state.speed;if(bridgeElapsed>=selectedBridgeCandidate().duration_s){bridgeElapsed=selectedBridgeCandidate().duration_s;bridgePlaying=false;renderInspector()}} if(Math.floor(state.clock*2)!==state.sensorAudit.last){state.sensorAudit.last=Math.floor(state.clock*2);auditSyntheticSensors()} if(motionTween){motionTween.elapsed+=dt*state.speed;const f=Math.min(1,motionTween.elapsed/motionTween.duration),s=f*f*(3-2*f);state.robot.joints=motionTween.start.map((v,i)=>v+(motionTween.end[i]-v)*s);if(f>=1)motionTween=null}
 let fl=asset('forklift-01');if(fl&&state.fleet.route){const way=state.fleet.route.waypoints,speed=fl.params.max_speed_mps,delta=dt*state.speed*speed;state.fleet.distance+=delta;let dist=state.fleet.distance,total=state.fleet.route.distance_m;if(dist>=total){state.fleet.pos=way.at(-1);state.fleet.route=null;event('Forklift arrived at virtual destination','ok')}else{for(let i=0;i<way.length-1;i++){const a=way[i],b=way[i+1],len=Math.abs(a[0]-b[0])+Math.abs(a[1]-b[1]);if(dist<=len){let r=len===0?0:dist/len;state.fleet.pos=[a[0]+(b[0]-a[0])*r,a[1]+(b[1]-a[1])*r];state.fleet.heading=Math.atan2(-(b[1]-a[1]),b[0]-a[0]);break}dist-=len}}}
 const bucket=Math.floor(state.clock/15);if(bucket!==state.lastSensorBucket){state.lastSensorBucket=bucket;if(bucket>0){event(`Synthetic RFID: carton PKG-${String(bucket).padStart(4,'0')} checked`, 'ok');if(bucket%3===0)event('CCTV virtual view: optical count reconciled with RFID','ok')}}}
let ftLastDraw110=0;function animate(now){if(!FTGraphics.visible()){lastTime=now;requestAnimationFrame(animate);return}if(now-ftLastDraw110<(main?.software?125:40)){requestAnimationFrame(animate);return}ftLastDraw110=now;const dt=Math.min(.25,Math.max(0,(now-lastTime)/1000||0));lastTime=now;updateMotion(dt);createDrawCalls();if(main){renderGL(main,viewCamera());if(preview&&preview.canvas.isConnected&&state.activeView==='vision'){const c=cameraFromAsset();if(c)renderGL(preview,c)}if(preview&&!preview.canvas.isConnected){FTGraphics.release(preview);preview=null;}}
 if(state.frames++%10===0){updateLabels();$('clockText').textContent=new Date(state.clock*1000).toISOString().substring(11,19);if(factoryMotion){$('fmTime').textContent=fmSeconds(state.clock)+' / '+fmSeconds(factoryMotion.duration_s);$('fmSeek').value=factoryMotion.duration_s?Math.round(1000*state.clock/factoryMotion.duration_s):0;}$('vehicleStatus').textContent=state.fleet.route?'MOVING':'IDLE';$('runningCount').textContent=String(state.playing?Math.max(0,state.assets.filter(a=>!['rfid','camera','rack'].includes(a.type)).length):0);$('activeParts').textContent=String(2+Math.floor(state.clock/12)%4)}
 if(now-state.lastFps>1100){$('fps').textContent=(main&&main.software?'SOFTWARE 3D · ':'')+Math.round((main&&main.software?main.softwareFrames:state.frames)*1000/Math.max(1,now-state.lastFps||1000))+' FPS';state.frames=0;if(main&&main.software)main.softwareFrames=0;state.lastFps=now}
 requestAnimationFrame(animate)}
function pick(clientX,clientY){const canvas=$('glscene'),r=canvas.getBoundingClientRect(),cam=viewCamera();let best=null,min=50;for(const a of state.assets){const loc=a.type==='forklift'&&state.fleet.pos?state.fleet.pos:[a.x,a.z],p=projectedPoint([loc[0],1.15,loc[1]],canvas,cam);if(!p)continue;const dist=Math.hypot(p[0]-(clientX-r.left),p[1]-(clientY-r.top));if(dist<min){min=dist;best=a.id}}return best}
function setupInput(){const cv=$('glscene');cv.addEventListener('contextmenu',e=>e.preventDefault());cv.addEventListener('pointerdown',e=>{cv.setPointerCapture(e.pointerId);pointer={x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,button:e.button,moved:false};cv.classList.add('dragging')});cv.addEventListener('pointermove',e=>{if(!pointer)return;let dx=e.clientX-pointer.x,dy=e.clientY-pointer.y;pointer.x=e.clientX;pointer.y=e.clientY;pointer.moved ||= Math.hypot(e.clientX-pointer.startX,e.clientY-pointer.startY)>4;if(!pointer.moved)return;if(pointer.button===2){state.cam.target[0]-=dx*.025;state.cam.target[2]+=dy*.025}else if(state.mode==='orbit'){state.cam.yaw-=dx*.006;state.cam.pitch=Math.max(.12,Math.min(1.5,state.cam.pitch+dy*.006))}else if(state.mode==='move'){let p=pointOnFloor(e.clientX,e.clientY),a=sel();if(p&&a){a.x=Math.round(Math.max(-11.0,Math.min(11.0,p[0]))*4)/4;a.z=Math.round(Math.max(-7.0,Math.min(7.0,p[1]))*4)/4;markDirty()}}});cv.addEventListener('pointerup',e=>{if(pointer&&!pointer.moved){let id=pick(e.clientX,e.clientY);if(state.mode==='target'){const p=pointOnFloor(e.clientX,e.clientY),rob=asset('cobot-01');if(p&&rob){state.robot.dest=[+(p[0]-rob.x).toFixed(2),.9,+(p[1]-rob.z).toFixed(2)];state.selected=rob.id;state.tab='operations';changeView('robotics');renderInspector()}}else if(id)setSelected(id)}pointer=null;cv.classList.remove('dragging')});cv.addEventListener('pointercancel',()=>{pointer=null;cv.classList.remove('dragging')});cv.addEventListener('wheel',e=>{e.preventDefault();state.cam.dist=Math.max(5,Math.min(60,state.cam.dist*Math.exp(e.deltaY*.0009)))},{passive:false});cv.addEventListener('keydown',e=>{const a=sel();if(!a)return;const k={ArrowLeft:[-.25,0],ArrowRight:[.25,0],ArrowUp:[0,-.25],ArrowDown:[0,.25]};if(k[e.key]&&state.mode==='move'){e.preventDefault();a.x=Math.max(-11,Math.min(11,a.x+k[e.key][0]));a.z=Math.max(-7,Math.min(7,a.z+k[e.key][1]));markDirty();renderInspector()}});
 for(const b of document.querySelectorAll('#workspaceNav button'))b.onclick=()=>changeView(b.dataset.view);
 for(const [id,mode] of [['orbitMode','orbit'],['moveMode','move'],['targetMode','target']])$(id).onclick=()=>{state.mode=mode;updateToolButtons();toast(mode==='move'?'Drag to move the selected asset (save to persist)':mode==='target'?'Click a target on the floor for the virtual cobot':'Drag to orbit, right-drag to pan')};
 $('addAsset').onclick=addNewAsset;
 $('saveWorld').onclick=save;$('revertWorld').onclick=reload;$('downloadWorld').onclick=exportWorld;$('downloadOBJ').onclick=exportOBJ;
 $('resetScene').onclick=$('homeView').onclick=()=>{state.cam={yaw:.73,pitch:.71,dist:28,target:[0,1,0]};toast('Camera reset')};
 for(const [key,toggle] of [['gridToggle','grid'],['sensorToggle','sensors'],['labelToggle','labels']])$(key).onclick=()=>{state[toggle]=!state[toggle];$(key).classList.toggle('active',state[toggle])};
 $('playPause').onclick=()=>{state.playing=!state.playing;updatePlaybackUI();event(state.playing?'3D motion resumed':'3D motion paused')};
 $('stepButton').onclick=()=>{state.playing=false;updatePlaybackUI();state.clock=Math.min(factoryMotion?factoryMotion.duration_s:Infinity,state.clock+1);createDrawCalls();refreshFactoryMotion();event('Virtual clock advanced +1s')};
 $('speedFactor').onchange=()=>{state.speed=Number($('speedFactor').value);event('Motion clock set to '+state.speed+'×')};
 for(const [id,tab] of [['propertiesTab','properties'],['logicTab','operations'],['evidenceTab','evidence']])$(id).onclick=()=>{state.tab=tab;renderInspector()};
 document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();save()}if(e.key==='Escape'&&state.mode!=='orbit'){state.mode='orbit';updateToolButtons()}})
}
async function boot(){setupInput();factoryMotionInit();updatePlaybackUI();
 try{const data=await getJSON('/api/v1/heavy-robots');heavyModels=Object.fromEntries(data.models.map(x=>[x.id,x]));
   const select=$('robotModelSelect');for(const m of data.models){let o=document.createElement('option');o.value=m.id;o.textContent=m.name+' · '+m.payload_kg+' kg';select.append(o)}
   const change=()=>(select.hidden=$('newAssetType').value!=='robot_heavy');$('newAssetType').onchange=change;change();
 }catch(e){event('Heavy robot catalog unavailable: '+e.message,'warn')}
try{const data=await getJSON('/api/v1/cobots/catalog');oemModels=Object.fromEntries(data.models.map(m=>[m.id,m]));
   const chooser=$('oemModelSelect');for(const m of data.models){const opt=document.createElement('option');opt.value=m.id;opt.textContent=(m.imported?'✓ ':'— ')+m.vendor+' '+m.model;opt.disabled=!m.imported;chooser.append(opt)}
   const first=data.models.find(m=>m.imported);if(first)chooser.value=first.id;
   const update=()=>{$('robotModelSelect').hidden=$('newAssetType').value!=='robot_heavy';chooser.hidden=$('newAssetType').value!=='cobot_oem'};
   $('newAssetType').onchange=update;update();
 }catch(e){event('OEM cobot catalog unavailable: '+e.message,'warn')}
try{main=makeRenderer($('glscene'));if(!main){$('glError').hidden=false;event('WebGL 2 unavailable: use Chromium, Firefox or Edge with GPU enabled','warn')}else{ready=true;if(main.software){$('fps').textContent='SOFTWARE 3D';document.querySelector('.scene-pill').textContent='SOFTWARE 3D · HALL 01';$('hint').textContent='Software 3D renderer active (GPU WebGL unavailable) · Orbit · Zoom';event('GPU WebGL unavailable; procedural 3D software renderer enabled','warn')}}}catch(e){$('glError').hidden=false;$('glError').textContent='WebGL error: '+e.message;event(e.message,'warn')}
 try{applyScene(await getJSON('/api/v1/world3d'));event('3D workspace loaded, '+state.assets.length+' procedural machine assets','ok')}catch(e){toast('Cannot load scene: '+e.message,true);event('Scene load failed: '+e.message,'warn')}
 await loadReferenceCad();if(new URLSearchParams(location.search).get('factory_motion')==='handoff'){
   try{let raw=sessionStorage.getItem('forgetwin-v045-motion-handoff');if(!raw)throw Error('No handed-off station in this browser tab');factoryMotionRequest=JSON.parse(raw);$('fmMountX').value=factoryMotionRequest.factory_origin_m?.[0]??-3;$('fmMountZ').value=factoryMotionRequest.factory_origin_m?.[2]??2;await compileFactoryMotion();sessionStorage.removeItem('forgetwin-v045-motion-handoff');}catch(e){event('Workcell handoff: '+e.message,'warn')}
 }state.activeView='factory';state.tab='properties';changeView('factory');const requested=new URLSearchParams(location.search).get('plan_id');if(requested)await loadRobotBridge(requested);else await loadRobotBridge();state.lastFps=performance.now();lastTime=performance.now();requestAnimationFrame(animate);
 window.addEventListener('beforeunload',e=>{if(state.dirty){e.preventDefault();e.returnValue=''}});
}
document.addEventListener('DOMContentLoaded',boot);

function makeRenderer(canvas){return FTGraphics.create(canvas,buildRenderer110,()=>{createDrawCalls()});}
