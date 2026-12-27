'use strict';
const $=id=>document.getElementById(id);let camResult=null,gantryResult=null,analyticsResult=null,csvText=null,sourceRows=null;
const camSample={stock_mm:[180,120,20],safe_z_mm:12,operations:[{type:'drill',tool_id:4,points_mm:[[25,22],[130,80],[28,86],[140,20]],depth_mm:9,optimize_order:true},{type:'contour',tool_id:2,rect_mm:[40,30,96,62],depth_mm:5,stepdown_mm:2.5},{type:'face',tool_id:1,rect_mm:[55,48,65,35],depth_mm:.5,stepover_pct:60}]};
const gantrySample={start_m:[.8,.8,.6],target_m:[6.5,3.2,.6],obstacles:[{name:'CNC cabinet',min_m:[2.3,1.3,0],max_m:[3.8,2.9,1.55]}],clearance_m:.15};
const heads={cam:['CNC Tooling & CAM','Tool library · operation planning · G-code preview · estimated cycle time'],gantry:['XYZ Gantry Engineering','Motion planning · obstacle clearance · axis constraints'],analytics:['Manufacturing Data Science','Data import · no-code visual pipeline · statistical monitoring · machine learning']};
function showTab(tab){document.querySelectorAll('.tab').forEach(n=>n.classList.toggle('active',n.id===tab));document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.tab===tab));$('headline').textContent=heads[tab][0];$('subtitle').textContent=heads[tab][1];history.replaceState(null,'','#'+tab)}
document.querySelectorAll('.nav').forEach(n=>n.addEventListener('click',()=>showTab(n.dataset.tab)));
const initTab=location.hash.slice(1);if(heads[initTab])showTab(initTab);
async function post(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(data.error||'Request rejected');return data}
function status(id,msg,error=false){const el=$(id);el.classList.toggle('error',error);el.textContent=msg}
function download(text,name,mime){const obj=new Blob([text],{type:mime||'application/json'});const url=URL.createObjectURL(obj);const a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1200)}
function axis(ctx,w,h,left=48,right=18,top=26,bottom=32){ctx.clearRect(0,0,w,h);ctx.fillStyle='#081827';ctx.fillRect(0,0,w,h);ctx.strokeStyle='#294353';ctx.lineWidth=1;for(let i=0;i<=10;i++){let x=left+(w-left-right)*i/10;ctx.beginPath();ctx.moveTo(x,top);ctx.lineTo(x,h-bottom);ctx.stroke()}for(let i=0;i<=6;i++){let y=top+(h-top-bottom)*i/6;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(w-right,y);ctx.stroke()}return {x:l=>left+l*(w-left-right), y:t=>h-bottom-t*(h-top-bottom)}}
function drawCAM(r){
 const can=$('camCanvas'),ctx=can.getContext('2d'),w=can.width,h=can.height;
 ctx.fillStyle='#f0f2f3';ctx.fillRect(0,0,w,h);
 if(!r||!r.stock_mm)return;
 const [sx,sy]=r.stock_mm,pad=38,scale=Math.min((w-2*pad)/sx,(h-2*pad)/sy),left=(w-sx*scale)/2,top=(h-sy*scale)/2;
 const x=v=>left+v*scale,y=v=>top+(sy-v)*scale;
 ctx.strokeStyle='#d7dde0';ctx.lineWidth=1;
 for(let i=0;i<=sx;i+=10){ctx.beginPath();ctx.moveTo(x(i),top);ctx.lineTo(x(i),top+sy*scale);ctx.stroke()}
 for(let i=0;i<=sy;i+=10){ctx.beginPath();ctx.moveTo(left,y(i));ctx.lineTo(left+sx*scale,y(i));ctx.stroke()}
 ctx.fillStyle='rgba(179,189,195,.24)';ctx.fillRect(left,top,sx*scale,sy*scale);
 ctx.strokeStyle='#525f67';ctx.lineWidth=2;ctx.strokeRect(left,top,sx*scale,sy*scale);
 for(const box of (r.fixture_keepouts||[])){
   if(!box.rect_mm)continue;const [bx,by,bw,bh]=box.rect_mm;
   ctx.fillStyle='rgba(160,55,48,.24)';ctx.fillRect(x(bx),y(by+bh),bw*scale,bh*scale);
   ctx.strokeStyle='#a03427';ctx.strokeRect(x(bx),y(by+bh),bw*scale,bh*scale);
 }
 const all=r.toolpath||[],count=Math.min(all.length,Math.round(all.length*Number($('camTimeline').value)/100));
 for(const m of all.slice(0,count)){
   const rapid=m.mode==='G0';ctx.beginPath();ctx.moveTo(x(m.from_mm[0]),y(m.from_mm[1]));ctx.lineTo(x(m.to_mm[0]),y(m.to_mm[1]));
   ctx.strokeStyle=rapid?'#8498a5':'#d97724';ctx.lineWidth=rapid?1.25:2.5;ctx.setLineDash(rapid?[5,4]:[]);ctx.stroke();
   if(!rapid&&Math.abs(m.to_mm[0]-m.from_mm[0])<1e-8&&Math.abs(m.to_mm[1]-m.from_mm[1])<1e-8){
     ctx.setLineDash([]);ctx.strokeStyle='#cc6d19';ctx.beginPath();ctx.arc(x(m.to_mm[0]),y(m.to_mm[1]),4,0,2*Math.PI);ctx.stroke();
   }
 }
 ctx.setLineDash([]);ctx.fillStyle='#384650';ctx.font='12px system-ui';ctx.fillText(`X ${sx} × Y ${sy} mm  ·  orange cut / dashed blue rapid  ·  TOP (Z down)`,15,21);
 $('camSegmentText').textContent=`${count} / ${all.length} moves`;
}
function drawGantry(r){const can=$('gantryCanvas'),ctx=can.getContext('2d');const a=axis(ctx,can.width,can.height);let x=v=>a.x(v/r.config.travel_m[0]),y=v=>a.y(v/r.config.travel_m[1]);r.obstacles.forEach(b=>{ctx.fillStyle='rgba(230,117,113,0.24)';ctx.strokeStyle='#e18178';let x0=x(b.min_m[0]),x1=x(b.max_m[0]),y0=y(b.max_m[1]),y1=y(b.min_m[1]);ctx.fillRect(x0,y0,x1-x0,y1-y0);ctx.strokeRect(x0,y0,x1-x0,y1-y0)});const candidate=r.candidates.find(c=>c.feasible);if(candidate){ctx.strokeStyle='#5aebd3';ctx.lineWidth=4;ctx.beginPath();candidate.waypoints_m.forEach((p,i)=>i?ctx.lineTo(x(p[0]),y(p[1])):ctx.moveTo(x(p[0]),y(p[1])));ctx.stroke();candidate.waypoints_m.forEach(p=>{ctx.fillStyle='#b8f1e9';ctx.beginPath();ctx.arc(x(p[0]),y(p[1]),5,0,Math.PI*2);ctx.fill()})}ctx.font='13px system-ui';ctx.fillStyle='#c8e2e9';ctx.fillText('Top view (X/Y axes) · height is shown in candidate JSON',54,18)}
function drawAnalytics(r){const can=$('mlCanvas'),ctx=can.getContext('2d');const a=axis(ctx,can.width,can.height,58,25,26,36),pts=r.predictions;if(!pts.length)return;let yall=pts.flatMap(p=>[p.actual,p.prediction]);let lo=Math.min(...yall),hi=Math.max(...yall);let scale=(v)=>a.y((v-lo)/(hi-lo||1)*.9+.05);const plot=(key,color)=>{ctx.beginPath();pts.forEach((p,i)=>i?ctx.lineTo(a.x(i/(pts.length-1||1)),scale(p[key])):ctx.moveTo(a.x(0),scale(p[key])));ctx.strokeStyle=color;ctx.lineWidth=2.2;ctx.stroke()};plot('actual','#55e4ce');plot('prediction','#f1ba73');ctx.font='13px system-ui';ctx.fillStyle='#d2e8e9';ctx.fillText('Actual (teal) vs predicted (amber) · chronological holdout',60,18)}
$('camJob').value=JSON.stringify(camSample,null,2);$('gantryJob').value=JSON.stringify(gantrySample,null,2);
$('camSample').onclick=()=>$('camJob').value=JSON.stringify(camSample,null,2);$('gantrySample').onclick=()=>$('gantryJob').value=JSON.stringify(gantrySample,null,2);
$('runCAM').onclick=async()=>{try{
 const cfg=JSON.parse($('camJob').value);const r=await post('/api/v1/cam/generate',cfg);
 camResult=r;renderCamReport(r);status('camMsg',`${r.operations.length} legacy operations generated; unverified NC preview only.`)
 }catch(e){status('camMsg',e.message,true)}};
