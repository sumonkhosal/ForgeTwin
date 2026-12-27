'use strict';
/* ForgeTwin Studio additions: locally authored, no third-party JS or network dependencies. */
Object.assign(ui, {scenarioCatalog:null, scenarioPreset:'balanced', scenarioDraft:null,
  study:null, trend:null, trendRun:null, chartMetric:'delivered', traceId:'W00001', trace:null,
  eventQuery:'', analysisPending:false});

function availableConfig(){
  const options=ui.scenarioCatalog?.presets||[];
  return options.find(p=>p.id===ui.scenarioPreset)?.configuration||ui.state?.scenario||{};
}
function parameterLabel(key){return key.replaceAll('_',' ').replace(/\b\w/g,ch=>ch.toUpperCase()).replace(' S',' (s)');}
function scenarioStudioHTML(){
  const presets=ui.scenarioCatalog?.presets||[];
  if(!presets.length)return '<div class="subpanel">Scenario presets loading…</div>';
  const cfg=ui.scenarioDraft||availableConfig(), specs=ui.scenarioCatalog.parameters;
  const keys=['arrival_every_s','cnc_process_s','agv_trip_s','input_capacity','output_capacity','load_s','unload_s'];
  return `<div class="studio-panel"><div class="studio-heading"><div><span class="kicker">SCENARIO STUDIO / VIRTUAL PARAMETERS</span><h3>Design a production experiment</h3><p>Choose a baseline or customize individual durations and capacities. Applying creates a new, paused run; all previous history is retained.</p></div><span class="workspace-badge">PARAMETERIZED MODEL</span></div>
    <div class="form-grid"><div class="form-field span-two"><label for="scenarioPreset">Reference configuration</label><select id="scenarioPreset">${presets.map(p=>`<option value="${escapeHtml(p.id)}" ${ui.scenarioPreset===p.id?'selected':''}>${escapeHtml(p.name)} — ${escapeHtml(p.description)}</option>`).join('')}</select></div>
    ${keys.map(key=>`<div class="form-field"><label for="param-${key}">${escapeHtml(parameterLabel(key))}</label><input id="param-${key}" data-param="${key}" type="number" min="${specs[key].min}" max="${specs[key].max}" step="1" value="${Number(cfg[key]??1)}"><small>${key.endsWith('_s')?'Virtual seconds':'Parts / places'}</small></div>`).join('')}</div>
    <div class="studio-actions"><button class="btn primary" id="applyScenario">Create new scenario run</button><button class="btn" id="runStudy">Evaluate five design variants</button><span class="small-note">Tests are simulation-only, not calibrated production forecasts.</span></div>
    ${studyHTML()}</div>`;
}
function studyHTML(){
  if(!ui.study)return '';
  const rows=ui.study.results;
  const max=Math.max(1,...rows.map(r=>r.delivered));
  return `<div class="scenario-results"><div class="kicker">WHAT-IF STUDY · ${ui.study.horizon_s} VIRTUAL SECONDS</div>
    ${rows.map(r=>`<div class="study-row"><div><strong>${escapeHtml(r.name)}</strong><small>${r.delivered} delivered · ${r.wip} WIP · CNC ${r.cnc_utilization_pct}% busy</small></div><div class="study-meter"><span style="width:${Math.max(0,r.delivered/max*100)}%"></span></div><b>${r.delta_delivered_vs_first>0?'+':''}${r.delta_delivered_vs_first}</b></div>`).join('')}
    <p class="small-note">Bars show delivered parts; figures at right are differences against the first/current configuration. All variants are deterministic synthetic scenarios.</p></div>`;
}
function attachScenarioStudio(){
  const selector=$('#scenarioPreset');if(!selector)return;
  selector.addEventListener('change',event=>{ui.scenarioPreset=event.target.value;ui.scenarioDraft={...availableConfig()};renderMode();});
  $$('#modeContent [data-param]').forEach(el=>el.addEventListener('input',()=>{
    ui.scenarioDraft={...availableConfig(),...(ui.scenarioDraft||{}),[el.dataset.param]:Number(el.value)};
  }));
  $('#applyScenario')?.addEventListener('click',async()=>{
    try{
      const overrides=ui.scenarioDraft||availableConfig();
      await api('/api/v1/scenarios/apply',{method:'POST',body:JSON.stringify({preset:ui.scenarioPreset,overrides})});
      ui.trace=null;ui.replayRun=null;ui.trendRun=null;ui.study=null;
      await refresh();toast('New isolated scenario created. Simulation paused.');
    }catch(err){toast('Scenario rejected: '+err.message);}
  });
  $('#runStudy')?.addEventListener('click',async()=>{
    try{ui.study=await api('/api/v1/scenarios/study',{method:'POST',body:JSON.stringify({horizon_s:600,overrides:ui.scenarioDraft||availableConfig()})});renderMode();toast('Five independent synthetic scenarios evaluated with your draft as baseline.');}
    catch(err){toast(err.message);}
  });
}
function traceStudioHTML(){
  const t=ui.trace;
  return `<div class="trace-studio"><div class="studio-heading"><div><span class="kicker">PART GENEALOGY / PRODUCTION TRACE</span><h3>Follow a virtual workpiece</h3><p>Reconstruct its path using committed, source-tagged events.</p></div><span class="workspace-badge">AUDITABLE HISTORY</span></div>
  <div class="field-row"><label for="partSearch" class="muted">Part ID</label><input id="partSearch" value="${escapeHtml(ui.traceId)}" placeholder="W00001" maxlength="6"/><button class="btn primary" id="tracePart">Find part</button></div>
  ${t?`<div class="trace-results">${t.events.length?t.events.map(e=>`<div class="trace-step"><span class="trace-node"></span><div><strong>${escapeHtml(e.event_type.replaceAll('_',' '))}</strong><small>${escapeHtml(e.asset_id)}</small></div><span>T+${e.virtual_time_s}s</span></div>`).join(''):'<p class="small-note">No matching part events in the current run.</p>'}</div>`:'<p class="small-note">Enter a workpiece identifier such as W00001. Production history remains local to your computer.</p>'}</div>`;
}
function attachTraceStudio(){
  const field=$('#partSearch');if(!field)return;
  field.addEventListener('input',()=>{ui.traceId=field.value.toUpperCase().trim();});
  const search=async()=>{
    try{ui.traceId=field.value.toUpperCase().trim();ui.trace=await api('/api/v1/trace/part?part_id='+encodeURIComponent(ui.traceId));renderMode();}
    catch(err){toast('Trace search: '+err.message);}
  };
  $('#tracePart')?.addEventListener('click',search);
  field.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();search();}});
}
const CHARTS={
  delivered:['Cumulative completed parts','delivered','#51d7be','parts'],
  throughput:['Average throughput','throughput','#70bafe','parts/h'],
  wip:['Work in progress','wip','#edbb73','parts'],
  cnc_utilization_pct:['CNC utilization to date','cnc_utilization_pct','#ba97fa','%']
};
function lineChartSVG(points){
  const def=CHARTS[ui.chartMetric]||CHARTS.delivered;
  const width=820,height=226, l=46,r=16,t=16,b=30;
  if(!points?.length)return '<div class="empty-chart">Historical samples appear as the simulated clock advances.</div>';
  const values=points.map(x=>Number(x[def[1]]||0));
  const maxVal=Math.max(1,...values)*1.15;
  const duration=Math.max(1,points[points.length-1].t);
  const X=x=>l+(x/duration)*(width-l-r);
  const Y=y=>height-b-y/maxVal*(height-b-t);
  const coords=points.map((row,i)=>[X(row.t),Y(values[i])]);
  const path=coords.map(([x,y],i)=>(i?'L':'M')+x.toFixed(2)+','+y.toFixed(2)).join(' ');
  const area=path+` L${X(points[points.length-1].t).toFixed(2)},${height-b} L${X(points[0].t).toFixed(2)},${height-b} Z`;
  const grid=[0,.25,.5,.75,1].map(fr=>{
    const y=Y(maxVal*fr);
    return `<line x1="${l}" y1="${y}" x2="${width-r}" y2="${y}" stroke="#34435a" stroke-opacity=".52" stroke-dasharray="3 6"/><text x="${l-9}" y="${y+4}" text-anchor="end" fill="#8196b1" font-size="11">${number(maxVal*fr)}</text>`;
  }).join('');
  const times=[0,.25,.5,.75,1].map(f=>`<text x="${X(duration*f)}" y="${height-7}" text-anchor="middle" fill="#8196b1" font-size="11">${Math.round(duration*f)}s</text>`).join('');
  return `<svg class="trend-svg" role="img" aria-label="${escapeHtml(def[0])} historical chart" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet"><defs><linearGradient id="trendFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${def[2]}" stop-opacity=".33"/><stop offset="1" stop-color="${def[2]}" stop-opacity=".01"/></linearGradient></defs>
    ${grid}<path d="${area}" fill="url(#trendFill)"/><path d="${path}" fill="none" stroke="${def[2]}" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/>${times}</svg>`;
}
function renderAnalytics(){
  const box=$('#analyticsPanel');if(!box||!ui.state)return;
  const points=ui.trend?.run_id===ui.state.run_id?ui.trend.points:[];
  const metric=CHARTS[ui.chartMetric]||CHARTS.delivered;
  const last=points?.[points.length-1];
  box.innerHTML=`<div class="panel insight-main"><div class="card-header"><div><span class="kicker">OPERATIONS / HISTORICAL ANALYTICS</span><h2>Production performance</h2><p>Committed virtual-time checkpoints · no inferred measurements</p></div><span class="workspace-badge">SIMULATED DATA</span></div>
    <div class="chart-controls">${Object.entries(CHARTS).map(([id,meta])=>`<button class="chart-tab ${ui.chartMetric===id?'selected':''}" data-chart="${id}">${escapeHtml(meta[0])}</button>`).join('')}</div>
    <div class="chart-shell">${lineChartSVG(points)}</div>
    <div class="chart-foot"><span>${escapeHtml(metric[0])}</span><strong>${last?number(last[metric[1]])+' '+metric[3]:'—'}</strong><span>Run: ${escapeHtml(ui.state.run_id)} · Last ${ui.trend?.total_duration_s||0} s</span></div></div>
    <div class="panel insights-aside"><div class="card-header"><div><span class="kicker">OPERATIONS / RECONCILIATION</span><h2>Data integrity</h2><p>Live safeguards for the demonstration cell</p></div></div>
    <div class="integrity-score"><span class="integrity-ring">✓</span><div><strong>${ui.state.metrics.created-ui.state.metrics.delivered===ui.state.metrics.work_in_progress?'Inventory reconciled':'INVESTIGATE'}</strong><p>Workpieces accounted for within the simulated plant</p></div></div>
    <div class="insight-stat"><span>Recorded events</span><strong>${number(ui.state.event_count)}</strong></div>
    <div class="insight-stat"><span>Active injected faults</span><strong class="${Object.values(ui.state.faults).some(Boolean)?'result-fail':''}">${Object.values(ui.state.faults).filter(Boolean).length}</strong></div>
    <div class="insight-stat"><span>Physical output channels</span><strong class="result-pass">0 / DISABLED</strong></div>
    <div class="insight-stat"><span>Engineering model</span><strong>Conceptual</strong></div><div class="report-action"><button class="btn" id="exportReport">↓ Export run evidence (JSON)</button></div>
    <p class="insight-disclaimer">Missing production schedule and quality measurements mean qualified OEE and real-world predictive maintenance are unavailable.</p></div>`;
  $$('[data-chart]').forEach(b=>b.addEventListener('click',()=>{ui.chartMetric=b.dataset.chart;renderAnalytics();}));
  $('#exportReport')?.addEventListener('click',exportRunReport);
}
async function fetchStudioTrends(){
  if(!ui.state || ui.analysisPending)return;
  if(ui.trendRun===ui.state.run_id && ui.trend?.total_duration_s===ui.state.virtual_time_s)return;
  ui.analysisPending=true;
  try{ui.trend=await api('/api/v1/analytics/trends?max_points=160');ui.trendRun=ui.trend.run_id;}
  catch(err){console.warn('Trend loading failed',err);}
  finally{ui.analysisPending=false;renderAnalytics();}
}
async function studioBoot(){
  try{ui.scenarioCatalog=await api('/api/v1/scenarios');ui.scenarioDraft={...availableConfig()};}
  catch(err){console.warn('Scenario presets unavailable',err);}
  const search=$('#eventSearch');
  search?.addEventListener('input',()=>{ui.eventQuery=search.value.trim().toLowerCase();updateEventPanel();});
}

async function exportRunReport(){
  try{
    const content=await api('/api/v1/report/run');
    const blob=new Blob([JSON.stringify(content,null,2)],{type:'application/json'});
    const url=URL.createObjectURL(blob), link=document.createElement('a');
    link.href=url;link.download='forgetwin-'+content.run_id+'-report.json';
    link.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
    toast('Synthetic run evidence report exported.');
  }catch(err){toast(err.message);}
}
