'use strict';
/* ForgeTwin External Axis Studio v0.31: read-only robot/stage simulation. */
(()=>{
 const $=id=>document.getElementById(id);
 const clone=x=>JSON.parse(JSON.stringify(x));
 const fmt=(x,n=2)=>Number(x).toFixed(n);
 const canvas=$('viewport'),ctx=canvas.getContext('2d');
 let config=null,output=null,sweep=null,selected=0,revision=0;
 let yaw=-.82,pitch=.49,zoom=1.43,playing=false,tFraction=0,lastTime=0,drag=null,showPath=true,fixtureOn=false;
 const message=(m,bad=false)=>{$('message').textContent=m;$('message').classList.toggle('error',bad)};
 async function api(path,payload){const response=await fetch(path,payload===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  const data=await response.json();if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);return data;}
 const nums=x=>x.map(v=>Number(v));
 function invalidate(note='Settings changed. Generate a new study before using existing results.'){
  revision++;output=null;sweep=null;tFraction=0;playing=false;$('play').textContent='▶';
  $('mStatus').textContent='OUT OF DATE';$('mTime').textContent='—';$('mSamples').textContent='—';$('mClearance').textContent='—';
  $('strategyRows').replaceChildren(par('Generate again to compare motion time.'));
  $('collisionResults').replaceChildren(par('Clearance study stale.'));
  $('timeline').replaceChildren(par('Generate trajectory.'));
  $('sweep').replaceChildren(par('Run placement sweep for the current rail configuration.'));
  $('traceStatus').textContent='Study out of date';message(note);draw();}
 function par(text,tag='p'){const p=document.createElement(tag);p.textContent=text;return p;}
 function field(parent,label,value,cb,opt={}){let outer=document.createElement('label');outer.textContent=label;let inp=document.createElement('input');inp.type=opt.type||'number';if(inp.type==='number'){inp.step=String(opt.step??.01);if(opt.min!==undefined)inp.min=String(opt.min);if(opt.max!==undefined)inp.max=String(opt.max)}inp.value=inp.type==='number'?String(Number(value.toFixed?.(4)??value)):value;
  inp.onchange=()=>{if(inp.type==='number'&&!Number.isFinite(Number(inp.value))){message('Enter a finite value.',true);return}cb(inp.type==='number'?Number(inp.value):inp.value)};
  outer.append(inp);parent.append(outer);return inp;}
 function renderAxes(){if(!config)return;let host=$('axisInputs');host.replaceChildren();const a=config.external_axis,n=a.start_m.length;
  ['X','Y','Z'].slice(0,n).forEach((axis,i)=>{let box=document.createElement('div');box.className='axisRow';box.append(par(`${axis} transport axis`,'h4'));
   field(box,'Travel min · m',a.lower_m[i],v=>{a.lower_m[i]=v;invalidate()},{step:.05});field(box,'Travel max · m',a.upper_m[i],v=>{a.upper_m[i]=v;invalidate()},{step:.05});
   field(box,'Speed · m/s',a.velocity_m_s[i],v=>{a.velocity_m_s[i]=v;invalidate()},{min:.005,max:1,step:.05});
   field(box,'Accel · m/s²',a.acceleration_m_s2[i],v=>{a.acceleration_m_s2[i]=v;invalidate()},{min:.01,max:4,step:.05});host.append(box)});
 }
 function stageSummary(stage){return `${stage.target_axes_m.map(v=>Math.round(v*1000)).join(' / ')} mm · 6R target`;}
 function renderStages(){if(!config)return;let host=$('stageList');host.replaceChildren();
  config.stages.forEach((stage,i)=>{let button=document.createElement('button');button.className='stageButton'+(i===selected?' selected':'');let t=par(`${String(i+1).padStart(2,'0')} · ${stage.name}`,'b'),s=par(stageSummary(stage),'small');button.append(t,s);button.onclick=()=>{selected=i;renderStages();renderEditor();if(output){const op=output.operations[i];tFraction=op.start_s/Math.max(output.duration_s,.01);draw()}};host.append(button)});
  renderEditor();}
 function renderEditor(){if(!config||!config.stages.length)return;let stage=config.stages[selected];let host=$('stageEditor');host.replaceChildren();$('stageHeading').textContent=`Stage ${String(selected+1).padStart(2,'0')} · Properties`;
  field(host,'Stage label',stage.name,v=>{stage.name=v;renderStages();invalidate()}, {type:'text'});
  host.append(par('External axis position · mm','h4'));let pos=document.createElement('div');pos.className='coordinateGrid';host.append(pos);
  ['X','Y','Z'].slice(0,stage.target_axes_m.length).forEach((label,i)=>field(pos,label,stage.target_axes_m[i]*1000,v=>{stage.target_axes_m[i]=v/1000;renderStages();invalidate()},{step:10}));
  host.append(par('Robot target joint angles · degrees','h4'));let joints=document.createElement('div');joints.className='coordinateGrid';host.append(joints);
  stage.target_joints_rad.forEach((value,i)=>field(joints,`J${i+1}`,value*180/Math.PI,v=>{stage.target_joints_rad[i]=v*Math.PI/180;renderStages();invalidate()},{step:1}));
 }
 function syncSettings(){if(!config)return;config.mode=$('mode').value;config.joint_speed_rad_s=Number($('jointSpeed').value);
  config.max_axis_step_m=Number($('sampleStep').value)/1000;}
 function renderSummary(){if(!output)return;
  $('mStatus').textContent=output.status;$('mStatus').style.color=output.status==='CLEAR_PROXY'?'#80e2c7':'#f0a27c';
  $('mTime').textContent=fmt(output.duration_s)+' s';$('mSamples').textContent=String(output.samples);
  $('mClearance').textContent=output.minimum_clearance_mm===null?'N/A':fmt(output.minimum_clearance_mm,1)+' mm';
  $('traceStatus').textContent=`${output.samples} sampled poses · ${output.mode}`;
  let c=$('strategyRows');c.replaceChildren();for(let row of [{type:output.mode,time:output.duration_s,status:output.status,current:true},{type:output.comparison.alternative_mode,time:output.comparison.alternative_duration_s,status:output.comparison.alternative_status,current:false}]){
   let b=document.createElement('button');b.className='strategy'+(row.current?' selected':'');let text=document.createElement('span');text.textContent=row.type==='synchronized'?'Joint + stage synchronized':'Stage then robot joints';
   text.append(par(row.status==='CLEAR_PROXY'?'No sampled proxy contact':`Sample status: ${row.status}`,'small'));
   let seconds=par(fmt(row.time)+' s','b');b.append(text,seconds);b.onclick=()=>{if(config.mode!==row.type){config.mode=row.type;$('mode').value=row.type;invalidate();runStudy()}};c.append(b)}
  let col=$('collisionResults');col.replaceChildren();col.append(par(`Result: ${output.status}`,'h4'));
  const summary=par(`${output.contact_samples} contact samples · ${output.margin_samples} warning samples · ${output.samples} configurations`);summary.className=output.status==='CLEAR_PROXY'?'ok':'warn';col.append(summary);
  col.append(par(output.minimum_clearance_mm===null?'No declared geometry pairs to measure':`Minimum modeled gap: ${fmt(output.minimum_clearance_mm,2)} mm`));
  if(output.events.length){let first=output.events[0];let b=document.createElement('button');b.textContent=`Jump to ${first.state.toLowerCase()} at ${fmt(first.time_s)} s`;b.onclick=()=>{tFraction=first.time_s/Math.max(output.duration_s,.01);playing=false;draw()};col.append(b)}
  let timeline=$('timeline');timeline.replaceChildren();output.operations.forEach(op=>{let b=document.createElement('button');b.className='titem';b.append(par(op.name,'b'),par(`${fmt(op.duration_s)}s · axis ${fmt(op.axis_motion_s)}s / joints ${fmt(op.joint_motion_s)}s`,'small'));
   b.onclick=()=>{tFraction=op.start_s/Math.max(output.duration_s,.01);playing=false;draw()};timeline.append(b)});
 }
 async function runStudy(){if(!config)return;syncSettings();let seq=++revision;const button=$('runStudy');button.disabled=true;message('Sampling robot/axis motion and checking declared fixtures…');
  try{const response=await api('/api/v1/robot-external-axis/study',config);if(seq!==revision)return;output=response;tFraction=0;playing=false;sweep=null;
   renderSummary();draw();message(`${response.mode} study generated · ${fmt(response.duration_s)} s estimated · ${response.status}. No physical robot validation.`,response.status!=='CLEAR_PROXY');}
  catch(err){if(seq===revision){output=null;message(err.message,true);draw()}}finally{button.disabled=false}}
 async function placement(){if(!config)return;if(config.external_axis.kind!=='rail_x'){message('Placement sweep only supports X rail in this release.',true);return}syncSettings();let seq=++revision;const button=$('placements');button.disabled=true;message('Solving reference TCP at rail positions with numerical 6D IK…');
  try{let response=await api('/api/v1/robot-external-axis/placements',{...config,samples:9});if(seq!==revision)return;sweep=response;let host=$('sweep');host.replaceChildren();
   host.append(par(`${response.reachable_count} / ${response.samples.length} sampled placements converged · ${response.proxy_clear_count} proxy-clear. This is not a full workspace scan.`));
   let chart=document.createElement('div');chart.className='placementChart';response.samples.forEach((r,i)=>{let bar=document.createElement('div');bar.className='placementBar'+(r.status==='UNREACHABLE_IK'?' no':r.status!=='CLEAR_PROXY'?' margin':'');bar.style.setProperty('--bar-height','70%');
    bar.title=`Rail ${fmt(r.position_m,3)} m: ${r.status} · clearance ${r.minimum_clearance_mm??'N/A'} mm`;bar.onclick=()=>message(bar.title);chart.append(bar)});host.append(chart);
   let detail=par('X rail positions: '+response.samples.map(p=>`${fmt(p.position_m,2)}m ${p.reachable_ik?'✓':'×'}`).join(' · '));detail.className='placementDetails';host.append(detail);
   message('Placement sweep finished. Results are seed-sensitive finite IK studies, not reachability certification.');}
  catch(err){if(seq===revision)message(err.message,true)}finally{button.disabled=false}}
 function exportEvidence(){if(!output){message('Generate a study before exporting evidence.',true);return}let payload={schema:'forgetwin-robot-external-axis-v031-evidence',created_utc:new Date().toISOString(),request:config,study:output,placement_sweep:sweep,disclaimer:'Research/simulation use only; not robot safety approval.'};let blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});let url=URL.createObjectURL(blob);let a=document.createElement('a');a.href=url;a.download='forgetwin_external_axis_v031_evidence.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);}
 function toggleFixture(){if(!config)return;let obs=config.station.collision_scene?.obstacles||[];let index=obs.findIndex(o=>o.name==='Rail carriage demonstration fixture');
  if(index>=0){obs.splice(index,1);fixtureOn=false}else{obs.push({name:'Rail carriage demonstration fixture',min_m:[.58,-.06,-.18],max_m:[.70,.06,-.04]});fixtureOn=true}
  config.station.collision_scene={...config.station.collision_scene,obstacles:obs};$('addFixture').textContent=fixtureOn?'⊠ Remove test fixture':'⊞ Test fixture';invalidate('Fixture was changed. Re-run the full external-axis collision study.');}
 async function loadDemo(kind){try{const data=await api(`/api/v1/robot-external-axis/demo?kind=${encodeURIComponent(kind)}`);config=data;selected=0;fixtureOn=false;revision++;output=null;sweep=null;$('kind').value=kind;$('mode').value=data.mode;$('jointSpeed').value=data.joint_speed_rad_s;$('sampleStep').value=25;
  $('mechanismTitle').textContent=kind==='rail_x'?'6R + RAIL X':'6R + XYZ GANTRY';$('dofTag').textContent=kind==='rail_x'?'7-DOF WORKCELL STUDY':'9-DOF WORKCELL STUDY';$('addFixture').textContent='⊞ Test fixture';renderAxes();renderStages();invalidate('Demo loaded. Generate motion study.');await runStudy();}catch(e){message(e.message,true)}}
 // Perspective visualizer (geometry is a generated link chain, not articulated OEM meshes).
 function project(p){const cy=Math.cos(yaw),sy=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
  let x=p[0]-.60,y=p[1]+.15,z=p[2]-.26;let xx=cy*x-sy*y,yy=sy*x+cy*y;let depth=sp*yy+cp*z,vertical=cp*yy-sp*z;
  let sc=440*zoom/(3.+.15*depth);return [canvas.clientWidth*.50+xx*sc,canvas.clientHeight*.61-vertical*sc,depth]}
 function line(a,b,c='#476071',weight=1,dash=[]){let p=project(a),q=project(b);ctx.save();ctx.strokeStyle=c;ctx.lineWidth=weight;ctx.lineCap='round';ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(p[0],p[1]);ctx.lineTo(q[0],q[1]);ctx.stroke();ctx.restore()}
 function dot(p,c='#e7a16b',size=5){let [x,y]=project(p);ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,size,0,2*Math.PI);ctx.fill()}
 function box(lo,hi,c='#ef9b62'){let a=[[lo[0],lo[1],lo[2]],[hi[0],lo[1],lo[2]],[hi[0],hi[1],lo[2]],[lo[0],hi[1],lo[2]],[lo[0],lo[1],hi[2]],[hi[0],lo[1],hi[2]],[hi[0],hi[1],hi[2]],[lo[0],hi[1],hi[2]]];for(let j=0;j<4;j++){line(a[j],a[(j+1)%4],c,1.4);line(a[j+4],a[(j+1)%4+4],c,1.4);line(a[j],a[j+4],c,1.4)}}
 function selectedSample(){if(!output?.trajectory?.length)return null;let t=output.duration_s*tFraction,a=output.trajectory,i=0;while(i<a.length-2&&a[i+1].t_s<t)i++;
  let first=a[i],next=a[Math.min(i+1,a.length-1)],f=next.t_s>first.t_s?Math.max(0,Math.min(1,(t-first.t_s)/(next.t_s-first.t_s))):0;
  const interpolate=(u,v)=>u.map((x,j)=>x+(v[j]-x)*f);
  return {pts:first.link_points_world_m.map((p,j)=>interpolate(p,next.link_points_world_m[j])),tcp:interpolate(first.tcp_world_m,next.tcp_world_m),base:interpolate(first.base_world_m,next.base_world_m),axes:interpolate(first.external_axes_m,next.external_axes_m),time:t,clearance:first.clearance};}
 function draw(){const dpr=Math.min(2,window.devicePixelRatio||1),w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;canvas.width=Math.floor(w*dpr);canvas.height=Math.floor(h*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
  for(let i=-8;i<=13;i++){let k=i*.2;line([k,-1.2,-.3],[k,1.15,-.3],'#294154',.7);line([-1.6,k,-.3],[2.5,k,-.3],'#294154',.7)}
  line([0,0,-.3],[.25,0,-.3],'#e17d6b',3);line([0,0,-.3],[0,.25,-.3],'#66cb9a',3);line([0,0,-.3],[0,0,-.05],'#6eaee1',3);
  if(config){let axis=config.external_axis,lo=axis.lower_m,hi=axis.upper_m,bz=config.station.base_frame.translation_m[2];
   line([lo[0],-.17,bz-.20],[hi[0],-.17,bz-.20],'#a1b2bd',7);line([lo[0],.17,bz-.20],[hi[0],.17,bz-.20],'#a1b2bd',7);
   if(axis.kind==='gantry_xyz'){line([lo[0],lo[1],bz-.24],[hi[0],lo[1],bz-.24],'#507ba4',3);line([lo[0],hi[1],bz-.24],[hi[0],hi[1],bz-.24],'#507ba4',3)}
   for(const ob of (config.station.collision_scene?.obstacles||[]))box(ob.min_m,ob.max_m,'#f18d66')}
  const data=selectedSample();if(output&&showPath){let arr=output.trajectory,skip=Math.max(1,Math.floor(arr.length/500));for(let i=skip;i<arr.length;i+=skip){let a=arr[i-skip],b=arr[i];line(a.tcp_world_m,b.tcp_world_m,b.clearance.state==='CONTACT'?'#ef8174':'#39cfbd',2.2,b.motion_type==='AxisOnly'?[5,4]:[])}}
  if(data){let center=[data.base[0],data.base[1],data.base[2]-.12];box(center.map((x,i)=>x-config.external_axis.carriage_half_extent_m[i]),center.map((x,i)=>x+config.external_axis.carriage_half_extent_m[i]),'#f5d18b');
   for(let i=1;i<data.pts.length;i++){line(data.pts[i-1],data.pts[i],'#0d2835',18-i*.6);line(data.pts[i-1],data.pts[i],i<4?'#e4e9e9':'#b7c9d2',11-i*.4)}
   data.pts.forEach((p,i)=>dot(p,i===0?'#e7bd74':'#e7a36d',i===0?9:6));dot(data.tcp,'#fff2b7',8);line(data.tcp,[data.tcp[0],data.tcp[1],data.tcp[2]+.11],'#6eaee1',2.5);
   $('viewStatus').textContent='TCP WORLD '+data.tcp.map(x=>fmt(x*1000,0)).join(' / ')+' mm';}
  $('timeReadout').textContent=`${fmt((output?.duration_s||0)*tFraction)} / ${fmt(output?.duration_s||0)} s`;$('scrub').value=Math.round(tFraction*1000);
  ctx.fillStyle='#91aebb';ctx.font='11px Segoe UI';ctx.fillText('KINEMATIC MODEL · SAMPLED CLEARANCE · NOT CONTINUOUS OR CONTROLLER-VALIDATED',14,h-38)}
 function frame(ts){if(lastTime&&playing&&output){tFraction+=((ts-lastTime)/1000)*Number($('speed').value)/Math.max(output.duration_s,.01);if(tFraction>=1){playing=false;tFraction=1;$('play').textContent='↺'}draw()}lastTime=ts;requestAnimationFrame(frame)}
 canvas.addEventListener('pointerdown',e=>{drag=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)});
 canvas.addEventListener('pointermove',e=>{if(!drag)return;yaw+=(e.clientX-drag[0])*.008;pitch=Math.max(-1.25,Math.min(1.25,pitch+(e.clientY-drag[1])*.008));drag=[e.clientX,e.clientY];draw()});
 canvas.addEventListener('pointerup',()=>drag=null);canvas.addEventListener('pointercancel',()=>drag=null);
 canvas.addEventListener('wheel',e=>{e.preventDefault();zoom=Math.max(.55,Math.min(3.,zoom*(e.deltaY>0?.93:1.08)));draw()},{passive:false});
 function init(){$('kind').onchange=e=>loadDemo(e.target.value);$('demoRail').onclick=()=>loadDemo('rail_x');$('demoGantry').onclick=()=>loadDemo('gantry_xyz');
  $('mode').onchange=()=>{if(config){config.mode=$('mode').value;invalidate()}};
  $('jointSpeed').onchange=()=>invalidate();$('sampleStep').onchange=()=>invalidate();
  $('runStudy').onclick=runStudy;$('placements').onclick=placement;$('export').onclick=exportEvidence;$('addFixture').onclick=toggleFixture;
  $('addStage').onclick=()=>{if(!config)return;if(config.stages.length>=8){message('Maximum eight simulation stages.',true);return}let next=clone(config.stages[selected]);next.name=`Additional stage ${config.stages.length+1}`;config.stages.splice(selected+1,0,next);selected++;renderStages();invalidate()};
  $('removeStage').onclick=()=>{if(!config)return;if(config.stages.length<=1){message('Keep at least one stage.',true);return}config.stages.splice(selected,1);selected=Math.min(selected,config.stages.length-1);renderStages();invalidate()};
  $('resetView').onclick=()=>{yaw=-.82;pitch=.49;zoom=1.43;draw()};$('togglePath').onclick=()=>{showPath=!showPath;draw()};
  $('rewind').onclick=()=>{tFraction=0;playing=false;$('play').textContent='▶';draw()};$('finish').onclick=()=>{tFraction=1;playing=false;$('play').textContent='↺';draw()};
  $('play').onclick=()=>{if(!output)return;if(tFraction>=1)tFraction=0;playing=!playing;$('play').textContent=playing?'Ⅱ':'▶';draw()};
  $('scrub').oninput=e=>{tFraction=Number(e.target.value)/1000;playing=false;$('play').textContent='▶';draw()};
  window.addEventListener('resize',draw);requestAnimationFrame(frame);loadDemo('rail_x');}
 init();
})();