$('preflightNC').onclick=async()=>{if(!camResult)return;try{let r=await post('/api/v1/cam/preflight',{gcode:camResult.gcode,safe_z_mm:camResult.safe_z_mm});status('camMsg',r.syntax_subset_passed?'Shallow preflight passed for limited G-code subset — NOT controller/machine verified':r.errors.join(' · '),!r.syntax_subset_passed)}catch(e){status('camMsg',e.message,true)}};
$('saveNC').onclick=async()=>{
 if(!camResult){status('camMsg','Generate a CAM toolpath first.',true);return;}
 try{
  const baseReq=camResult.smart_cam?smartPayload():JSON.parse($('camJob').value);
  baseReq.safety_interlock={
   post_processor_locked:!Boolean($('nxUnlockPost')?.checked),
   collision_checked:Boolean($('nxInterlockCollision')?.checked),
   feed_speed_checked:Boolean($('nxInterlockFeed')?.checked)
  };
  const r=await post('/api/v1/cam/export-gcode',baseReq);
  if($('camInterlockStatus'))$('camInterlockStatus').textContent=`UNLOCKED · Digest ${r.interlock.gate_digest.slice(0,12)}`;
  download(r.gcode,r.filename||'forged_program_verified.ngc','text/plain');
  status('camMsg',`Safety interlocks passed — exported ${r.filename||'forged_program_verified.ngc'}.`);
 }catch(e){
  if($('camInterlockStatus'))$('camInterlockStatus').textContent='BLOCKED: '+e.message;
  status('camMsg',e.message,true);
 }
};
$('saveCAM').onclick=()=>camResult&&download(JSON.stringify(camResult,null,2),'forge-cam-evidence.json');
$('runGantry').onclick=async()=>{try{const r=await post('/api/v1/gantry/plan',JSON.parse($('gantryJob').value));gantryResult=r;drawGantry(r);const best=r.candidates.find(p=>p.feasible);$('gBest').textContent=best?best.strategy:'No feasible path';$('gTime').textContent=best?best.estimated_time_s+' s':'—';$('gDistance').textContent=best?best.distance_m+' m':'—';$('gCandidates').replaceChildren(...r.candidates.map(c=>{const row=document.createElement('tr');[c.strategy,c.feasible?'Feasible':'Blocked: '+c.blocked_by,c.estimated_time_s.toFixed(2),c.distance_m.toFixed(2)].forEach(s=>{const t=document.createElement('td');t.textContent=s;row.append(t)});return row}));status('gantryMsg',best?`Selected ${best.strategy} (reference model only).`:'No feasible route under these clearance assumptions',!best)}catch(e){status('gantryMsg',e.message,true)}};
$('saveGantry').onclick=()=>gantryResult&&download(JSON.stringify(gantryResult,null,2),'forge-gantry-study.json');
$('csvFile').onchange=async e=>{let f=e.target.files[0];if(!f)return;sourceRows=null;csvText=await f.text();status('mlMsg',`Loaded ${f.name}. Click Execute workflow to validate. CSV does not connect to live machines.`)};
async function evaluateML(forceDemo=false){try{if(forceDemo){csvText=null;sourceRows=null;}let target=$('mlTarget').value.trim(),features=$('mlFeatures').value.split(',').map(x=>x.trim()).filter(Boolean),targets=JSON.parse($('mlTargets').value||'{}');let r=await post('/api/v1/analytics/workflow',{csv_text:csvText,rows:sourceRows,target,features,targets});analyticsResult=r;$('mlRows').textContent=r.row_count;$('mlMAE').textContent=r.model.test_mae.toFixed(2);$('mlR2').textContent=r.model.test_r2===null?'—':r.model.test_r2.toFixed(3);$('nodes').replaceChildren(...r.workflow_nodes.map(n=>{let d=document.createElement('div');d.textContent=n.name;return d}));drawAnalytics(r);$('benchmarks').replaceChildren(...r.benchmarks.map(b=>{let e=document.createElement('div'),s=document.createElement('span'),v=document.createElement('b');s.textContent=`${b.metric} (site target)`;v.textContent=`${b.observed.toFixed(2)} vs ${b.site_target}`;e.append(s,v);return e}));$('spcInfo').textContent=`Training baseline: ${r.spc.baseline_mean} ± 3 × ${r.spc.baseline_std}; ${r.spc.three_sigma_alerts.length} held-out alerts. Benchmarks must be supplied by the user; no industrial averages are fetched.`;status('mlMsg',`Workflow complete · ${r.origin} · ${r.model.trained_rows} train / ${r.model.test_rows} holdout · no external benchmark feed`)}catch(e){status('mlMsg',e.message,true)}}
$('fromRun').onclick=async()=>{try{const response=await fetch('/api/v1/analytics/source/run');const r=await response.json();if(!response.ok)throw Error(r.error||'Could not load run');if(!r.available_for_ml)throw Error('Only '+r.rows.length+' valid cycle-time snapshots available. Advance the current synthetic simulation to at least 40 valid snapshots.');sourceRows=r.rows;csvText=null;$('mlTarget').value='cycle_time_s';$('mlFeatures').value='cnc_utilization_pct,wip,throughput_parts_h';$('mlTargets').value=JSON.stringify({cycle_time_s:42});status('mlMsg',`Loaded ${r.rows.length} genuine synthetic checkpoints from run ${r.run_id}. Click Execute workflow.`)}catch(e){status('mlMsg',e.message,true)}};
$('demoData').onclick=()=>evaluateML(true);$('runAnalytics').onclick=()=>evaluateML(false);$('saveAnalytics').onclick=()=>analyticsResult&&download(JSON.stringify(analyticsResult,null,2),'forge-analytics-workflow.json');
// Run examples on first load. Never submit to a machine.
$('runGantry').click();

// ForgeTwin Smart CAM v0.20 — user-directed, explainable machining proposals.
let smartCADSource=false,smartCADPayload=null;
const sampleFeatures=[
 {type:'face',x_mm:20,y_mm:18,width_mm:138,height_mm:94,depth_mm:.5},
 {type:'pocket',x_mm:40,y_mm:33,width_mm:58,height_mm:45,depth_mm:5},
 {type:'hole',x_mm:121,y_mm:87,diameter_mm:5,depth_mm:8},
 {type:'hole',x_mm:143,y_mm:33,diameter_mm:5,depth_mm:8},
 {type:'contour',x_mm:27,y_mm:23,width_mm:129,height_mm:78,depth_mm:5}
];
function addSmartFeature(f){
 const row=document.createElement('div');row.className='cam-feature-row';row.dataset.type=f.type;
 const heading=document.createElement('div');heading.className='cam-feature-heading';
 const title=document.createElement('b');title.textContent={hole:'Ø Vertical hole',face:'Face rectangle',pocket:'Rectangular pocket',contour:'Outside rectangle contour'}[f.type];
 const del=document.createElement('button');del.textContent='Remove';del.type='button';del.onclick=()=>row.remove();heading.append(title,del);row.append(heading);
 const fields=document.createElement('div');fields.className='feature-grid';
 const specs=f.type==='hole'?[['x_mm','X'],['y_mm','Y'],['diameter_mm','Ø mm'],['depth_mm','Depth']]:[['x_mm','X'],['y_mm','Y'],['width_mm','W'],['height_mm','H'],['depth_mm','Depth']];
 for(const [key,label] of specs){const box=document.createElement('label');box.textContent=label;
 const input=document.createElement('input');input.type='number';input.step='0.1';input.dataset.field=key;input.value=String(f[key]??0);box.append(input);fields.append(box)}
 row.append(fields);$('camFeatureList').append(row);
}
function resetSmartFeatures(){smartCADSource=false;smartCADPayload=null;$('smartCadFile').value='';$('smartCadReview').checked=false;
 $('smartCadStatus').textContent='Example feature set loaded. CAD recognition has not been run.';
 $('stockX').value=180;$('stockY').value=120;$('stockZ').value=20;$('safeZ').value=12;
 $('useFixture').checked=false;$('fixtureFields').hidden=true;$('camStrategy').value='smart';
 $('camFeatureList').replaceChildren();sampleFeatures.forEach(f=>addSmartFeature(f));
}
function smartPayload(){
 const features=[...$('camFeatureList').children].map(row=>{const f={type:row.dataset.type};
  for(const input of row.querySelectorAll('input'))f[input.dataset.field]=Number(input.value);
  return f});
 const req={stock_mm:['stockX','stockY','stockZ'].map(k=>Number($(k).value)),safe_z_mm:Number($('safeZ').value),
   features,strategy:$('camStrategy').value,material:$('camMaterial').value,
   cad_source:smartCADSource,operator_review_confirmed:$('smartCadReview').checked};
 if($('useFixture').checked)req.fixture_keepouts=[{rect_mm:['fixtureX','fixtureY','fixtureW','fixtureH'].map(k=>Number($(k).value)),top_z_mm:Number($('fixtureZ').value)}];
 return req;
}
function renderCamReport(r){
 $('camTimeline').value='100';drawCAM(r);$('gcode').textContent=r.gcode;
 $('camCycle').textContent=r.estimated_cycle_s.toFixed(1)+' s';
 $('camChanges').textContent=String(r.tool_changes);
 $('camTravel').textContent=r.motion_distance_mm.toFixed(1)+' mm';
 $('tools').replaceChildren(...r.tools.filter(t=>r.operations.some(o=>o.tool_id===t.id)).map(t=>{const el=document.createElement('div');el.textContent=`T${t.id} · ${t.name} · example F${t.example_feed_mm_min} mm/min`;return el}));
 const rows=$('camProcessRows');rows.replaceChildren();const plan=r.process_plan||r.operations.map(o=>({order:o.operation,kind:o.kind,tool_id:o.tool_id,why:'Manual JSON-defined operation'}));
 for(const op of plan){const tr=document.createElement('tr');for(const val of [op.order,op.kind.toUpperCase(),`T${op.tool_id}`,op.why]){const td=document.createElement('td');td.textContent=String(val);tr.append(td)}rows.append(tr)}
 $('camOptimizeLabel').textContent=r.selected_strategy||'Legacy JSON sequence';
 $('camSaving').textContent=r.smart_cam?(r.time_saving_s>0?`${r.time_saving_s.toFixed(1)} s vs phase baseline`:'Phase baseline already optimal'):'—';
 const checks=$('camChecks');checks.replaceChildren();
 const notes=[r.nc_preflight?.syntax_subset_passed?'PASS — limited syntax/motion preflight (NOT machine approval)':'Limited preflight available via button',
  'NO controller validation · NO real stock-removal simulation',...(r.assumptions||r.warnings||[])];
 for(const note of notes){const p=document.createElement('p');p.textContent='• '+note;checks.append(p)}
}
$('camTimeline').oninput=()=>camResult&&drawCAM(camResult);
$('camAddFeature').onclick=()=>{let type=$('camNewType').value,idx=$('camFeatureList').children.length;
 const f=type==='hole'?{type,x_mm:27+idx*8,y_mm:32+idx*5,diameter_mm:5,depth_mm:7}:
  {type,x_mm:35,y_mm:33,width_mm:type==='pocket'?55:100,height_mm:type==='pocket'?40:65,depth_mm:type==='face'?.5:4};
 addSmartFeature(f)};
$('resetSmartCAM').onclick=()=>resetSmartFeatures();
$('useFixture').onchange=()=>$('fixtureFields').hidden=!$('useFixture').checked;
$('smartCadFile').onchange=()=>{smartCADPayload=null;smartCADSource=false;$('smartCadReview').checked=false;
 $('smartCadStatus').textContent='CAD selected — click Inspect CAD before using candidates.'};
async function encodedCAD(file){if(file.size>2500000)throw Error('CAD file exceeds 2.5 MB inspection limit');
 const bytes=new Uint8Array(await file.arrayBuffer());let encoded='';for(let i=0;i<bytes.length;i+=8192)encoded+=String.fromCharCode(...bytes.subarray(i,i+8192));
 return {format:file.name.split('.').pop().toLowerCase(),content_b64:btoa(encoded)};
}
async function performCadInspection(payload){const result=await post('/api/v1/production-studio/cad-inspect',payload);
 smartCADSource=false;$('smartCadReview').checked=false;
 if(Array.isArray(result.features)&&result.features.length){
   $('camFeatureList').replaceChildren();
   for(const h of result.features){if(h.type==='through_z_hole_candidate')addSmartFeature({type:'hole',x_mm:h.x_mm,y_mm:h.y_mm,diameter_mm:h.diameter_mm,depth_mm:h.depth_mm})}
   smartCADSource=true;
   if(result.dimensions_mm?.length===3){$('stockX').value=result.dimensions_mm[0];$('stockY').value=result.dimensions_mm[1];$('stockZ').value=result.dimensions_mm[2]}
 }
 $('smartCadStatus').textContent=`${result.status} · ${(result.features||[]).length} candidate(s) · ${result.dimensions_mm?.join(' × ')||'unknown'} mm. ${(result.error||result.warnings?.[0]||'Review all candidate features before preview.')}`;
 status('camMsg',smartCADSource?'CAD-derived candidates loaded — inspect and confirm the review checkbox.':'No supported holes extracted; create features manually.',!smartCADSource);
}
$('smartInspectCAD').onclick=async()=>{try{const file=$('smartCadFile').files[0];if(!file)throw Error('Choose a STEP or STL file first.');
 await performCadInspection(await encodedCAD(file))}catch(e){status('camMsg',e.message,true)}};
$('smartSampleCAD').onclick=async()=>{try{const response=await fetch('/api/v1/production-studio/example-plate');const data=await response.json();
 if(!response.ok)throw Error(data.error||'Example STEP unavailable');await performCadInspection(data)}catch(e){status('camMsg',e.message,true)}};
$('runSmartCAM').onclick=async()=>{try{const r=await post('/api/v1/cam/smart-plan',smartPayload());
 camResult=r;renderCamReport(r);
 status('camMsg',`${r.operations.length} auto-selected operations / ${r.toolpath.length} motions. Limited preflight passed. Not machine-validated.`);
 }catch(e){status('camMsg',e.message,true)}};
