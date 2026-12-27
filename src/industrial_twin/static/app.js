'use strict';
/* No external scripts, fonts, telemetry connections or runtime dependencies. */
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => [...document.querySelectorAll(sel)];
const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ui = {mode:'monitor', metadata:null, state:null, events:[], selection:'hall1/conveyor/infeed', busy:false,
            compare:null, commission:null, route:null, runs:[], replayRun:null, replayAt:0, replay:null, replayActive:false,
            camera:{az:0.73,el:0.69,distance:27}, cameraPoints:[], pointer:null, token:''};
const TITLES = {monitor:['Production Overview','Observe a source-tagged synthetic production stream in real time.'],
  simulation:['Engineering Simulation','Operate and diagnose the isolated, deterministic virtual production cell.'],
  hybrid:['Hybrid Analysis & Replay','Compare independent synthetic scenarios and inspect saved historical states.'],
  commissioning:['Virtual Commissioning','Run isolated, repeatable virtual-controller and fault-injection tests.'],
  layout:['Facility Designer','Arrange generic asset footprints on a validated 2D drawing; simulation transport logic is unchanged.']};
const FAULTS = {outfeed_jam:'Outfeed conveyor jam',cnc_failure:'CNC processing failure',robot_failure:'Robot unavailable',agv_failure:'AGV unavailable',sensor_stuck_on:'Photocell stuck ON',telemetry_disconnect:'Infeed telemetry stale'};
let noticeTimer;
function toast(message){const el=$('#notice');el.textContent=message;el.style.display='block';clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>el.style.display='none',4500);}
async function api(path, opts={}){
  const headers = {'Accept':'application/json',...(opts.body?{'Content-Type':'application/json'}:{}),...opts.headers};
  if(ui.token) headers.Authorization='Bearer '+ui.token;
  const response = await fetch(path,{...opts,headers,cache:'no-store',credentials:'same-origin'});
  if(response.status===401){
    const value=window.prompt('Private-server access token:');
    if(value){ui.token=value;return api(path,opts);}
    throw new Error('Authorized access token required');
  }
  const contentType=response.headers.get('Content-Type')||'';
  const result=contentType.includes('application/json')?await response.json():await response.text();
  if(!response.ok) throw new Error(result.error||`Server returned HTTP ${response.status}`);
  return result;
}
function number(n){return Number(n||0).toLocaleString('en-US',{maximumFractionDigits:1});}
function statusTone(s){return ['FAULT','BLOCKED','FULL','STALE'].includes(s)?'bad':['RUNNING','PROCESSING','MOVING','WORKING','COMPLETE'].includes(s)?'good':'';}
function selectMode(mode){
  if(!TITLES[mode])return;
  ui.mode=mode;ui.replayActive=false;
  $$('.nav-link').forEach(btn=>btn.classList.toggle('active',btn.dataset.mode===mode));
  $('#breadcrumb').textContent='WORKSPACE / '+(mode==='monitor'?'LIVE MONITORING':mode.toUpperCase());
  $('#page-title').textContent=TITLES[mode][0];$('#page-description').textContent=TITLES[mode][1];
  renderMode();
}
function updateMetrics(){
  if(!ui.state)return;
  const m=ui.state.metrics;
  $('#metricDelivered').textContent=number(m.delivered);
  $('#metricCreated').textContent='Created '+number(m.created);
  $('#metricThroughput').textContent=number(m.throughput_per_hour);
  $('#metricWip').textContent=number(m.work_in_progress);
  $('#metricCycle').textContent=m.mean_cycle_time_s===null?'—':number(m.mean_cycle_time_s)+'s';
  if($('#runSlug'))$('#runSlug').textContent=ui.state.run_id.replace('pilot-','RUN ');
  $('#virtualClock').textContent='T+'+String(ui.state.virtual_time_s).padStart(4,'0')+'s';
  $('#frameStatus').textContent=ui.state.running?'SIMULATION RUNNING':'SIMULATION PAUSED';
  const service=$('#serviceStatus');service.textContent=ui.state.running?'CONNECTED · RUNNING':'CONNECTED · PAUSED';service.className='pill online';
}
function assetSymbol(a){return ({CONVEYOR:'▰',BUFFER:'▤',ROBOT:'✣',CNC:'▣',AGV:'◆'})[a.type]||'○';}
function getAssets(){return ui.metadata?.assets?.assets||[];}
function updateAssetPanel(){
  const assets=getAssets(),snap=ui.replayActive&&ui.replay?.state?ui.replay.state:ui.state;
  if(!snap)return;
  $('#assetCount').textContent=String(assets.length);
  const selected=assets.find(a=>a.asset_id===ui.selection)||assets[0];
  if(selected){
    const state=snap.asset_states[selected.asset_id]||'UNKNOWN';
    const occupancy=selected.type==='BUFFER'?(' · '+(selected.asset_id.endsWith('input')?snap.metrics.input_buffer:snap.metrics.output_buffer)+' parts'):'';
    $('#assetInfo').innerHTML=`<div class="asset-name">${escapeHtml(selected.name)}</div><div class="asset-meta">${escapeHtml(selected.asset_id)}</div>
      <div class="asset-data"><span>Equipment class</span><strong>${escapeHtml(selected.type)}</strong></div>
      <div class="asset-data"><span>Runtime state</span><strong class="${statusTone(state)==='bad'?'result-fail':'result-pass'}">${escapeHtml(state)}${occupancy}</strong></div>
      <div class="asset-data"><span>Data quality</span><strong>${escapeHtml(snap.asset_quality?.[selected.asset_id]||'GOOD')}</strong></div>
      <div class="asset-data"><span>Capabilities</span><strong>${escapeHtml(selected.capabilities.join(' · '))}</strong></div>
      <div class="asset-data"><span>Provenance</span><strong>SIMULATED${ui.replayActive?' · REPLAYED':''}</strong></div>`;
  }
  $('#assetList').innerHTML=assets.map(a=>{
    const s=snap.asset_states[a.asset_id]||'UNKNOWN';
    return `<button data-asset="${escapeHtml(a.asset_id)}" class="${a.asset_id===ui.selection?'selected':''}">
    <span class="asset-text"><span class="asset-symbol">${assetSymbol(a)}</span>${escapeHtml(a.name)}</span>
    <span class="state-chip ${statusTone(s)}">${escapeHtml(s)}</span></button>`;
  }).join('');
  $$('#assetList button').forEach(btn=>btn.addEventListener('click',()=>{ui.selection=btn.dataset.asset;updateAssetPanel();}));
}
function updateEventPanel(){
  const filtered=ui.events.filter(e=>!ui.eventQuery||[e.event_type,e.asset_id,JSON.stringify(e.payload)].join(' ').toLowerCase().includes(ui.eventQuery));
  $('#eventMatches').textContent=filtered.length+' matches';
  $('#eventList').innerHTML=(filtered.length?filtered.slice(-16).reverse().map(e=>`<div class="event"><div><strong>${escapeHtml(e.event_type.replaceAll('_',' '))}</strong><span class="event-asset">${escapeHtml(e.asset_id)}</span></div><time>T+${escapeHtml(e.virtual_time_s)}s</time></div>`).join(''):'<p class="muted">No recorded changes yet.</p>');
}
function updateEngineering(){
  if(!ui.state)return;
  const s=ui.state;
  const rows=[['Data origin','SIMULATED',true],['Physical PLC connectors','DISABLED',true],['Simulation clock','T+'+s.virtual_time_s+' s',true],
    ['Event checkpoints',number(s.event_count),true],['Data quality',s.source_quality,s.source_quality==='GOOD'],
    ['Recorded faults',Object.values(s.faults).filter(Boolean).length, !Object.values(s.faults).some(Boolean)],
    ['Qualified OEE','UNAVAILABLE',false],['Safety-certified runtime','NO',false]];
  $('#engineeringPanel').innerHTML=rows.map(([a,b,good])=>`<div class="engineering-line"><span>${escapeHtml(a)}</span><span class="${good?'ok':'warn'}">${escapeHtml(b)}</span></div>`).join('');
}
function modeHeading(title,desc,badge){return `<div class="mode-heading"><div><h2>${title}</h2><p>${desc}</p></div><span class="workspace-badge">${badge}</span></div>`;}
function renderMode(){
  const el=$('#modeContent'), s=ui.state;
  const active=document.activeElement;
  if(active&&el.contains(active)&&active.tagName==='INPUT'&&['number','text','search'].includes(active.type))return;
  if(!s){el.innerHTML='<div class="mode-panel">Initializing factory runtime…</div>';return;}
  if(ui.mode==='monitor'){
    el.innerHTML=`<div class="mode-panel">${modeHeading('Live Stream Monitor','Synthetic events flow through the same API as future, independently approved read-only industrial adapters.','SIMULATED SOURCE')}
    <div class="readout-grid"><div class="readout"><label>STREAM QUALITY</label><strong>${s.source_quality}</strong><span>Infeed source marker</span></div>
    <div class="readout"><label>SENSOR INPUTS</label><strong>${Object.values(s.sensor_states).filter(Boolean).length} / 4</strong><span>Virtual photocells activated</span></div>
    <div class="readout"><label>ACTIVE DIAGNOSTICS</label><strong>${s.diagnostics.length}</strong><span>Advisory only — no actuation</span></div></div>
    <p class="small-note">This is a monitoring workspace backed by the simulated factory. Nothing displayed here is a measurement of an actual production hall. OEE is deliberately withheld without validated availability, performance and quality inputs.</p>${traceStudioHTML()}</div>`;
    attachTraceStudio();
  }else if(ui.mode==='simulation'){
    el.innerHTML=`<div class="mode-panel">${modeHeading('Scenario Controls','Control a virtual run; injected faults are software-only and reversible.','ISOLATED SIMULATION')}
    <div class="controls-group"><div class="button-row"><button class="btn primary" data-action="start">▶ Run</button><button class="btn" data-action="pause">Ⅱ Pause</button><button class="btn" data-action="step">Step +1s</button><button class="btn" data-action="advance" data-steps="60">Advance +60s</button><button class="btn danger" data-action="reset">Reset Run</button></div>
    <div class="field-row"><label class="muted" for="simulationRate">Run speed</label><select id="simulationRate" aria-label="Simulation speed">${[[0.15,'Fast · 0.15s/step'],[0.6,'Normal · 0.6s/step'],[1.5,'Slow · 1.5s/step'],[3,'Very slow · 3s/step']].map(([rate,label])=>`<option value="${rate}" ${Math.abs(s.tick_interval-rate)<.001?'selected':''}>${label}</option>`).join('')}</select><span class="status-hint">${s.running?'Running':'Paused'} · ${s.virtual_time_s} virtual seconds</span></div></div>
    <div class="workbench-label">INJECT VIRTUAL FAILURES</div><div class="fault-grid">${Object.entries(FAULTS).map(([id,title])=>`<label class="fault-toggle"><input type="checkbox" data-fault="${id}" ${s.faults[id]?'checked':''}><span>${title}</span></label>`).join('')}</div>
    <div class="workbench-label">DETERMINISTIC LOGISTICS ROUTE</div><div class="field-row"><button class="btn" id="planRoute">Calculate AGV Route (Dijkstra)</button><span class="status-hint">${ui.route?escapeHtml(ui.route.waypoints.join(' → '))+' · '+ui.route.length_m+' m':'Dock → Output Buffer'}</span></div>
    <p class="small-note">Pause, step, and faults change only the synthetic active run. Reset creates a new run ID; earlier event records remain in the local database. None of these controls can command physical machinery.</p>${scenarioStudioHTML()}</div>`;
    $$('#modeContent [data-action]').forEach(btn=>btn.addEventListener('click',async()=>{try{await api('/api/v1/simulation/action',{method:'POST',body:JSON.stringify({action:btn.dataset.action,steps:Number(btn.dataset.steps||1)})});await refresh();toast('Virtual action completed');}catch(e){toast(e.message);}}));
    $$('#modeContent [data-fault]').forEach(input=>input.addEventListener('change',async()=>{try{await api('/api/v1/simulation/fault',{method:'POST',body:JSON.stringify({fault:input.dataset.fault,enabled:input.checked})});await refresh();}catch(e){toast(e.message);}}));
    $('#planRoute').addEventListener('click',async()=>{try{ui.route=await api('/api/v1/planner/route?start=dock&end=output_buffer');renderMode();}catch(e){toast(e.message);}});
    attachScenarioStudio();
    $('#simulationRate')?.addEventListener('change',async e=>{
      try{await api('/api/v1/simulation/speed',{method:'POST',body:JSON.stringify({interval_s:Number(e.target.value)})});toast('Virtual clock speed adjusted');}
      catch(err){toast(err.message);}
    });
  }else if(ui.mode==='hybrid'){
    const c=ui.compare;
    el.innerHTML=`<div class="mode-panel">${modeHeading('Independent Synthetic Comparison','Comparison uses two independently executed simulations with different model parameters—not actual factory measurements.','NO REAL CALIBRATION')}
    <div class="button-row"><button class="btn primary" id="runCompare">Run 180s Comparison</button><button class="btn" id="runCompareLong">Compare 600s</button></div>
    ${c?`<div class="compare-cols"><div class="compare-col"><label>MODEL · NORMAL PROCESSING</label><strong>${c.model.delivered}</strong><small>Delivered · ${c.model.throughput_per_hour} parts/h</small></div>
    <div class="compare-col"><label>REFERENCE · SLOWER CNC / AGV</label><strong>${c.reference.delivered}</strong><small>Delivered · ${c.reference.throughput_per_hour} parts/h</small></div></div><p class="small-note">Delta: ${c.delta_delivered>=0?'+':''}${c.delta_delivered} parts over ${c.horizon_s}s. Both sources are simulated.</p>`:'<p class="small-note">Select a comparison horizon to calculate throughput and cycle-time differences.</p>'}
    ${studyHTML()}
    <div class="workbench-label">RECORDED EVENT REPLAY</div><div class="field-row"><label class="muted" for="runSelect">Source run</label><select id="runSelect" aria-label="Recorded run">${ui.runs.map(r=>`<option value="${escapeHtml(r.run_id)}" ${r.run_id===(ui.replayRun||s.run_id)?'selected':''}>${escapeHtml(r.run_id)} · ${r.duration_s}s</option>`).join('')}</select></div>
    <div class="replay-row"><input type="range" min="0" max="${ui.replayMax||s.virtual_time_s}" value="${Math.min(ui.replayAt,ui.replayMax||s.virtual_time_s)}" step="1" id="replaySlider" aria-label="Replay time in simulation seconds"><span id="replayTime" class="range-label">T+${ui.replayAt}s</span><button class="btn" id="endReplay">Exit Replay</button></div>
    <p class="small-note">Replay reads immutable per-tick snapshots from SQLite. It changes the visualization only, never the running simulation or a physical device.</p></div>`;
    $('#runCompare').addEventListener('click',()=>loadComparison(180));$('#runCompareLong').addEventListener('click',()=>loadComparison(600));
    $('#runSelect').addEventListener('change',async e=>{ui.replayRun=e.target.value;ui.replayAt=0;ui.replayActive=false;ui.replay=null;const bounds=await api('/api/v1/replay/bounds?run_id='+encodeURIComponent(ui.replayRun));ui.replayMax=bounds.max_s;renderMode();updateAssetPanel();});
    $('#replaySlider').addEventListener('input',e=>{$('#replayTime').textContent='T+'+e.target.value+'s';});
    $('#replaySlider').addEventListener('change',e=>loadReplay(Number(e.target.value)));
    $('#endReplay').addEventListener('click',()=>{ui.replayActive=false;ui.replay=null;ui.replayAt=0;updateAssetPanel();renderMode();});
  }else if(ui.mode==='commissioning'){
    const c=ui.commission;
    el.innerHTML=`<div class="mode-panel">${modeHeading('Controller Conformance Tests','Execute tests against new in-memory virtual plants; active simulator is not modified.','VIRTUAL ONLY')}
    <div class="button-row"><button id="runCommissioning" class="btn primary">▶ Run Isolated Test Suite</button></div>
    ${c?`<p class="small-note">${c.cases.filter(x=>x.passed).length} of ${c.cases.length} cases passed. This is a software reference state machine, not a certified IEC 61131-3 controller or safety validation.</p>
    <div class="result-list">${c.cases.map(x=>`<div class="result-row"><div><strong>${escapeHtml(x.test)}</strong><small>${escapeHtml(x.details)}</small></div><span class="${x.passed?'result-pass':'result-fail'}">${x.passed?'PASS':'FAIL'}</span></div>`).join('')}</div>`:'<p class="small-note">Tests cover normal throughput, jam interlocks, CNC faults, robot recovery, stuck sensors and simulation reproducibility.</p>'}</div>`;
    $('#runCommissioning').addEventListener('click',async()=>{try{ui.commission=await api('/api/v1/commissioning/tests');renderMode();toast(ui.commission.passed?'All virtual test fixtures passed':'Some virtual test fixtures failed');}catch(e){toast(e.message);}});
  }
}
async function loadComparison(steps){try{ui.compare=await api('/api/v1/hybrid/compare?steps='+steps);renderMode();}catch(e){toast(e.message);}}
async function loadReplay(at){try{ui.replayAt=at;ui.replay=await api('/api/v1/replay?at_s='+at+'&run_id='+encodeURIComponent(ui.replayRun||ui.state.run_id));ui.replayActive=true;updateAssetPanel();renderMode();}catch(e){toast(e.message);}}