resetSmartFeatures();$('runSmartCAM').click();

/* ForgeTwin CAM v0.21: NX-style manufacturing workflow (original ForgeTwin UI).
 * Isometric drawing = mathematical visualization; not a swept-volume or stock-removal simulation.
 */
let nxSelected=-1,nxNavigatorView='program',nxCollapsed=new Set(),nxView='iso';
let nxOrbit={yaw:-0.66,pitch:0.64,zoom:1},nxShowRapid=true,nxShowCut=true,nxDirty=false,nxAnimation=null;
const nxOpName={face:'FACE_MILLING',pocket:'PLANAR_POCKET',rest_pocket:'CORNER_REST_CLEANUP',drill:'HOLE_MILLING',contour:'PROFILE_FINISH'};
const nxColors={face:'#a7d2e3',pocket:'#eeb075',drill:'#cda2df',contour:'#92c6b2'};
const oldSmartPayload=smartPayload;
smartPayload=function(){
 const payload=oldSmartPayload();
 payload.features.forEach((f,i)=>{
  const row=$('camFeatureList').children[i];if(!row)return;
  for(const key of ['tool_id','feed_mm_min','rpm','stepdown_mm','stepover_pct']){
    if(row.dataset[key]!==undefined&&row.dataset[key]!=='')f[key]=Number(row.dataset[key]);
  }
 });
 return payload;
};
function nxMarkDirty(){nxDirty=true;$('nxInfo').textContent='Setup changed — regenerate before exporting';$('nxInfo').style.color='#ffb877';}
function nxClearDirty(){nxDirty=false;$('nxInfo').textContent='CAM preview generated · NOT controller verified';$('nxInfo').style.color='';}
function nxOpenProperties(tab){
 document.querySelectorAll('[data-nx-properties]').forEach(b=>{const on=b.dataset.nxProperties===tab;b.classList.toggle('active',on)});
 $('nxPropertyOperation').classList.toggle('active',tab==='operation');$('nxPropertySetup').classList.toggle('active',tab==='setup');
}
function nxDock(tab){
 document.querySelectorAll('[data-nx-dock]').forEach(b=>{const on=b.dataset.nxDock===tab;b.classList.toggle('active',on);b.setAttribute('aria-selected',String(on))});
 for(const name of ['plan','nc','validation','stock','cad3d','solid','strategy','process'])$('nxDock'+name[0].toUpperCase()+name.slice(1)).classList.toggle('active',name===tab);
}
document.querySelectorAll('[data-nx-properties]').forEach(b=>b.onclick=()=>nxOpenProperties(b.dataset.nxProperties));
document.querySelectorAll('[data-nx-dock]').forEach(b=>b.onclick=()=>nxDock(b.dataset.nxDock));
$('nxNew').onclick=()=>{$('resetSmartCAM').click();nxOpenProperties('setup');nxMarkDirty();status('camMsg','Sample setup restored. Generate to update the toolpath.');};
$('nxImport').onclick=()=>{nxOpenProperties('setup');$('smartCadFile').scrollIntoView({block:'center',behavior:'smooth'});};
$('nxSetup').onclick=()=>nxOpenProperties('setup');
$('nxGenerate').onclick=()=>{$('runSmartCAM').click();nxOpenProperties('operation');};
$('nxCheck').onclick=()=>{nxDock('validation');if(camResult&&!nxDirty)$('preflightNC').click();else status('camMsg','Generate a current toolpath before verification.',true)};
$('nxPost').onclick=()=>{nxDock('nc');if(nxDirty)status('camMsg','Displayed NC is stale. Regenerate first.',true)};
$('nxIso').onclick=()=>nxSetView('iso');$('nxTop').onclick=()=>nxSetView('top');
$('nxFit').onclick=()=>{nxOrbit.zoom=1;nxOrbit.yaw=-0.66;nxOrbit.pitch=nxView==='top'?Math.PI/2:0.64;drawCAM(camResult)};
$('nxAnimate').onclick=()=>nxPlay();
$('nxStart').onclick=()=>nxScrub(0);$('nxPrev').onclick=()=>nxScrub(Number($('camTimeline').value)-Math.max(.1,100/Math.max(1,camResult?.toolpath?.length||1)));
$('nxNext').onclick=()=>nxScrub(Number($('camTimeline').value)+Math.max(.1,100/Math.max(1,camResult?.toolpath?.length||1)));
$('nxPlayback').onclick=()=>nxPlay();
$('nxHideRapids').onclick=()=>{nxShowRapid=!nxShowRapid;nxToggle('nxHideRapids',nxShowRapid);drawCAM(camResult)};
$('nxHideCuts').onclick=()=>{nxShowCut=!nxShowCut;nxToggle('nxHideCuts',nxShowCut);drawCAM(camResult)};
function nxToggle(id,value){$(id).classList.toggle('on',value);$(id).setAttribute('aria-pressed',String(value))}
function nxSetView(view){nxView=view;if(view==='top'){nxOrbit.pitch=Math.PI/2;nxOrbit.yaw=0}else{nxOrbit.pitch=.64;nxOrbit.yaw=-.66};$('nxViewMode').textContent=view.toUpperCase();nxToggle('nxIso',view==='iso');nxToggle('nxTop',view==='top');$('nxIso').classList.toggle('active',view==='iso');$('nxTop').classList.toggle('active',view==='top');drawCAM(camResult)}
function nxScrub(n){$('camTimeline').value=Math.max(0,Math.min(100,n));drawCAM(camResult)}
function nxStop(){if(nxAnimation){clearInterval(nxAnimation);nxAnimation=null;}$('nxPlayback').textContent='▶'}
function nxPlay(){if(!camResult||!camResult.toolpath?.length)return;if(nxAnimation){nxStop();return}if(Number($('camTimeline').value)>=99.9)nxScrub(0);$('nxPlayback').textContent='Ⅱ';nxAnimation=setInterval(()=>{const pct=Number($('camTimeline').value);if(pct>=100){nxStop();return}nxScrub(pct+0.34*Number($('nxSpeed').value))},48)}
function nxOperationPlan(r){return r.process_plan||r.operations.map((o,i)=>({order:o.operation??i+1,kind:o.kind,tool_id:o.tool_id,source_features:[],stage:'User-defined operation',why:'Manual JSON-defined operation'}))}
function nxGroupView(r){
 const plans=nxOperationPlan(r), groups=new Map();
 const add=(group,index)=>{if(!groups.has(group))groups.set(group,[]);groups.get(group).push(index)};
 plans.forEach((op,i)=>{
   let label='SETUP_1';
   if(nxNavigatorView==='program')label=op.stage||'Program order';
   if(nxNavigatorView==='tools'){const t=r.tools.find(t=>t.id===op.tool_id);label=`T${op.tool_id} · ${t?.name||'Reference tool'}`}
   if(nxNavigatorView==='geometry')label=op.kind==='drill'?'HOLE_FEATURES':op.kind==='pocket'?'POCKET_FEATURES':op.kind==='face'?'FACE_FEATURES':'PROFILE_FEATURES';
   if(nxNavigatorView==='method')label=op.kind==='face'?'MILL_SURFACE':op.kind==='pocket'?'MILL_ROUGH':op.kind==='drill'?'DRILL_METHOD':'MILL_FINISH';
   add(label,i)
 });return groups;
}
function nxRebuildTree(){
 const tree=$('nxTree');tree.replaceChildren();if(!camResult)return;
 const plans=nxOperationPlan(camResult), groups=nxGroupView(camResult);$('nxOpCount').textContent=plans.length+' OP';
 for(const [name,indices] of groups){
  const container=document.createElement('div');container.className='nx-tree-group';
  const hdr=document.createElement('button');hdr.type='button';hdr.className='nx-tree-title';
  const caret=document.createElement('span');caret.textContent=nxCollapsed.has(name)?'▸':'▾';
  const title=document.createElement('b');title.textContent=name;const count=document.createElement('small');count.textContent=indices.length;
  hdr.append(caret,title,count);hdr.onclick=()=>{nxCollapsed.has(name)?nxCollapsed.delete(name):nxCollapsed.add(name);nxRebuildTree()};container.append(hdr);
  if(!nxCollapsed.has(name))indices.forEach(index=>{
   const p=plans[index],b=document.createElement('button');b.type='button';b.className='nx-tree-item'+(index===nxSelected?' selected':'');
   b.setAttribute('role','treeitem');b.setAttribute('aria-selected',String(index===nxSelected));
   const ico=document.createElement('span');ico.className='nx-op-icon';ico.textContent=p.kind==='drill'?'⊙':p.kind==='pocket'?'▣':p.kind==='face'?'▤':'◇';
   const text=document.createElement('span');text.textContent=`${String(p.order).padStart(2,'0')}_${nxOpName[p.kind]||p.kind.toUpperCase()}`;
   const stat=document.createElement('small');stat.textContent='✓';b.append(ico,text,stat);b.onclick=()=>nxSelect(index);container.append(b)
  });tree.append(container)
 }
 $('nxNavigatorSummary').textContent=`${plans.length} operation(s) · ${camResult.tool_changes ?? 0} tool changes · reference setup`;
}
document.querySelectorAll('[data-nx-view]').forEach(b=>b.onclick=()=>{nxNavigatorView=b.dataset.nxView;nxCollapsed.clear();document.querySelectorAll('[data-nx-view]').forEach(x=>{const on=x===b;x.classList.toggle('active',on);x.setAttribute('aria-selected',String(on))});nxRebuildTree()});
$('nxExpandAll').onclick=()=>{nxCollapsed.clear();nxRebuildTree()};
function nxSelect(index){
 if(!camResult)return;const p=nxOperationPlan(camResult)[index];if(!p)return;
 nxSelected=index;nxRebuildTree();$('nxSelectionCrumb').textContent=`${String(p.order).padStart(2,'0')}_${nxOpName[p.kind]||p.kind}`;
 $('nxSceneLabel').textContent=`SETUP_1 · ${nxOpName[p.kind]||p.kind.toUpperCase()}`;
 $('nxSelectedOperation').textContent=nxOpName[p.kind]||p.kind.toUpperCase();$('nxSelectedStage').textContent=p.stage||'Manual program';
 const source=p.source_features?.[0],featureRow=source?$('camFeatureList').children[source-1]:null;
 const selectedOp=camResult.suggested_job?.operations?.[index];
 const tool=camResult.tools.find(t=>t.id===p.tool_id);
 const toolSelect=$('nxOpTool');toolSelect.replaceChildren();
 for(const t of camResult.tools.filter(t=>p.kind==='drill'?t.kind==='drill':t.kind==='endmill'||t.kind==='ball')){
  const o=document.createElement('option');o.value=String(t.id);o.textContent=`T${t.id} | ${t.name}`;toolSelect.append(o)
 }
 toolSelect.value=String(p.tool_id);
 const values={nxOpFeed:featureRow?.dataset.feed_mm_min??selectedOp?.feed_mm_min??tool?.example_feed_mm_min??500,
   nxOpRPM:featureRow?.dataset.rpm??selectedOp?.rpm??Math.min(5000,tool?.max_rpm??5000),
   nxOpDepth:featureRow?.querySelector('[data-field="depth_mm"]')?.value??selectedOp?.depth_mm??4,
   nxOpStepdown:featureRow?.dataset.stepdown_mm??selectedOp?.stepdown_mm??2,
   nxOpStepover:featureRow?.dataset.stepover_pct??selectedOp?.stepover_pct??45};
 for(const [id,value] of Object.entries(values))$(id).value=String(value);
 for(const id of Object.keys(values).concat('nxOpTool'))$(id).disabled=!featureRow;
 $('nxOpStepdown').disabled=!featureRow||!['pocket','contour'].includes(p.kind);
 $('nxOpStepover').disabled=!featureRow||!['pocket','face'].includes(p.kind);
 $('nxOpPattern').disabled=!featureRow||p.kind!=='pocket';
 $('nxOpPattern').value=featureRow?.dataset.pattern||selectedOp?.pattern||$('camPocketPattern').value;
 $('nxApply').disabled=!featureRow;
 $('nxSelectedInfo').textContent=featureRow?
    `Source feature ${source}${p.source_features?.length>1?` (group includes ${p.source_features.join(', ')})`:''} · edit parameters and regenerate to update geometry, feeds and NC preview.`:
    camResult.surface_study_3d?'STEP-based 3-axis surface study; parameter editing is available in Setup / CAD → 3D surface study. This is NOT a machine-qualified operation.':'This is a manually-defined legacy operation. Edit it in Setup / CAD → Advanced JSON.';
 drawCAM(camResult);
}
$('nxOpTool').onchange=()=>{const t=camResult?.tools?.find(t=>t.id===Number($('nxOpTool').value));if(t){$('nxOpFeed').value=t.example_feed_mm_min;$('nxOpRPM').value=Math.min(5000,t.max_rpm)}};
$('nxApply').onclick=()=>{
 if(!camResult||nxSelected<0)return;
 const op=nxOperationPlan(camResult)[nxSelected],source=op?.source_features?.[0];if(!source)return;
 const row=$('camFeatureList').children[source-1];if(!row)return;
 for(const [key,id] of [['tool_id','nxOpTool'],['feed_mm_min','nxOpFeed'],['rpm','nxOpRPM'],['stepdown_mm','nxOpStepdown'],['stepover_pct','nxOpStepover']]){
   if((key==='stepdown_mm'&&!['pocket','contour'].includes(op.kind))||(key==='stepover_pct'&&!['pocket','face'].includes(op.kind)))continue;
   const value=Number($(id).value);if(!Number.isFinite(value)||!$(id).value){status('camMsg',`Invalid ${key}`,true);return}row.dataset[key]=String(value)
 }
 const depth=row.querySelector('[data-field="depth_mm"]');depth.value=$('nxOpDepth').value;
 if(op.kind==='pocket')row.dataset.pattern=$('nxOpPattern').value;
 nxMarkDirty();$('runSmartCAM').click();
};
function nxVerticesForStock(sx,sy,sz){return [[0,0,0],[sx,0,0],[sx,sy,0],[0,sy,0],[0,0,-sz],[sx,0,-sz],[sx,sy,-sz],[0,sy,-sz]]}
function nxPalette(ctx,pts,fill,stroke,line=1){ctx.beginPath();pts.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.closePath();if(fill){ctx.fillStyle=fill;ctx.fill()}if(stroke){ctx.lineWidth=line;ctx.strokeStyle=stroke;ctx.stroke()}}
function nxDrawCAM(r){
 const c=$('camCanvas'),ctx=c.getContext('2d'),w=c.width,h=c.height;ctx.clearRect(0,0,w,h);
 const grad=ctx.createLinearGradient(0,0,w,h);grad.addColorStop(0,'#FFFFFF');grad.addColorStop(.5,'#F5F6F8');grad.addColorStop(1,'#E9EDF1');ctx.fillStyle=grad;ctx.fillRect(0,0,w,h);
 for(let i=0;i<20;i++){ctx.strokeStyle='rgba(64,84,104,.075)';ctx.beginPath();ctx.moveTo(0,i*h/19);ctx.lineTo(w,i*h/19);ctx.stroke()}
 if(!r?.stock_mm)return;
 const [sx,sy,sz]=r.stock_mm,yaw=nxOrbit.yaw,pitch=nxOrbit.pitch;
 const raw=([x,y,z])=>{const dx=x-sx/2,dy=y-sy/2;const xx=dx*Math.cos(yaw)-dy*Math.sin(yaw);const d=dx*Math.sin(yaw)+dy*Math.cos(yaw);return [xx,d*Math.sin(pitch)-z*Math.cos(pitch)]};
 const extents=nxVerticesForStock(sx,sy,sz).concat([[0,0,r.safe_z_mm],[sx,sy,r.safe_z_mm]]).map(raw);
 const loX=Math.min(...extents.map(p=>p[0])),hiX=Math.max(...extents.map(p=>p[0]));const loY=Math.min(...extents.map(p=>p[1])),hiY=Math.max(...extents.map(p=>p[1]));
 const scale=nxOrbit.zoom*Math.min((w-180)/Math.max(1,hiX-loX),(h-190)/Math.max(1,hiY-loY));
 const point=(v)=>{const p=raw(v);return [w*.5+(p[0]-(loX+hiX)/2)*scale,h*.54+(p[1]-(loY+hiY)/2)*scale]};
 const poly=(pts,fill,stroke,line)=>nxPalette(ctx,pts.map(point),fill,stroke,line);
 ctx.lineJoin='round';
 // The stock is a reference solid, not a verified remaining-stock model.
 poly([[0,0,-sz],[sx,0,-sz],[sx,0,0],[0,0,0]],'#5e7788','#91aab6',1.4);
 poly([[sx,0,-sz],[sx,sy,-sz],[sx,sy,0],[sx,0,0]],'#425f72','#8da6b5',1.4);
 poly([[0,sy,-sz],[sx,sy,-sz],[sx,sy,0],[0,sy,0]],'#597386','#8da6b5',1.4);
 poly([[0,0,-sz],[0,sy,-sz],[0,sy,0],[0,0,0]],'#405e70','#839fb0',1.4);
 poly([[0,0,0],[sx,0,0],[sx,sy,0],[0,sy,0]],r.surface_study_3d?'rgba(197,211,220,.24)':'#c5d3dc','#edf4fa',2.2);
 for(let x=20;x<sx;x+=20){const a=point([x,0,.02]),b=point([x,sy,.02]);ctx.strokeStyle='#a9bac6';ctx.globalAlpha=.31;ctx.lineWidth=.6;ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.globalAlpha=1}
 for(let y=20;y<sy;y+=20){const a=point([0,y,.02]),b=point([sx,y,.02]);ctx.strokeStyle='#a9bac6';ctx.globalAlpha=.31;ctx.lineWidth=.6;ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.globalAlpha=1}
 // An imported CAD surface is displayed as a *sampled patch* (not a B-Rep renderer).
 if(r.surface_study_3d&&Array.isArray(r.surface_display_grid_z_mm)){
  const grid=r.surface_display_grid_z_mm;
  const [ox,oy,ww,hh]=r.surface_patch_mm;
  const nx=grid[0]?.length||0,ny=grid.length;
  if(nx>1&&ny>1){
   const vertices=(i,j)=>[ox+ww*i/(nx-1),oy+hh*j/(ny-1),grid[j][i]];
   // Back-to-front order is approximate for this fixed-grid 2D canvas view.
   for(let j=ny-2;j>=0;j--)for(let i=0;i<nx-1;i++){
    const z=grid[j][i], shade=Math.round(158+Math.max(-6,Math.min(0,z))*4);
    const fill=`rgba(${shade},${Math.min(239,shade+30)},${Math.min(246,shade+47)},.94)`;
    poly([vertices(i,j),vertices(i+1,j),vertices(i+1,j+1),vertices(i,j+1)],fill,'rgba(51,114,139,.23)',.45);
   }
  }
 }
 // Top-face feature outlines, including illustrative pocket depth (not removed material).
 const source=r.surface_study_3d?[]:smartPayload().features;
 let selectedSources=[];
 if(nxSelected>=0)selectedSources=nxOperationPlan(r)[nxSelected]?.source_features||[];
 source.forEach((f,i)=>{
  const select=selectedSources.includes(i+1),alpha=nxSelected<0||select?1:.4;
  ctx.save();ctx.globalAlpha=alpha;
  const kind=f.type,depth=Number(f.depth_mm)||2,col=nxColors[kind]||'#ffca80';
  if(kind==='hole'){
   const cx=Number(f.x_mm),cy=Number(f.y_mm),radius=Number(f.diameter_mm)/2;
   for(const z of [-depth,.4]){const ring=[];for(let j=0;j<=48;j++){const ang=2*Math.PI*j/48;ring.push(point([cx+radius*Math.cos(ang),cy+radius*Math.sin(ang),z]))};
    nxPalette(ctx,ring,z<0?'#405c6b':'#1d3948',select?'#ffda8a':'#416b82',select?3:1.2)}
  }else{
    const x=Number(f.x_mm),y=Number(f.y_mm),ww=Number(f.width_mm),hh=Number(f.height_mm);
    const corners=[[x,y,.45],[x+ww,y,.45],[x+ww,y+hh,.45],[x,y+hh,.45]];
    if(kind==='pocket'){
     const low=corners.map(v=>[v[0],v[1],-depth]);
     poly(low,'#4a6c7e',select?'#f7c383':'#6b91a4',1.1);
     for(let j=0;j<4;j++)poly([corners[j],corners[(j+1)%4],low[(j+1)%4],low[j]],'#7290a1',null);
    }
    poly(corners,kind==='face'?'rgba(160,203,227,.18)':kind==='contour'?'rgba(141,195,172,.09)':null,select?'#ffe49f':col,select?4:2.1);
  }
  if(select){const pt=point(kind==='hole'?[Number(f.x_mm),Number(f.y_mm),.6]:[Number(f.x_mm),Number(f.y_mm),.6]);ctx.fillStyle='#805508';ctx.font='bold 19px Segoe UI, Arial';ctx.fillText(`F${i+1}`,pt[0]+8,pt[1]-10)}
  ctx.restore()
 });
 for(const zone of (r.fixture_keepouts||[])){
  const [x,y,ww,hh]=zone.rect_mm||[];if(!Number.isFinite(x))continue;
  poly([[x,y,.9],[x+ww,y,.9],[x+ww,y+hh,.9],[x,y+hh,.9]],'rgba(230,86,66,.31)','#ff7e66',2)
 }
 const moves=r.toolpath||[],count=Math.min(moves.length,Math.round(moves.length*Number($('camTimeline').value)/100));
 // Cut and rapid are rendered separately, avoiding the illusion of material removal.
 for(let i=0;i<count;i++){
  const m=moves[i],rapid=m.mode==='G0';if((rapid&&!nxShowRapid)||(!rapid&&!nxShowCut))continue;
  const selected=nxSelected<0||m.operation===nxSelected+1;
  const a=point(m.from_mm),b=point(m.to_mm);ctx.save();ctx.globalAlpha=selected?1:.16;
  ctx.strokeStyle=rapid?'#007D92':'#B94E0C';ctx.lineWidth=rapid?2:3.7;ctx.setLineDash(rapid?[10,7]:[]);
  ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b);ctx.stroke();ctx.restore();
 }
 ctx.setLineDash([]);
 const m=count?moves[count-1]:null;
 if(m){const [x,y]=point(m.to_mm);ctx.save();ctx.shadowColor='#e8f6ff';ctx.shadowBlur=19;ctx.strokeStyle='#596C7F';ctx.lineWidth=2.3;ctx.beginPath();ctx.arc(x,y,8,0,2*Math.PI);ctx.stroke();ctx.beginPath();ctx.moveTo(x-17,y);ctx.lineTo(x+17,y);ctx.moveTo(x,y-17);ctx.lineTo(x,y+17);ctx.stroke();ctx.restore();ctx.fillStyle='#31485C';ctx.font='14px Consolas,monospace';ctx.fillText(`X${m.to_mm[0].toFixed(1)} Y${m.to_mm[1].toFixed(1)} Z${m.to_mm[2].toFixed(1)}`,Math.max(10,Math.min(w-320,x+20)),Math.max(90,Math.min(h-30,y-16)))}
 // Axis triad and grounded view labels.
 const anchor=[80,h-80],origin=point([sx/2,sy/2,0]);
 for(const [label,axis,col] of [['X',[1,0,0],'#ff9284'],['Y',[0,1,0],'#a8db9e'],['Z',[0,0,1],'#93c9ef']]){
   const p=point([sx/2+axis[0]*15,sy/2+axis[1]*15,axis[2]*15]);const vx=(p[0]-origin[0]),vy=(p[1]-origin[1]),L=Math.hypot(vx,vy)||1;const end=[anchor[0]+vx/L*37,anchor[1]+vy/L*37];
   ctx.strokeStyle=col;ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(...anchor);ctx.lineTo(...end);ctx.stroke();ctx.fillStyle=col;ctx.font='bold 16px Arial';ctx.fillText(label,end[0]+5,end[1]-4)
 }
 ctx.fillStyle='#536B7E';ctx.font='15px Segoe UI,Arial';ctx.fillText(`STOCK  ${sx} × ${sy} × ${sz} mm  •  G54 reference frame not verified`,28,h-92);
 $('camSegmentText').textContent=`${count} / ${moves.length} moves`;
}
// Replace the v0.20 top-down-only drawing with an interactive original isometric preview.
drawCAM=nxDrawCAM;
const oldRenderCamReport=renderCamReport;
renderCamReport=function(r){nxStop();oldRenderCamReport(r);nxClearDirty();nxSelected=-1;nxRebuildTree();nxSelect(0);$('nxStatusChip')?.remove?.();};
const nxCanvas=$('camCanvas');let nxDrag=null;
nxCanvas.addEventListener('pointerdown',e=>{if(e.button!==0)return;nxDrag={x:e.clientX,y:e.clientY,yaw:nxOrbit.yaw,pitch:nxOrbit.pitch};nxCanvas.setPointerCapture(e.pointerId)});
nxCanvas.addEventListener('pointermove',e=>{if(!nxDrag)return;nxOrbit.yaw=nxDrag.yaw+(e.clientX-nxDrag.x)*.008;nxOrbit.pitch=Math.min(1.56,Math.max(.2,nxDrag.pitch+(e.clientY-nxDrag.y)*.006));nxView='iso';$('nxViewMode').textContent='ORBIT';drawCAM(camResult)});
nxCanvas.addEventListener('pointerup',()=>nxDrag=null);nxCanvas.addEventListener('pointercancel',()=>nxDrag=null);
nxCanvas.addEventListener('wheel',e=>{e.preventDefault();nxOrbit.zoom=Math.max(.45,Math.min(3.5,nxOrbit.zoom*Math.exp(-e.deltaY*.001)));drawCAM(camResult)},{passive:false});
$('camFeatureList').addEventListener('input',nxMarkDirty);
$('resetSmartCAM').addEventListener('click',nxMarkDirty);
$('camAddFeature').addEventListener('click',nxMarkDirty);
const nxPreviousCadInspection=performCadInspection;
performCadInspection=async function(payload){await nxPreviousCadInspection(payload);nxMarkDirty()};
$('camFeatureList').addEventListener('click',e=>{if(e.target?.textContent==='Remove')nxMarkDirty()});
for(const id of ['stockX','stockY','stockZ','safeZ','camMaterial','camStrategy','useFixture','fixtureX','fixtureY','fixtureW','fixtureH','fixtureZ','smartCadReview'])$(id).addEventListener('change',nxMarkDirty);
// Exporting stale NC would misrepresent a pending setup edit as the latest result.
for(const id of ['saveNC','saveCAM']){
 const prior=$(id).onclick;$(id).onclick=e=>{if(nxDirty){status('camMsg','Regenerate the edited setup before export.',true);return}prior?.(e)}
}
$('camProcessRows').addEventListener('click',e=>{const tr=e.target.closest('tr');if(!tr||!camResult)return;const index=[...$('camProcessRows').children].indexOf(tr);if(index>=0)nxSelect(index)});
// Keep interactive state coherent when a different workspace tab is opened.
document.querySelectorAll('.nav').forEach(b=>b.addEventListener('click',()=>nxStop()));

/* v0.22 CAD-driven restricted feature workflow and approximate stock preview. */
let nxStockResult=null,nxCADDigest=null;
const nxOldPayload=smartPayload;
smartPayload=function(){
 const r=nxOldPayload();
 if(r.cad_source&&nxCADDigest)r.cad_sha256=nxCADDigest;
 r.features.forEach((feature,i)=>{if(feature.type==='pocket'){
   feature.pattern=$('camFeatureList').children[i]?.dataset.pattern||$('camPocketPattern').value;
 }});
 return r;
};
const nxOldResetSmartFeatures=resetSmartFeatures;
resetSmartFeatures=function(){nxCADDigest=null;nxOldResetSmartFeatures();$('camPocketPattern').value='offset';$('nxCADSummary').textContent='No topology analysis performed.';nxClearStock();};
function nxClearStock(){nxStockResult=null;$('nxStockVolume').textContent='Removed volume: —';$('nxStockCells').textContent='Grid resolution: —';$('nxStockDepth').textContent='Maximum depth: —';
 const canvas=$('nxStockCanvas');const ctx=canvas.getContext('2d');ctx.fillStyle='#142c3a';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#405E70';ctx.font='16px Segoe UI,Arial';ctx.fillText('Generate a toolpath, then calculate a grid preview',28,canvas.height/2)}
function nxDrawStock(r){
 const canvas=$('nxStockCanvas'),ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
 ctx.fillStyle='#0b1d2b';ctx.fillRect(0,0,w,h);
 const cellW=w/r.width_cells,cellH=h/r.height_cells,thickness=r.stock_mm[2];
 r.depth_grid_mm.forEach((row,j)=>row.forEach((depth,i)=>{
  const ratio=depth/thickness;
  ctx.fillStyle=depth===0?'#657f8d':`hsl(${205-ratio*167} 82% ${29+ratio*30}%)`;
  ctx.fillRect(i*cellW,h-(j+1)*cellH,Math.ceil(cellW+.3),Math.ceil(cellH+.3));
 }));
 ctx.strokeStyle='#e8eff5';ctx.lineWidth=2;ctx.strokeRect(1,1,w-2,h-2);
 $('nxStockVolume').textContent=`Approx. swept removal: ${r.estimated_removed_volume_mm3.toLocaleString()} mm³ (${r.estimated_removed_pct.toFixed(2)}% of box)`;
 $('nxStockCells').textContent=`Grid: ${r.width_cells} × ${r.height_cells} · cell ${r.cell_size_mm.join(' × ')} mm`;
 $('nxStockDepth').textContent=`Max cutter depth: ${r.max_grid_depth_mm.toFixed(2)} mm`;
}
const nxBeforeNewCadInspection=performCadInspection;
performCadInspection=async function(payload){
 if(['step','stp'].includes(payload.format)){
  const result=await post('/api/v1/cam/cad-analyze',payload);
  nxCADDigest=result.source_sha256||null;
  smartCADSource=false;smartCADPayload=payload;$('smartCadReview').checked=false;
  if(result.dimensions_mm?.length===3){$('stockX').value=result.dimensions_mm[0];$('stockY').value=result.dimensions_mm[1];$('stockZ').value=result.dimensions_mm[2];}
  const supported=(result.ready_for_cam?result.features.filter(f=>f.supported_by_tool_library):[]);
  if(supported.length){
    $('camFeatureList').replaceChildren();
    for(const f of supported){
      if(f.type==='top_rectangular_pocket_candidate')addSmartFeature({type:'pocket',x_mm:f.rect_mm[0],y_mm:f.rect_mm[1],width_mm:f.rect_mm[2],height_mm:f.rect_mm[3],depth_mm:f.depth_mm});
      if(f.type==='through_z_hole_candidate'||f.type==='blind_z_hole_candidate')addSmartFeature({type:'hole',x_mm:f.x_mm,y_mm:f.y_mm,diameter_mm:f.diameter_mm,depth_mm:f.depth_mm});
    }
    smartCADSource=true;
    if(result.dimensions_mm?.length===3){$('stockX').value=result.dimensions_mm[0];$('stockY').value=result.dimensions_mm[1];$('stockZ').value=result.dimensions_mm[2];}
  }
  const pockets=result.features.filter(f=>f.type==='top_rectangular_pocket_candidate').length;
  const holes=result.features.filter(f=>f.type.endsWith('_hole_candidate')).length;
  const unsupported=result.features.length-supported.length;
  $('smartCadStatus').textContent=`${result.status} · ${result.dimensions_mm?.join(' × ')||'?'} mm · ${result.features.length} candidate(s), ${supported.length} supported`;
  $('nxCADSummary').textContent=`BREP · SHA256 ${result.source_sha256?.slice(0,12)||'—'}… · ${result.solids||0} solid(s) · ${result.faces||0} faces · ${pockets} pocket(s) · ${holes} hole(s) · ${unsupported} unplanned candidate(s). ${result.warnings?.[0]||result.error||''}`;
  status('camMsg',supported.length?'CAD candidates loaded. Inspect every feature and explicitly confirm the review checkbox before generating.':'No supported geometry could be planned; inspect the STEP and add features manually.',!supported.length);
  nxClearStock();nxMarkDirty();return;
 }
 await nxBeforeNewCadInspection(payload);
 $('nxCADSummary').textContent='STL triangles only · geometric feature machining intentionally disabled.';
};
$('smartPocketCAD').onclick=async()=>{
 try{const r=await fetch('/api/v1/cam/demo-step');const payload=await r.json();if(!r.ok)throw Error(payload.error||'Could not retrieve synthetic STEP');await performCadInspection(payload)}catch(e){status('camMsg',e.message,true)}
};
const nxBeforeRender=renderCamReport;
renderCamReport=function(r){nxBeforeRender(r);nxClearStock();nxOpenProperties('operation')};
const nxBeforeDirty=nxMarkDirty;
nxMarkDirty=function(){nxBeforeDirty();nxClearStock()};
async function nxRunStockGrid(){
 try{
  if(!camResult||nxDirty)throw Error('Generate the latest toolpath before previewing removal.');
  if(camResult.surface_study_3d)throw Error('Use 3D CAD compare for surface studies; 2.5D grid cannot regenerate this operation.');
  const job=camResult.suggested_job||JSON.parse($('camJob').value);
  $('nxStockVolume').textContent='Calculating limited height grid...';
  const result=await post('/api/v1/cam/stock-preview',{job,resolution_mm:2});
  nxStockResult=result;nxDrawStock(result);nxDock('stock');
  status('camMsg','2.5D height-grid subtraction generated · NOT stock/part geometry or machine verified.');
 }catch(e){$('nxStockVolume').textContent='Stock preview unavailable';status('camMsg',e.message,true)}
}
$('nxSimulate').onclick=nxRunStockGrid;
$('nxRunStock').onclick=nxRunStockGrid;
$('camPocketPattern').addEventListener('change',nxMarkDirty);
nxClearStock();


/* v0.23 — sampled 3D STEP comparison, 3-axis surface study and external CAM handoff.
 * All comparisons regenerate toolpaths server-side; no machine-ready status.
 */
let nxVoxelResult=null,nxSurfaceRequest=null;
const nxBeforeDirtyV023=nxMarkDirty;
nxMarkDirty=function(){nxBeforeDirtyV023();nxClear3D();nxSurfaceRequest=null};
const nxBeforeRenderV023=renderCamReport;
renderCamReport=function(r){nxBeforeRenderV023(r);nxClear3D();$('nxMachiningMode').textContent=r.surface_study_3d?'3-AXIS / SAMPLED STEP SURFACE':'2.5D / 3-AXIS';};
function nxClear3D(){
 nxVoxelResult=null;
 $('nxVoxelOvercut').textContent='Approx. overcut: —';
 $('nxVoxelRemaining').textContent='Remaining excess: —';
 $('nxVoxelResolution').textContent='Voxel resolution: —';
 const c=$('nxVoxelCanvas'),ctx=c.getContext('2d');
 ctx.fillStyle='#142c3a';ctx.fillRect(0,0,c.width,c.height);
 ctx.fillStyle='#405E70';ctx.font='16px Segoe UI,Arial';
 ctx.fillText('Import a STEP, confirm review and generate a preview, then compare',18,c.height/2);
}
function nxDrawVoxel(r){
 const canvas=$('nxVoxelCanvas'),ctx=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
 const [nx,ny]=r.grid,cw=w/nx,ch=h/ny;
 ctx.fillStyle='#0b1e2d';ctx.fillRect(0,0,w,h);
 for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){
  let col='#314e60';
  const gouge=r.overcut_xy_voxel_counts[j][i];
  const excess=r.remaining_xy_voxel_counts[j][i];
  if(gouge)col=`rgb(${Math.min(255,146+gouge*32)},${Math.max(35,105-gouge*12)},${Math.max(40,110-gouge*14)})`;
  else if(excess)col=`rgb(240,${Math.max(90,183-excess*12)},73)`;
  else if(r.target_xy_voxel_counts[j][i])col='#637f90';
  ctx.fillStyle=col;ctx.fillRect(i*cw,h-(j+1)*ch,Math.ceil(cw+.4),Math.ceil(ch+.4));
 }
 ctx.lineWidth=2;ctx.strokeStyle='#dce7ef';ctx.strokeRect(1,1,w-2,h-2);
 $('nxVoxelOvercut').textContent=`Potential overcut: ${r.estimated_overcut_mm3.toLocaleString()} mm³`;
 $('nxVoxelRemaining').textContent=`Remaining excess: ${r.estimated_remaining_excess_mm3.toLocaleString()} mm³`;
 $('nxVoxelResolution').textContent=`Grid ${r.grid.join(' × ')} · voxel ${r.voxel_pitch_mm.join(' × ')} mm`;
}
function nxReviewedCAD(){
 if(!smartCADPayload||!['step','stp'].includes(smartCADPayload.format))throw Error('Inspect a STEP solid first. STL cannot be compared to the exact target.');
 if(!$('smartCadReview').checked)throw Error('Confirm the inspected STEP orientation and machining setup in Setup / CAD first.');
 return smartCADPayload;
}
async function nxVerify3D(){
 try{
  const cad=nxReviewedCAD();
  if(!camResult||nxDirty)throw Error('Generate a current CAM preview before running 3D target comparison.');
  const body={cad,operator_review_confirmed:true,cad_sha256:nxCADDigest,pitch_mm:3};
  if(camResult.surface_study_3d){
   if(!nxSurfaceRequest)throw Error('Generate a current 3D surface study to compare');
   body.surface_request=nxSurfaceRequest;
  }else body.job=camResult.suggested_job||JSON.parse($('camJob').value);
  $('nxVoxelOvercut').textContent='Comparing regenerated cutter path against sampled STEP solid…';
  const r=await post('/api/v1/cam/verify-3d',body);
  nxVoxelResult=r;nxDrawVoxel(r);nxDock('cad3d');
  status('camMsg',`3D CAD voxel study complete: possible overcut ${r.estimated_overcut_mm3.toFixed(0)} mm³; remaining excess ${r.estimated_remaining_excess_mm3.toFixed(0)} mm³. Not dimensional or machine verification.`);
 }catch(e){$('nxVoxelOvercut').textContent='Comparison not available';status('camMsg',e.message,true)}
}
async function nxBuildSurface(){
 try{
  const cad=nxReviewedCAD();
  const config={rect_mm:['nxSurfX','nxSurfY','nxSurfW','nxSurfH'].map(id=>Number($(id).value)),
      spacing_mm:Number($('nxSurfPitch').value),safe_z_mm:Number($('safeZ').value)};
  if(config.rect_mm.some(v=>!Number.isFinite(v))||!Number.isFinite(config.spacing_mm))throw Error('Surface patch parameters must be finite numbers');
  const r=await post('/api/v1/cam/surface-study',{cad,operator_review_confirmed:true,...config});
  camResult=r;renderCamReport(r);nxSurfaceRequest=config;nxOpenProperties('operation');nxDock('plan');
  status('camMsg',`STEP heightfield sampled (${r.surface_samples.join(' × ')}). ${r.toolpath.length} 3-axis ball-nose reference moves. A finishing STUDY only — no machine post or roughing.`);
 }catch(e){status('camMsg',e.message,true)}
}
async function nxExportFreeCAD(){
 try{
  const cad=nxReviewedCAD();
  if(!camResult||nxDirty)throw Error('Generate the current 2.5D job first');
  if(camResult.surface_study_3d)throw Error('FreeCAD handoff supports the reviewed 2.5D job only; 3D surface studies require manual programming in FreeCAD CAM.');
  const job=camResult.suggested_job||JSON.parse($('camJob').value);
  const r=await post('/api/v1/cam/freecad-handoff',{cad,job,operator_review_confirmed:true,cad_sha256:nxCADDigest});
  const raw=atob(r.content_b64),bytes=new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
  const blob=new Blob([bytes],{type:'application/zip'}),url=URL.createObjectURL(blob);
  const a=document.createElement('a');a.href=url;a.download=r.filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1200);
  status('camMsg',`FreeCAD review package exported (${Math.round(r.size_bytes/1024)} KB). Import STEP and manually create/check the CAM job and post in FreeCAD. No CNC code qualified.`);
 }catch(e){status('camMsg',e.message,true)}
}
$('nxVerify3D').onclick=nxVerify3D;$('nxRunVerify3D').onclick=nxVerify3D;$('nxCompareInSetup').onclick=nxVerify3D;
$('nxSurfaceStudy').onclick=()=>{nxOpenProperties('setup');$('nxSurfX').focus()};
$('nxSurfaceBuild').onclick=nxBuildSurface;
$('nxSurfaceDemo').onclick=async()=>{try{
  const response=await fetch('/api/v1/cam/surface-demo'),payload=await response.json();
  if(!response.ok)throw Error(payload.error||'3D ramp demo unavailable');
  await performCadInspection(payload);
  for(const [id,val] of Object.entries({nxSurfX:12,nxSurfY:12,nxSurfW:75,nxSurfH:52,nxSurfPitch:4}))$(id).value=val;
  nxOpenProperties('setup');
  status('camMsg','Shallow-slope STEP demonstration loaded. Confirm review, then generate 3D surface study.');
 }catch(e){status('camMsg',e.message,true)}};