function dot(a,b){return a.x*b.x+a.y*b.y+a.z*b.z;}
function subtract(a,b){return{x:a.x-b.x,y:a.y-b.y,z:a.z-b.z};}
function cross(a,b){return{x:a.y*b.z-a.z*b.y,y:a.z*b.x-a.x*b.z,z:a.x*b.y-a.y*b.x};}
function normal(a){const m=Math.hypot(a.x,a.y,a.z)||1;return{x:a.x/m,y:a.y/m,z:a.z/m};}
function hexRgb(hex){const h=hex.replace('#','');return [parseInt(h.slice(0,2),16),parseInt(h.slice(2,4),16),parseInt(h.slice(4,6),16)];}
function rgb(hex,coef=1,alpha=1){const c=hexRgb(hex);return `rgba(${Math.min(255,c[0]*coef)},${Math.min(255,c[1]*coef)},${Math.min(255,c[2]*coef)},${alpha})`;}
function makeCamera(w,h){
  const {az,el,distance}=ui.camera;
  const target={x:7,y:5.5,z:0.7};
  const eye={x:target.x+distance*Math.cos(el)*Math.cos(az),y:target.y+distance*Math.cos(el)*Math.sin(az),z:target.z+distance*Math.sin(el)};
  const forward=normal(subtract(target,eye)),right=normal(cross(forward,{x:0,y:0,z:1})),up=normal(cross(right,forward));
  const focal=Math.min(w*1.35,h*1.85);
  return function project(p){const d=subtract(p,eye),depth=dot(d,forward);return {x:w/2+dot(d,right)*focal/Math.max(1,depth),y:h*.54-dot(d,up)*focal/Math.max(1,depth),depth};};
}
function cuboid(cx,cy,cz,sx,sy,sz){
  const x0=cx-sx/2,x1=cx+sx/2,y0=cy-sy/2,y1=cy+sy/2,z0=cz,z1=cz+sz;
  return [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]].map(a=>({x:a[0],y:a[1],z:a[2]}));
}
function paintScene(){
  const canvas=$('#scene');if(!canvas||!ui.metadata)return;
  const rect=canvas.getBoundingClientRect();if(rect.width===0||rect.height===0)return;
  const dpr=Math.min(2,window.devicePixelRatio||1);if(canvas.width!==Math.round(rect.width*dpr)||canvas.height!==Math.round(rect.height*dpr)){canvas.width=Math.round(rect.width*dpr);canvas.height=Math.round(rect.height*dpr);}
  const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);
  const w=rect.width,h=rect.height;ctx.clearRect(0,0,w,h);
  const project=makeCamera(w,h),toPt=(p)=>project(p);
  function poly(pts,fill,stroke='#31475a',line=1){if(pts.some(p=>p.depth<=0))return;ctx.beginPath();ctx.moveTo(pts[0].x,pts[0].y);pts.slice(1).forEach(p=>ctx.lineTo(p.x,p.y));ctx.closePath();ctx.fillStyle=fill;ctx.fill();ctx.lineWidth=line;ctx.strokeStyle=stroke;ctx.stroke();}
  function line(a,b,color,width=1){const p=toPt(a),q=toPt(b);ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(q.x,q.y);ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();}
  poly([toPt({x:0,y:0,z:-.03}),toPt({x:14,y:0,z:-.03}),toPt({x:14,y:11,z:-.03}),toPt({x:0,y:11,z:-.03})],'rgba(28,50,68,.78)','#38516b',2);
  for(let x=0;x<=14;x++)line({x,y:0,z:-.02},{x,y:11,z:-.02},'rgba(115,154,187,.10)');
  for(let y=0;y<=11;y++)line({x:0,y,z:-.02},{x:14,y,z:-.02},'rgba(115,154,187,.10)');
  // Floor safety-route marking, not a certified safety area.
  const safety=[[5.9,1.8],[11.7,1.8],[11.7,5.1],[5.9,5.1],[5.9,1.8]];
  for(let i=0;i<safety.length-1;i++)line({x:safety[i][0],y:safety[i][1],z:.01},{x:safety[i+1][0],y:safety[i+1][1],z:.01},'rgba(251,191,100,.6)',1.5);
  const shapes=[];ui.cameraPoints=[];
  const snap=ui.replayActive&&ui.replay?.state?ui.replay.state:ui.state;
  for(const a of getAssets()){
    let [x,y,z]=a.position;
    const [sx,sy,sz]=a.size;
    const status=snap?.asset_states[a.asset_id]||'UNKNOWN';
    if(a.type==='AGV'&&status==='MOVING'&&snap?.virtual_controller){x+=Math.sin((6-snap.virtual_controller.agv_remaining_s)/6*Math.PI)*1.5;}
    const verts=cuboid(x,y,z,sx,sy,sz),faces=[
      [[0,1,5,4],.69],[[1,2,6,5],.83],[[2,3,7,6],.64],[[3,0,4,7],.78],[[4,5,6,7],1.13],[[0,3,2,1],.45]];
    const baseColor=statusTone(status)==='bad'?'#df737c':a.color;
    faces.forEach(([ids,coef])=>{const pts=ids.map(i=>toPt(verts[i]));shapes.push({pts,depth:pts.reduce((n,p)=>n+p.depth,0)/pts.length,color:rgb(baseColor,coef,.91),stroke:rgb(baseColor,.62,.88)});});
    ui.cameraPoints.push({id:a.asset_id,...toPt({x,y,z:sz/2})});
  }
  shapes.sort((a,b)=>b.depth-a.depth).forEach(face=>poly(face.pts,face.color,face.stroke,.9));
  // Simple virtual robot arm: visual representation only; not a validated kinematic chain.
  const robot=getAssets().find(a=>a.type==='ROBOT');
  if(robot){const [x,y]=robot.position;const t=(snap?.virtual_time_s||0)/4;
    const p1={x,y,z:1.65},p2={x:x+.45*Math.cos(t),y:y+.45*Math.sin(t),z:2.5},p3={x:x+1.1*Math.cos(t+.5),y:y+1.1*Math.sin(t+.5),z:2.0};
    line(p1,p2,'#a8f8e8',5);line(p2,p3,'#64ceb5',4);const q=toPt(p2);ctx.fillStyle='#d1fff3';ctx.beginPath();ctx.arc(q.x,q.y,5,0,Math.PI*2);ctx.fill();}
  // Workpieces: synthetic visual tokens corresponding to model part locations.
  const positions={infeed:[2.25,3.0,.88],buffer_input:[5.0,3,.85],robot:[7.5,3.45,2.6],cnc:[10,3.5,2.32],outfeed:[9.4,7.3,.9],buffer_output:[6.5,7.3,.83],agv:[3.5,7.3,1]};
  if(snap?.parts){Object.entries(snap.parts).forEach(([location,items])=>{const pos=positions[location];if(!pos||!items.length)return;
    items.forEach((_,i)=>{const p=toPt({x:pos[0]+(i%3)*.25,y:pos[1],z:pos[2]+i*.15});ctx.fillStyle='#fce9b4';ctx.strokeStyle='#f8bb69';ctx.lineWidth=1.5;ctx.beginPath();ctx.arc(p.x,p.y,4.8,0,Math.PI*2);ctx.fill();ctx.stroke();});
  });}
  // Labels and status markers are screen-space annotations, never source state.
  ctx.textAlign='center';ctx.font='11px ui-sans-serif,system-ui,sans-serif';
  const assets=getAssets();ui.cameraPoints.forEach(marker=>{
    const a=assets.find(x=>x.asset_id===marker.id),state=snap?.asset_states[marker.id]||'UNKNOWN';if(!a)return;
    const selected=marker.id===ui.selection;
    const label=a.name;ctx.font=(selected?'bold ':'')+'10px ui-sans-serif,system-ui,sans-serif';
    const tw=Math.max(66,ctx.measureText(label).width+18),x=marker.x,y=marker.y-a.size[2]*7-17;
    ctx.fillStyle=selected?'rgba(32,74,104,.96)':'rgba(11,22,38,.83)';ctx.strokeStyle=selected?'#88d2fa':'rgba(79,112,142,.7)';ctx.lineWidth=selected?1.5:1;
    ctx.beginPath();ctx.roundRect(x-tw/2,y-12,tw,22,5);ctx.fill();ctx.stroke();
    ctx.fillStyle=selected?'#e7f7ff':'#b3cce1';ctx.fillText(label,x,y+2);
    ctx.beginPath();ctx.arc(x+tw/2-3,y+13,3.1,0,2*Math.PI);ctx.fillStyle=statusTone(state)==='bad'?'#f88c97':statusTone(state)==='good'?'#52d9aa':'#8599af';ctx.fill();
  });
}
function setSelectedFromCanvas(x,y){let best=null,dist=Infinity;for(const point of ui.cameraPoints){const d=Math.hypot(x-point.x,y-point.y);if(d<dist){dist=d;best=point;}}if(best&&dist<66){ui.selection=best.id;updateAssetPanel();paintScene();}}
function configureCanvas(){
  const canvas=$('#scene');let dragging=false,travel=0,start=null;
  canvas.addEventListener('pointerdown',e=>{dragging=true;travel=0;start={x:e.clientX,y:e.clientY};canvas.setPointerCapture(e.pointerId);});
  canvas.addEventListener('pointermove',e=>{if(!dragging)return;const dx=e.clientX-start.x,dy=e.clientY-start.y;travel+=Math.abs(dx)+Math.abs(dy);ui.camera.az+=dx*.008;ui.camera.el=Math.max(.18,Math.min(1.35,ui.camera.el+dy*.006));start={x:e.clientX,y:e.clientY};paintScene();});
  canvas.addEventListener('pointerup',e=>{if(!dragging)return;dragging=false;if(travel<9){const r=canvas.getBoundingClientRect();setSelectedFromCanvas(e.clientX-r.left,e.clientY-r.top);}});
  canvas.addEventListener('pointercancel',()=>dragging=false);
  canvas.addEventListener('wheel',e=>{e.preventDefault();ui.camera.distance=Math.max(14,Math.min(60,ui.camera.distance*Math.exp(e.deltaY*.001)));paintScene();},{passive:false});
  canvas.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){ui.camera.az+=(e.key==='ArrowRight'?.08:-.08);paintScene();e.preventDefault();}if(e.key==='+'||e.key==='-'){ui.camera.distance*=e.key==='+'?.9:1.1;paintScene();e.preventDefault();}});
  $('#resetCamera').addEventListener('click',()=>{ui.camera={az:.73,el:.69,distance:27};paintScene();});
  new ResizeObserver(paintScene).observe(canvas);
}
async function refresh(){
  if(ui.busy)return;ui.busy=true;
  try{
    const state=await api('/api/v1/state');
    if(ui.state?.run_id!==state.run_id){ui.events=[];ui.replay=null;ui.replayActive=false;ui.replayAt=0;ui.replayRun=state.run_id;ui.trace=null;ui.trend=null;ui.trendRun=null;}
    ui.state=state;
    const after=Math.max(0,state.event_count-105);
    ui.events=(await api('/api/v1/events?after_seq='+after+'&limit=100')).events;
    const runList=await api('/api/v1/runs');ui.runs=runList.runs;
    if(!ui.replayRun)ui.replayRun=state.run_id;
    ui.replayMax=(ui.runs.find(r=>r.run_id===ui.replayRun)||{duration_s:state.virtual_time_s}).duration_s;
    updateMetrics();updateAssetPanel();updateEventPanel();updateEngineering();renderMode();paintScene();
    void fetchStudioTrends();
  }catch(e){const el=$('#serviceStatus');el.textContent='DISCONNECTED';el.className='pill offline';toast('Connection issue: '+e.message);}
  finally{ui.busy=false;}
}
async function boot(){
  $$('#navigation .nav-link').forEach(btn=>btn.addEventListener('click',()=>selectMode(btn.dataset.mode)));
  configureCanvas();
  try{ui.metadata=await api('/api/v1/metadata');await studioBoot();await refresh();}
  catch(e){toast(e.message);}
  setInterval(refresh,1700);
  $('#csvLink').addEventListener('click',async e=>{if(!ui.token)return;e.preventDefault();try{const response=await fetch('/api/v1/events.csv',{headers:{Authorization:'Bearer '+ui.token}});if(!response.ok)throw new Error('CSV export rejected');const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='pilot_events.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(err){toast(err.message);}});
}
window.addEventListener('DOMContentLoaded',boot);