$('nxFreeCAD').onclick=nxExportFreeCAD;$('nxFreeCADInSetup').onclick=nxExportFreeCAD;
for(const id of ['nxSurfX','nxSurfY','nxSurfW','nxSurfH','nxSurfPitch'])$(id).addEventListener('input',nxMarkDirty);
$('smartCadFile').addEventListener('change',nxMarkDirty);
nxClear3D();


/* v0.24: bounded OCC solid comparison, explicit holder screening, FreeCAD Job draft.
 * Server always regenerates CAM moves; results are evidence only and never CNC approval.
 */
function nxCurrent2dJob(){
 const cad=nxReviewedCAD();
 if(!camResult||nxDirty)throw Error('Generate a current CAM preview after reviewing STEP geometry.');
 if(camResult.surface_study_3d)throw Error('This verification requires a standard 2.5D job; use the voxel study for ball-nose 3D surface paths.');
 const job=camResult.suggested_job||JSON.parse($('camJob').value);
 return {cad,job,operator_review_confirmed:true,cad_sha256:nxCADDigest};
}
async function nxCompareSolid(){
 try{
  const req=nxCurrent2dJob();
  $('nxSolidStatus').textContent='Performing OCC B-Rep Boolean on simplified flat cylindrical cutter sweeps…';nxDock('solid');
  const r=await post('/api/v1/cam/verify-solid',req);
  $('nxSolidRemoved').textContent=r.removed_volume_mm3.toLocaleString()+' mm³';
  $('nxSolidGouge').textContent=r.overcut_into_target_mm3.toLocaleString()+' mm³';
  $('nxSolidExcess').textContent=r.uncut_excess_mm3.toLocaleString()+' mm³';
  $('nxSolidStatus').textContent=`B-Rep Boolean complete for ${r.cutting_segments_evaluated} idealized cutter strokes. NOT a real-tool or machine-safety verification.`;
  status('camMsg','Solid Boolean calculation complete. Result is only as accurate as the simplified tool geometry; real cutter, holder, machine and stock tolerances unverified.');
 }catch(e){$('nxSolidStatus').textContent=e.message;status('camMsg',e.message,true)}
}
async function nxScreenHolders(){
 try{
  const req=nxCurrent2dJob(),dia=Number($('nxHolderDia').value),length=Number($('nxHolderLength').value),stickout=Number($('nxStickout').value);
  if(![dia,length,stickout].every(Number.isFinite))throw Error('Enter finite holder diameter/length/stickout');
  const tids=new Set((camResult.toolpath||[]).map(x=>x.tool).filter(x=>x!==null));
  const tools={};for(const tid of tids)tools[String(tid)]={holder_diameter_mm:dia,holder_length_mm:length,stickout_mm:stickout};
  const r=await post('/api/v1/cam/check-clearance',{job:req.job,cad:req.cad,cad_sha256:req.cad_sha256,operator_review_confirmed:true,tool_envelopes:tools});
  nxDock('solid');
  $('nxHolderStatus').textContent=`${r.screening_status}: ${r.holder_fixture_flags_count} clamp flags, ${r.holder_part_flags_count} CAD-part flags. ${r.moves_checked} motions, ${r.fixture_count} declared clamps. Part check: ${r.holder_part_check_status}. No machine clearance claim.`;
  status('camMsg',(r.holder_fixture_flags_count||r.holder_part_flags_count)?`WARNING: ${r.holder_fixture_flags_count} holder/clamp, ${r.holder_part_flags_count} holder/CAD possible interferences. Investigate.`:'Holder screening complete; no real machine-clearance certification.',Boolean(r.holder_fixture_flags_count||r.holder_part_flags_count));
 }catch(e){$('nxHolderStatus').textContent=e.message;status('camMsg',e.message,true)}
}
async function nxFreeCADJob(){
 try{
  const req=nxCurrent2dJob();
  const r=await post('/api/v1/cam/freecad-job-draft',req);
  const raw=atob(r.content_b64),bytes=new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
  const url=URL.createObjectURL(new Blob([bytes],{type:'application/zip'}));
  const a=document.createElement('a');a.href=url;a.download=r.filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1200);
  status('camMsg','FreeCAD CAM Job DRAFT package exported. Run its macro INSIDE FreeCAD, then bring the runtime receipt back. No post or NC has been approved.');
 }catch(e){status('camMsg',e.message,true)}
}
async function nxVerifyFreecadReceipt(){
 try{
  const req=nxCurrent2dJob(),file=$('nxFreecadReceiptFile').files[0];
  if(!file||file.size>16000)throw Error('Select a small FreeCAD runtime receipt .json (max 16 kB)');
  const receipt=JSON.parse(await file.text());
  const r=await post('/api/v1/cam/freecad-receipt-check',{...req,receipt});
  status('camMsg',r.receipt_consistent?'FreeCAD receipt fingerprints match this setup. Receipt is unsigned: actual FreeCAD execution and CAM safety NOT independently authenticated.':'FreeCAD receipt does not match current setup or reports import/job failure.',!r.receipt_consistent);
 }catch(e){status('camMsg',e.message,true)}
}
$('nxSolid').onclick=nxCompareSolid;$('nxRunSolid').onclick=nxCompareSolid;$('nxSolidInSetup').onclick=nxCompareSolid;
$('nxHolder').onclick=nxScreenHolders;$('nxRunHolder').onclick=nxScreenHolders;$('nxHolderInSetup').onclick=nxScreenHolders;
$('nxFreeCADBridge').onclick=nxFreeCADJob;$('nxBridgeInSetup').onclick=nxFreeCADJob;
$('nxCheckFreecadReceipt').onclick=nxVerifyFreecadReceipt;
for(const id of ['nxHolderDia','nxHolderLength','nxStickout'])$(id).addEventListener('input',()=>{$('nxHolderStatus').textContent='Holder profile changed — rerun screening.'});
const _nx024OldDirty=nxMarkDirty;
nxMarkDirty=function(){_nx024OldDirty();$('nxSolidStatus').textContent='CAM setup changed — run solid Boolean on the regenerated plan.';$('nxHolderStatus').textContent='CAM setup changed — rerun holder check.';
 for(const id of ['nxSolidRemoved','nxSolidGouge','nxSolidExcess'])$(id).textContent='—';};

// A newly generated CAM plan supersedes any previous solid or holder result.
const _nx024BeforeRender = renderCamReport;
renderCamReport = function(result) {
 _nx024BeforeRender(result);
 for (const id of ['nxSolidRemoved', 'nxSolidGouge', 'nxSolidExcess']) $(id).textContent='—';
 $('nxSolidStatus').textContent='New toolpath generated — recompute B-Rep comparison.';
 $('nxHolderStatus').textContent='New toolpath generated — rerun holder screening.';
};
// Existing v0.20/v0.21 input event handlers may have captured the old nxMarkDirty;
// still visually invalidate old checks when editing those earlier fields.
$('cam').addEventListener('input', () => {
 if (nxDirty) {
  for (const id of ['nxSolidRemoved', 'nxSolidGouge', 'nxSolidExcess']) $(id).textContent='—';
  $('nxSolidStatus').textContent='Setup modified — regenerate a plan and recompute solid study.';
  $('nxHolderStatus').textContent='Setup modified — regenerate plan and recheck holder clearance.';
 }
});


/* v0.25 — strategy comparison workbench. One selected candidate is regenerated server-side
 * and must remain an unverified CAM preview. No controller connection is possible here.
 */
let nxStrategyStudy=null;
function nxClearStrategy(){
 nxStrategyStudy=null;
 $('nxStrategyStatus').textContent='The setup changed. Generate the current CAM plan, then compare again.';
 $('nxStrategyFacts').replaceChildren(...['Original: —','Fastest calculated: —','Relative change: —'].map(t=>{const e=document.createElement('span');e.textContent=t;return e}));
 $('nxStrategyRows').replaceChildren();
 const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=8;td.textContent='Comparison is not current';tr.append(td);$('nxStrategyRows').append(tr);
 $('nxExportStrategy').disabled=true;
}
const nx025OldDirty=nxMarkDirty;
nxMarkDirty=function(){nx025OldDirty();nxClearStrategy()};
// Input listeners in early versions may already point to an older dirty callback.
$('cam').addEventListener('input',()=>{if(nxDirty&&nxStrategyStudy)nxClearStrategy()});
function nxTime(v){return Number.isFinite(v)?v.toFixed(1)+' s':'—'}
function nxStrategyLabel(id){
 if(id==='original')return 'Current feature setup';
 const match=id.match(/^(raster_y|raster|offset|oneway_x)_t([12])_(reference|slower_assumption)$/);
 if(!match)return id;
 const label={raster:'X zig-zag',raster_y:'Y zig-zag',offset:'Concentric offset',oneway_x:'One-way X'}[match[1]];
 return `${label} · Ø${match[2]==='1'?6:10} · ${match[3]==='reference'?'nominal':'75% nominal'} feed`;
}
function nxShowStrategyStudy(result){
 nxStrategyStudy=result;const baseline=result.baseline_cycle_s,fast=result.fastest_illustrative_cycle_s;
 const texts=[`Current: ${nxTime(baseline)}`,`Fastest modeled: ${nxTime(fast)}`,
   `Difference: ${nxTime(baseline-fast)} (not validated)`];
 $('nxStrategyFacts').replaceChildren(...texts.map(v=>{const el=document.createElement('span');el.textContent=v;return el}));
 $('nxStrategyStatus').textContent=`${result.candidates.filter(c=>c.available).length}/${result.candidates.length} modeled alternatives generated. Select Preview to update the actual toolpath and inspector; this is NOT approval to machine.`;
 const tbody=$('nxStrategyRows');tbody.replaceChildren();
 for(const r of [...result.candidates].sort((a,b)=>(a.available?0:1)-(b.available?0:1)||(a.cycle_s??Infinity)-(b.cycle_s??Infinity))){
  const tr=document.createElement('tr');
  if(!r.available)tr.classList.add('unavailable');
  if(r.id===result.fastest_illustrative_id)tr.classList.add('fastest');
  const breakdown=r.timing_s||{},overhead=(breakdown.assumed_tool_change_s||0)+(breakdown.assumed_misc_s||0);
  for(const v of [nxStrategyLabel(r.id),r.available?nxTime(r.cycle_s):'NOT SUPPORTED',
    nxTime(breakdown.cutting_s),nxTime(breakdown.plunge_s),nxTime(breakdown.rapid_s),
    r.available?nxTime(overhead):'—',r.available?(r.delta_vs_original_s>0?'+':'')+nxTime(r.delta_vs_original_s):'—']){
    const td=document.createElement('td');td.textContent=v;td.title=r.available?'Distance / feed only':r.reason;tr.append(td);
  }
  const td=document.createElement('td'),button=document.createElement('button');button.type='button';button.textContent='Preview';button.disabled=!r.available;
  button.onclick=()=>nxPreviewStrategy(r.id);td.append(button);tr.append(td);tbody.append(tr);
 }
 $('nxExportStrategy').disabled=false;
}
async function nxComparePaths(){
 try{
  if(!camResult||nxDirty||!camResult.smart_cam)throw Error('Generate an up-to-date Smart CAM plan before comparing strategies.');
  nxDock('strategy');$('nxStrategyStatus').textContent='Calculating complete reference toolpaths for each candidate…';
  const request=smartPayload(),snapshot=JSON.stringify(request);
  const study=await post('/api/v1/cam/compare-strategies',request);
  if(nxDirty||JSON.stringify(smartPayload())!==snapshot)throw Error('Setup changed during comparison; rerun the study.');
  nxShowStrategyStudy(study);status('camMsg','Strategy study calculated. Time, cutter and raster comparisons are illustrative; choose Preview to inspect one candidate.');
 }catch(e){$('nxStrategyStatus').textContent=e.message;status('camMsg',e.message,true)}
}
async function nxPreviewStrategy(variant){
 try{
  if(!nxStrategyStudy||nxDirty)throw Error('Comparison is stale; regenerate and recalculate it first.');
  const request=smartPayload(),snapshot=JSON.stringify(request);
  const r=await post('/api/v1/cam/strategy-preview',{request,variant_id:variant});
  if(nxDirty||JSON.stringify(smartPayload())!==snapshot)throw Error('Setup changed during strategy preview; regenerate before selecting.');
  // Apply exact reviewed feature overrides returned by the server, without hand-editing NC.
  r.scenario_features.forEach((f,i)=>{
   const row=$('camFeatureList').children[i];if(!row)return;
   for(const key of ['tool_id','feed_mm_min','rpm','stepdown_mm','stepover_pct','pattern']){
    if(Object.prototype.hasOwnProperty.call(f,key))row.dataset[key]=String(f[key]);
    else delete row.dataset[key];
   }
  });
  const previousStudy=nxStrategyStudy;
  camResult=r;renderCamReport(r);
  nxStrategyStudy=previousStudy;
  nxDock('strategy');
  $('nxStrategyStatus').textContent=`Previewing ${nxStrategyLabel(variant)}: ${nxTime(r.estimated_cycle_s)}. Selected features updated; rerun comparison if you edit or want a new baseline.`;
  status('camMsg',`Generated ${nxStrategyLabel(variant)} · ${nxTime(r.estimated_cycle_s)}. G-code and geometry are UNVERIFIED; external CAM review required.`);
 }catch(e){status('camMsg',e.message,true);$('nxStrategyStatus').textContent=e.message}
}
$('nxCompareStrategies').onclick=nxComparePaths;
$('nxRunStrategyCompare').onclick=nxComparePaths;
$('nxExportStrategy').onclick=()=>{if(nxStrategyStudy&&!nxDirty)download(JSON.stringify(nxStrategyStudy,null,2),'forgetwin-strategy-study-v025.json')};
$('resetSmartCAM').addEventListener('click',nxClearStrategy);
$('runSmartCAM').addEventListener('click',()=>{if(nxStrategyStudy)nxClearStrategy()});
$('cam').addEventListener('change',()=>{if(nxDirty&&nxStrategyStudy)nxClearStrategy()});

/* v0.26 — transparent multi-tool, multipass process comparison with alternative
 * nominal and stop-to-stop acceleration timing models. Never CNC-ready.
 */
let nxProcessStudy=null,nxProcessPreview=null,nxProcessEpoch=0;
const nxProcessInputs=['nxProcessTiming','nxProcessChange','nxProcessAccel','nxProcessStart','nxProcessMisc'];
function nxProcessAssumptions(){
 return {timing_mode:$('nxProcessTiming').value,tool_change_s:Number($('nxProcessChange').value),
  accel_mm_s2:Number($('nxProcessAccel').value),spindle_start_s:Number($('nxProcessStart').value),misc_s:Number($('nxProcessMisc').value)};
}
function nxInvalidateProcess(){
 ++nxProcessEpoch;nxProcessStudy=null;nxProcessPreview=null;
 $('nxProcessStatus').textContent='Inputs changed. Generate a current plan and compare the process again.';
 $('nxProcessRows').replaceChildren();$('nxProcessDetail').hidden=true;$('nxRestEvidence').hidden=true;
 $('nxExportProcess').disabled=true;$('nxExportProcessCSV').disabled=true;
 $('nxProcessFacts').replaceChildren(...['Current: —','Alternatives: —','Selected: —'].map(t=>{const e=document.createElement('span');e.textContent=t;return e}));
}
const nx026OldDirty=nxMarkDirty;
nxMarkDirty=function(){nx026OldDirty();nxInvalidateProcess()};
for(const id of nxProcessInputs)$(id).addEventListener('change',nxInvalidateProcess);
$('cam').addEventListener('input',()=>{if(nxDirty&&nxProcessStudy)nxInvalidateProcess()});
$('resetSmartCAM').addEventListener('click',nxInvalidateProcess);
$('runSmartCAM').addEventListener('click',()=>{if(nxProcessStudy)nxInvalidateProcess()});
function nxCSVCell(v){const s=String(v??'');return /[",\n\r]/.test(s)?'"'+s.replaceAll('"','""')+'"':s}
function nxProcessRows(report){
 const list=$('nxProcessRows');list.replaceChildren();
 for(const r of report.candidates){
  const tr=document.createElement('tr');
  if(!r.available)tr.classList.add('unavailable');
  if(r.available&&r.id===report.fastest_illustrative_id)tr.classList.add('fastest');
  for(const v of [r.label,r.available?nxTime(r.modeled_cycle_s):'UNAVAILABLE',
   r.available?nxTime(r.ideal_distance_s):'—',r.available?nxTime(r.stop_go_s):'—',
   r.available?String(r.tool_changes):'—',r.available&&r.rest_evidence?.length?r.rest_evidence.reduce((n,e)=>n+e.modeled_leftover_after_mm3,0).toFixed(1)+' mm³':'—',r.available?nxTime(r.delta_vs_baseline_s):'—']){
   const td=document.createElement('td');td.textContent=v;td.title=r.available?'Scenario estimate (not measured)':(r.reason||'Unsupported geometry');tr.append(td);
  }
  const td=document.createElement('td'),button=document.createElement('button');button.type='button';button.textContent='Preview';button.disabled=!r.available;
  button.onclick=()=>nxPreviewProcess(r.id);td.append(button);tr.append(td);list.append(tr);
 }
}
function nxShowProcessOperations(result){
 nxProcessPreview=result;const timing=result.process_study.timing,ops=timing.operations;
 $('nxProcessDetail').hidden=false;
 const rest=result.rest_evidence||[];
 $('nxRestEvidence').hidden=!rest.length;
 if(rest.length){
   const before=rest.reduce((t,e)=>t+e.modeled_leftover_before_mm3,0);
   const after=rest.reduce((t,e)=>t+e.modeled_leftover_after_mm3,0);
   const reduced=rest.reduce((t,e)=>t+e.modeled_residual_reduction_mm3,0);
   const strokes=rest.reduce((t,e)=>t+e.cleanup_strokes,0);
   $('nxRestFacts').replaceChildren(...[
     `Before: ${before.toFixed(1)} mm³`, `After: ${after.toFixed(1)} mm³`,
     `Modeled reduction: ${reduced.toFixed(1)} mm³`,`${strokes} short strokes`
   ].map(value=>{const element=document.createElement('span');element.textContent=value;return element}));
 }

 $('nxProcessDetailName').textContent=`${result.process_study.label} · ${nxTime(timing.modeled_total_s)} · ${timing.assumptions.timing_mode.replaceAll('_',' ')}`;
 const bar=$('nxProcessTimeline');bar.replaceChildren();const total=ops.reduce((sum,op)=>sum+op.duration_s,0)||1;
 const tbody=$('nxProcessOperations');tbody.replaceChildren();
 for(let i=0;i<ops.length;i++){
  const op=ops[i];
  const b=document.createElement('button');b.type='button';b.style.flex=String(Math.max(.02,op.duration_s/total));
  b.title=`${op.stage} · ${nxTime(op.duration_s)} · T${op.tool_id}`;b.textContent=`T${op.tool_id}`;
  b.setAttribute('aria-label',`Select operation ${i+1}, ${op.stage}`);
  b.onclick=()=>nxSelect(i);bar.append(b);
  const tr=document.createElement('tr');
  for(const value of [op.stage,`T${op.tool_id} Ø${op.tool_diameter_mm}`,`${Math.round(op.feed_mm_min)} / ${Math.round(op.rpm)}`,`${op.distance_mm.toFixed(1)} mm`,nxTime(timing.assumptions.timing_mode==='stop_go'?op.stop_go_motion_s:op.ideal_motion_s),nxTime(op.fixed_s),nxTime(op.duration_s)]){
   const td=document.createElement('td');td.textContent=value;tr.append(td)
  }
  tr.onclick=()=>nxSelect(i);tbody.append(tr);
 }
 $('nxProcessFacts').replaceChildren(...[
  `Current modeled: ${nxTime(nxProcessStudy?.baseline_modeled_s)}`,
  `Selected: ${nxTime(timing.modeled_total_s)}`,
  `${timing.unique_tools.length} tools · ${timing.tool_changes} changes`
 ].map(t=>{const e=document.createElement('span');e.textContent=t;return e}));
 $('nxExportProcessCSV').disabled=false;
}
async function nxCompareProcesses(){
 try{
  if(!camResult||!camResult.smart_cam||nxDirty)throw Error('Generate an up-to-date Smart CAM plan before a process study.');
  const req=smartPayload(),assumptions=nxProcessAssumptions();
  const signature=JSON.stringify([req,assumptions]);const epoch=++nxProcessEpoch;
  nxDock('process');$('nxProcessStatus').textContent='Regenerating each 2.5D tool sequence and recomputing time…';
  const result=await post('/api/v1/cam/compare-processes',{request:req,assumptions});
  if(epoch!==nxProcessEpoch||nxDirty||JSON.stringify([smartPayload(),nxProcessAssumptions()])!==signature)
   throw Error('Setup or time assumptions changed while comparing. Re-run the study.');
  nxProcessStudy=result;nxProcessPreview=null;$('nxProcessDetail').hidden=true;$('nxRestEvidence').hidden=true;
  nxProcessRows(result);$('nxExportProcess').disabled=false;$('nxExportProcessCSV').disabled=true;
  $('nxProcessStatus').textContent=`${result.candidates.filter(c=>c.available).length}/${result.candidates.length} scenarios regenerated. Preview an alternative to see the complete machining sequence and toolpath. None is machine-ready.`;
  $('nxProcessFacts').replaceChildren(...[
   `Current: ${nxTime(result.baseline_modeled_s)}`,
   `Fastest calculated: ${result.candidates.find(c=>c.id===result.fastest_illustrative_id)?.label||'—'}`,
   `Model: ${assumptions.timing_mode.replaceAll('_',' ')}`
  ].map(t=>{const e=document.createElement('span');e.textContent=t;return e}));
  status('camMsg','Process sequences compared using bounded, unverified CAM paths and declared timing assumptions.');
 }catch(e){$('nxProcessStatus').textContent=e.message;status('camMsg',e.message,true)}
}
async function nxPreviewProcess(candidate_id){
 try{
  if(!nxProcessStudy||nxDirty)throw Error('Process study is stale; recompute from a current plan.');
  const req=smartPayload(),assumptions=nxProcessAssumptions();
  const signature=JSON.stringify([req,assumptions]),epoch=nxProcessEpoch;
  const result=await post('/api/v1/cam/process-preview',{request:req,assumptions,candidate_id});
  if(epoch!==nxProcessEpoch||nxDirty||JSON.stringify([smartPayload(),nxProcessAssumptions()])!==signature)
   throw Error('Setup changed during sequence preview. Recompute first.');
  camResult=result;renderCamReport(result);nxDock('process');nxShowProcessOperations(result);
  // Inspector uses the selected process assumptions, not the older fixed-overhead
  // engine estimate; the engine estimate stays available in exported evidence.
  $('camCycle').textContent=nxTime(result.process_study.timing.modeled_total_s);
  $('camOptimizeLabel').textContent='Process timing: '+result.process_study.timing.assumptions.timing_mode.replaceAll('_',' ');
  $('camSaving').textContent='Legacy fixed-overhead estimate: '+nxTime(result.estimated_cycle_s);
  // Staged tools are a comparative expanded program; do not write these choices
  // into the single-operation feature editor or treat them as editable source ops.
  $('nxApply').disabled=true;
  $('nxProcessStatus').textContent=`Previewing ${result.process_study.label}. Full toolpath shown. Source features remain unchanged; Generate restores the original single-program setup.`;
  status('camMsg',`${result.process_study.label}: ${nxTime(result.process_study.timing.modeled_total_s)} · illustrative program only, NOT machine-validated.`);
 }catch(e){$('nxProcessStatus').textContent=e.message;status('camMsg',e.message,true)}
}
$('nxProcessLab').onclick=()=>nxDock('process');
$('nxCompareProcess').onclick=nxCompareProcesses;
$('nxExportProcess').onclick=()=>{
 if(nxProcessStudy&&!nxDirty)download(JSON.stringify(nxProcessStudy,null,2),'forgetwin-process-study-v027.json');
};
$('nxExportProcessCSV').onclick=()=>{
 if(!nxProcessPreview||nxDirty)return;
 const t=nxProcessPreview.process_study.timing;
 const header=['operation','stage','kind','tool_id','tool_name','tool_diameter_mm','feed_mm_min','rpm','source_features','motion_count','distance_mm','ideal_motion_s','stop_go_motion_s','tool_change_s','fixed_s','modeled_duration_s'];
 const lines=[header.join(',')];
 for(const op of t.operations)lines.push(header.map(k=>nxCSVCell(k==='modeled_duration_s'?op.duration_s:k==='source_features'?op.source_features.join(';'):op[k])).join(','));
 download(lines.join('\r\n')+'\r\n','forgetwin-unverified-tool-setup-v027.csv','text/csv');
};
const nx026OldSelect=nxSelect;
nxSelect=function(index){nx026OldSelect(index);if(camResult?.process_study){
 $('nxApply').disabled=true;
 $('nxSelectedInfo').textContent='Process-study toolpath is an expanded, unverified comparison. To edit source features, regenerate the original Smart CAM setup first.';
}};
const nx026OriginalApply=$('nxApply').onclick;
$('nxApply').onclick=()=>{
 if(camResult?.process_study){status('camMsg','Regenerate original Smart CAM before editing a process-study preview.',true);return}
 nx026OriginalApply();
};

// v0.32 review-only CAM -> Robot handoff, never executes NC or robot code.
$('nxToRobot').onclick=()=>{
 try{
  if(!camResult||nxDirty)throw Error('Generate the latest 2.5D CAM plan before handoff.');
  if(camResult.surface_study_3d)throw Error('This handoff only supports the reviewed 2.5D CAM engine, not unrestricted 3D surface paths.');
  const job=camResult.suggested_job||JSON.parse($('camJob').value);
  const envelope={cam_job:job,cad_source:Boolean(camResult.cad_source),cad_sha256:camResult.cad_sha256||null};
  sessionStorage.setItem('forgetwin_cam_robot_handoff_v032',JSON.stringify(envelope));
  window.location.href='/robot-manufacturing';
 }catch(error){status('camMsg',error.message,true)}
};
