'use strict';
/* ForgeTwin Studio 0.3 — premium offline engineering workspaces.
 * No remote assets, libraries, user tracking, vendor CAD or physical device commands.
 */
Object.assign(ui, {
  templates:[], layout:null, layoutDraft:null, layoutDirty:false, layoutDragging:false,
  layoutSelected:'hall1/conveyor/infeed', runNotes:[], notesRun:null,
  savedCompare:null, commandOpen:false, proReady:false
});

const proBaseRenderMode = renderMode;
function proPost(path,payload){return api(path,{method:'POST',body:JSON.stringify(payload)});}
function proDownload(data,filename,mime){
  const blob=new Blob([data],{type:mime}), url=URL.createObjectURL(blob), link=document.createElement('a');
  link.href=url;link.download=filename;document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1500);
}
async function loadProfessionalData(){
  try{
    const [library,layout]=await Promise.all([api('/api/v1/scenarios/library'),api('/api/v1/layout')]);
    ui.templates=library.templates;ui.layout=layout;
    if(!ui.layoutDirty)ui.layoutDraft=structuredClone(layout.positions);
    ui.proReady=true;
    if(ui.state){await fetchNotes();renderMode();}
  }catch(err){console.warn('Professional workspace initialization:',err);}
}
async function fetchNotes(runId){
  const rid=runId||ui.state?.run_id;
  if(!rid)return;
  try{const result=await api('/api/v1/notes?run_id='+encodeURIComponent(rid));ui.runNotes=result.notes;ui.notesRun=rid;}
  catch(err){console.warn('Notes:',err);}
}
function templateHTML(){
  return `<div class="pro-section"><div class="pro-heading"><div><span class="kicker">PROJECT LIBRARY · PERSISTENT PRESETS</span><h3>Saved scenario configurations</h3><p>Capture and reuse parameter sets without losing recorded runs.</p></div><span class="workspace-badge">LOCAL DATABASE</span></div>
    <div class="pro-inline-fields"><label class="form-field"><span>Configuration name</span><input id="templateName" maxlength="60" placeholder="e.g. High demand · Line A"></label>
      <label class="form-field"><span>Purpose / notes</span><input id="templateDesc" maxlength="240" placeholder="Optional engineering rationale"></label>
      <button class="btn primary" id="saveTemplate">Save configuration</button></div>
    <div class="pro-template-list">${ui.templates.length?ui.templates.map(t=>`<div class="pro-template"><div><strong>${escapeHtml(t.name)}</strong><p>${escapeHtml(t.description||'No description')} · ${Object.values(t.configuration).length} parameters</p></div><div class="pro-template-actions"><button class="btn" data-template-load="${escapeHtml(t.template_id)}">Load draft</button><button class="btn icon-quiet" data-template-delete="${escapeHtml(t.template_id)}" aria-label="Delete ${escapeHtml(t.name)}">×</button></div></div>`).join(''):'<div class="empty-pro-state">No saved configurations yet. Save your current scenario draft to build a reusable engineering library.</div>'}</div></div>`;
}
function attachTemplates(){
  $('#saveTemplate')?.addEventListener('click',async()=>{
    const name=$('#templateName').value.trim(),description=$('#templateDesc').value.trim();
    try{await proPost('/api/v1/scenarios/library/save',{name,description,configuration:ui.scenarioDraft||availableConfig()});
      ui.templates=(await api('/api/v1/scenarios/library')).templates;renderMode();toast('Configuration saved in local library.');}
    catch(err){toast('Save failed: '+err.message);}
  });
  $$('[data-template-load]').forEach(btn=>btn.addEventListener('click',()=>{
    const template=ui.templates.find(t=>t.template_id===btn.dataset.templateLoad);
    if(!template)return;ui.scenarioPreset='balanced';ui.scenarioDraft={...template.configuration};ui.study=null;
    renderMode();toast('Saved configuration loaded into unsaved draft; create a run to apply.');
  }));
  $$('[data-template-delete]').forEach(btn=>btn.addEventListener('click',async()=>{
    if(!confirm('Permanently delete this saved configuration? Recorded production runs will be retained.'))return;
    try{await proPost('/api/v1/scenarios/library/delete',{template_id:btn.dataset.templateDelete});
      ui.templates=(await api('/api/v1/scenarios/library')).templates;renderMode();toast('Configuration deleted.');}
    catch(err){toast(err.message);}
  }));
}
function notesHTML(){
  const rid=ui.mode==='hybrid'?(ui.replayRun||ui.state?.run_id):ui.state?.run_id;
  const loaded=ui.notesRun===rid;
  const notes=loaded?ui.runNotes:[];
  return `<div class="pro-section"><div class="pro-heading"><div><span class="kicker">ENGINEERING JOURNAL / RUN EVIDENCE</span><h3>Run annotations</h3><p>Timestamped observations attached to the selected synthetic run.</p></div><span class="workspace-badge">${notes.length} NOTES</span></div>
    <div class="note-entry"><select id="noteSeverity" aria-label="Note severity"><option value="info">Observation</option><option value="warning">Investigate</option><option value="critical">Critical finding</option></select><input id="noteText" maxlength="400" placeholder="Record an engineering observation…" aria-label="Run note"><button class="btn primary" id="saveNote">Add note</button></div>
    <div class="notes-list">${notes.length?notes.map(n=>`<div class="note-row"><span class="note-severity ${escapeHtml(n.severity)}">${escapeHtml(n.severity)}</span><div><p>${escapeHtml(n.note)}</p><small>T+${n.at_s}s · ${escapeHtml(n.run_id)}</small></div><button class="btn icon-quiet" data-note-delete="${escapeHtml(n.note_id)}" aria-label="Delete annotation">×</button></div>`).join(''):'<div class="empty-pro-state">No annotations for this run. Add a note to capture a test observation.</div>'}</div>
    <div class="studio-actions"><button class="btn" id="downloadEvidence">↓ Download SHA-256 evidence ZIP</button><span class="small-note">Contains synthetic run data and SHA-256 file digests; not a digitally signed report.</span></div></div>`;
}
function attachNotes(){
  const rid=ui.mode==='hybrid'?(ui.replayRun||ui.state.run_id):ui.state.run_id;
  $('#saveNote')?.addEventListener('click',async()=>{
    try{await proPost('/api/v1/notes/add',{run_id:rid,severity:$('#noteSeverity').value,note:$('#noteText').value});
      await fetchNotes(rid);renderMode();toast('Timestamped note recorded.');}
    catch(err){toast(err.message);}
  });
  $$('[data-note-delete]').forEach(el=>el.addEventListener('click',async()=>{
    try{await proPost('/api/v1/notes/delete',{run_id:rid,note_id:el.dataset.noteDelete});
      await fetchNotes(rid);renderMode();toast('Note deleted.');}
    catch(err){toast(err.message);}
  }));
  $('#downloadEvidence')?.addEventListener('click',async()=>{
    try{
      const headers=ui.token?{Authorization:'Bearer '+ui.token}:{};
      const response=await fetch('/api/v1/evidence.zip?run_id='+encodeURIComponent(rid),{headers,cache:'no-store'});
      if(!response.ok){const error=await response.json();throw new Error(error.error||'Evidence export failed');}
      proDownload(await response.blob(),'forgetwin-'+rid+'-evidence.zip','application/zip');toast('Evidence bundle downloaded.');
    }catch(err){toast(err.message);}
  });
}
function compareRunsHTML(){
  const runs=ui.runs||[];
  const select=id=>`<select id="${id}" aria-label="${id}">${runs.map((r,i)=>`<option value="${escapeHtml(r.run_id)}" ${id==='compareRunB'&&i===1?'selected':''}>${escapeHtml(r.run_id)} · ${r.duration_s}s</option>`).join('')}</select>`;
  const result=ui.savedCompare;
  return `<div class="pro-section"><div class="pro-heading"><div><span class="kicker">REPEATABLE ENGINEERING EVIDENCE</span><h3>Recorded-run comparison</h3><p>Compare two stored scenarios with explicit observation horizons.</p></div><span class="workspace-badge">SIMULATION ONLY</span></div>
    ${runs.length<2?'<div class="empty-pro-state">Create at least two independent scenario runs to compare recorded results.</div>':`<div class="compare-selector">${select('compareRunA')}${select('compareRunB')}<button class="btn primary" id="compareSaved">Compare recorded runs</button></div>`}
    ${result?`<div class="saved-compare-results">${result.runs.map(r=>`<div class="compare-tile"><span>RUN / ${escapeHtml(r.run_id.replace('pilot-',''))}</span><strong>${number(r.metrics.delivered)}</strong><small>Parts completed · ${number(r.metrics.throughput_per_hour)} parts/h</small><div><span>Horizon</span><b>${r.duration_s}s</b></div><div><span>WIP</span><b>${r.metrics.work_in_progress}</b></div><div><span>Delta vs baseline</span><b>${r.delta_delivered_vs_first>=0?'+':''}${r.delta_delivered_vs_first}</b></div></div>`).join('')}</div><p class="small-note ${!result.comparable_horizons?'result-fail':''}">${result.comparable_horizons?'Run horizons match. Check scenario differences and active faults before interpreting deltas.':'Warning: compared runs have different horizons. Their performance values are not directly equivalent.'}</p>`:''}</div>`;
}
function attachRunCompare(){
  $('#compareSaved')?.addEventListener('click',async()=>{
    const a=$('#compareRunA').value,b=$('#compareRunB').value;
    try{ui.savedCompare=await api('/api/v1/runs/compare?ids='+encodeURIComponent(a+','+b));renderMode();}
    catch(err){toast(err.message);}
  });
}

function layoutSvg(){
  if(!ui.layoutDraft||!ui.metadata)return '';
  const assets=getAssets();const cx=x=>42+x*58,cy=y=>36+y*55;
  let grid='';for(let i=0;i<=14;i++)grid+=`<line x1="${cx(i)}" x2="${cx(i)}" y1="36" y2="641" stroke="#223b53" stroke-opacity=".75"/>`;
  for(let i=0;i<=11;i++)grid+=`<line x1="42" x2="854" y1="${cy(i)}" y2="${cy(i)}" stroke="#223b53" stroke-opacity=".75"/>`;
  return `<svg id="layoutSvg" class="layout-svg" viewBox="0 0 900 700" role="application" aria-label="Editable two dimensional production hall asset layout">
    <rect x="0" y="0" width="900" height="700" rx="18" fill="#0a1929"/>
    <rect x="42" y="36" width="812" height="605" fill="#11263b" stroke="#476780" stroke-width="2"/>
    ${grid}<text x="42" y="22" class="svg-caption">HALL 01 / FLOOR PLAN · 14 × 11 m · GRID = 1 m</text>
    ${assets.map(a=>{const pos=ui.layoutDraft[a.asset_id], w=a.size[0]*58,h=a.size[1]*55,sel=a.asset_id===ui.layoutSelected;
      return `<g class="layout-asset ${sel?'active':''}" tabindex="0" role="button" aria-label="Move ${escapeHtml(a.name)}" data-layout-asset="${escapeHtml(a.asset_id)}" transform="translate(${cx(pos[0])} ${cy(pos[1])})">
      <rect x="${-w/2}" y="${-h/2}" width="${w}" height="${h}" rx="7" fill="${a.color}" fill-opacity=".23" stroke="${sel?'#d6f5ff':a.color}" stroke-width="${sel?3:2}"/>
      <text x="0" y="-3" text-anchor="middle" class="svg-asset-label">${escapeHtml(a.name)}</text><text x="0" y="13" text-anchor="middle" class="svg-asset-meta">${escapeHtml(a.type)}</text></g>`;}).join('')}
    <text x="43" y="669" class="svg-footnote">Conceptual drawing: asset footprints only · No traffic, safety or robot swept-volume certification</text>
  </svg>`;
}
function clientLayoutConflicts(){
  if(!ui.layoutDraft)return ['Layout not loaded'];
  const assets=getAssets(),errors=[];
  for(let i=0;i<assets.length;i++){
    const a=assets[i],p=ui.layoutDraft[a.asset_id];
    if(p[0]<a.size[0]/2||p[0]>14-a.size[0]/2||p[1]<a.size[1]/2||p[1]>11-a.size[1]/2)errors.push(a.name+' crosses hall boundary');
    for(const b of assets.slice(i+1)){
      const q=ui.layoutDraft[b.asset_id];
      if(Math.abs(p[0]-q[0])<(a.size[0]+b.size[0])/2+.1&&Math.abs(p[1]-q[1])<(a.size[1]+b.size[1])/2+.1)errors.push(a.name+' overlaps '+b.name);
    }
  }
  return errors;
}
function layoutHTML(){
  if(!ui.layoutDraft||!ui.metadata)return '<div class="mode-panel">Loading saved facility drawing…</div>';
  const selected=getAssets().find(a=>a.asset_id===ui.layoutSelected)||getAssets()[0];
  const p=ui.layoutDraft[selected.asset_id], errors=clientLayoutConflicts();
  return `<div class="mode-panel layout-mode-panel"><div class="mode-heading"><div><h2>Facility layout workbench</h2><p>Drag equipment footprints on the 2D floor plan. Save to update the projected 3D display; processing logic remains unchanged.</p></div><span class="workspace-badge">DRAWING ONLY · VERSION ${ui.layout?.revision||0}</span></div>
    <div class="layout-toolbar"><span class="layout-change-count" id="layoutDirty">${ui.layoutDirty?'● UNSAVED CHANGES':'✓ SAVED LAYOUT'}</span><button class="btn primary" id="layoutSave" ${errors.length?'disabled':''}>Save layout</button><button class="btn" id="layoutDiscard">Discard changes</button><button class="btn" id="layoutDefaults">Restore defaults</button></div>
    <div class="layout-grid"><div class="layout-canvas-shell">${layoutSvg()}</div><aside class="layout-inspector"><span class="kicker">SELECTED EQUIPMENT</span><h3 id="layoutAssetName">${escapeHtml(selected.name)}</h3><p>${escapeHtml(selected.asset_id)}</p>
    <div class="layout-dimension"><label>X coordinate</label><strong id="layoutX">${p[0].toFixed(2)} m</strong></div><div class="layout-dimension"><label>Y coordinate</label><strong id="layoutY">${p[1].toFixed(2)} m</strong></div><div class="layout-dimension"><label>Footprint</label><strong>${selected.size[0]} × ${selected.size[1]} m</strong></div>
    <p class="small-note">Click an asset, drag it to move. Snap: 0.25 m. Select an asset and use arrow keys for 0.25 m nudges.</p><div id="layoutValidation" class="layout-validation ${errors.length?'invalid':'valid'}">${errors.length?errors.map(escapeHtml).join(' · '):'✓ No footprint overlap or hall-boundary violations'}</div>
    </aside></div><p class="small-note">This visualization is an original schematic. It does not solve conveyor connectivity, vehicle routes, safety clearances, sensor sightlines, machine process constraints or real CAD collision volumes.</p></div>`;
}
function layoutSelect(id){
  if(!ui.layoutDraft||!ui.layoutDraft[id])return;
  ui.layoutSelected=id;
  const selected=getAssets().find(a=>a.asset_id===id),p=ui.layoutDraft[id];
  $$('.layout-asset').forEach(g=>g.classList.toggle('active',g.dataset.layoutAsset===id));
  $('#layoutAssetName').textContent=selected.name;$('#layoutX').textContent=p[0].toFixed(2)+' m';$('#layoutY').textContent=p[1].toFixed(2)+' m';
}
function layoutUpdatePosition(id,x,y){
  const asset=getAssets().find(a=>a.asset_id===id);if(!asset)return;
  const snap=v=>Math.round(v*4)/4;
  const clamp=(v,low,high)=>Math.max(low,Math.min(high,v));
  const p=ui.layoutDraft[id];
  p[0]=snap(clamp(x,asset.size[0]/2,14-asset.size[0]/2));
  p[1]=snap(clamp(y,asset.size[1]/2,11-asset.size[1]/2));
  // Snapping can move a half-width on the boundary; clamp a second time.
  p[0]=Math.round(clamp(p[0],asset.size[0]/2,14-asset.size[0]/2)*1000)/1000;
  p[1]=Math.round(clamp(p[1],asset.size[1]/2,11-asset.size[1]/2)*1000)/1000;
  const group=[...$$('.layout-asset')].find(e=>e.dataset.layoutAsset===id);
  if(group)group.setAttribute('transform',`translate(${42+p[0]*58} ${36+p[1]*55})`);
  ui.layoutDirty=true;layoutSelect(id);
  $('#layoutDirty').textContent='● UNSAVED CHANGES';
  const errors=clientLayoutConflicts(),el=$('#layoutValidation');
  el.textContent=errors.length?errors.join(' · '):'✓ No footprint overlap or hall-boundary violations';
  el.className='layout-validation '+(errors.length?'invalid':'valid');$('#layoutSave').disabled=Boolean(errors.length);
}
function attachLayout(){
  const svg=$('#layoutSvg');if(!svg)return;
  let drag=null;
  const svgCoord=event=>{let p=svg.createSVGPoint();p.x=event.clientX;p.y=event.clientY;return p.matrixTransform(svg.getScreenCTM().inverse());};
  const dragEnd=()=>{drag=null;ui.layoutDragging=false;};
  svg.querySelectorAll('[data-layout-asset]').forEach(g=>{
    g.addEventListener('pointerdown',event=>{
      ui.layoutSelected=g.dataset.layoutAsset;layoutSelect(ui.layoutSelected);
      drag={id:g.dataset.layoutAsset,pointerId:event.pointerId};ui.layoutDragging=true;svg.setPointerCapture(event.pointerId);event.preventDefault();
    });
    g.addEventListener('keydown',event=>{
      const axes={ArrowLeft:[-.25,0],ArrowRight:[.25,0],ArrowUp:[0,-.25],ArrowDown:[0,.25]};
      if(!axes[event.key])return;event.preventDefault();layoutSelect(g.dataset.layoutAsset);
      const p=ui.layoutDraft[g.dataset.layoutAsset],delta=axes[event.key];layoutUpdatePosition(g.dataset.layoutAsset,p[0]+delta[0],p[1]+delta[1]);
    });
    g.addEventListener('click',()=>layoutSelect(g.dataset.layoutAsset));
  });
  svg.addEventListener('pointermove',event=>{
    if(!drag)return;const p=svgCoord(event);layoutUpdatePosition(drag.id,(p.x-42)/58,(p.y-36)/55);
  });
  svg.addEventListener('pointerup',dragEnd);svg.addEventListener('pointercancel',dragEnd);svg.addEventListener('lostpointercapture',dragEnd);
  $('#layoutSave').addEventListener('click',async()=>{
    try{if(clientLayoutConflicts().length)throw new Error('Resolve footprint conflicts before saving');
      ui.layout=await proPost('/api/v1/layout/save',{positions:ui.layoutDraft,expected_revision:ui.layout.revision});
      ui.layoutDraft=structuredClone(ui.layout.positions);ui.layoutDirty=false;ui.metadata=await api('/api/v1/metadata');
      updateAssetPanel();paintScene();renderMode();toast('Facility drawing saved. Projected 3D positions updated.');
    }catch(err){toast('Layout save rejected: '+err.message);}
  });
  $('#layoutDiscard').addEventListener('click',()=>{ui.layoutDraft=structuredClone(ui.layout.positions);ui.layoutDirty=false;renderMode();});
  $('#layoutDefaults').addEventListener('click',async()=>{
    if(!confirm('Restore the original generic layout? This creates a new layout revision.'))return;
    try{ui.layout=await proPost('/api/v1/layout/reset',{expected_revision:ui.layout.revision});
      ui.layoutDraft=structuredClone(ui.layout.positions);ui.layoutDirty=false;
      ui.metadata=await api('/api/v1/metadata');paintScene();renderMode();toast('Generic layout restored.');}
    catch(err){toast(err.message);}
  });
}
function renderModePremium(){
  document.body.dataset.workspace=ui.mode;
  if(ui.mode==='layout'){
    if(ui.layoutDragging)return;
    $('#modeContent').innerHTML=layoutHTML();attachLayout();
    return;
  }
  const active=document.activeElement;
  if(active&&$('#modeContent')?.contains(active)&&['INPUT','TEXTAREA','SELECT'].includes(active.tagName))return;
  proBaseRenderMode();
  const panel=$('#modeContent .mode-panel');if(!panel||!ui.state)return;
  if(ui.mode==='simulation'){
    panel.insertAdjacentHTML('beforeend',templateHTML());attachTemplates();
  }else if(ui.mode==='monitor'){
    panel.insertAdjacentHTML('beforeend',notesHTML());attachNotes();
  }else if(ui.mode==='hybrid'){
    panel.insertAdjacentHTML('beforeend',compareRunsHTML()+notesHTML());attachRunCompare();attachNotes();
  }else if(ui.mode==='commissioning'){
    panel.insertAdjacentHTML('beforeend',`<div class="pro-section"><div class="pro-heading"><div><span class="kicker">CONTROLLER VALIDATION / REPORTING</span><h3>Evidence record</h3><p>Download your latest isolated test results for review. These tests are not safety certification.</p></div><button class="btn" id="exportCommission">↓ Export test results</button></div></div>`);
    $('#exportCommission').addEventListener('click',()=>{
      if(!ui.commission){toast('Run the virtual commissioning suite first.');return;}
      proDownload(JSON.stringify({schema:'forgetwin.virtual-commission.v1',origin:'SIMULATED',safety_certified:false,
        run_id:ui.state.run_id,results:ui.commission},null,2),'forgetwin-controller-tests.json','application/json');
    });
  }
}
renderMode=renderModePremium;

function commandPalette(){
  const existing=$('#commandPalette');if(existing){existing.remove();ui.commandOpen=false;return;}
  const commands=[['monitor','01','Live Monitoring'],['simulation','02','Engineering Simulation'],['hybrid','03','Hybrid Analysis'],['commissioning','04','Virtual Commissioning'],['layout','05','Facility Designer']];
  const overlay=document.createElement('div');overlay.id='commandPalette';overlay.className='command-overlay';
  overlay.innerHTML=`<div class="command-surface" role="dialog" aria-modal="true" aria-label="Command palette"><div class="command-search"><span>⌕</span><input id="commandSearch" placeholder="Jump to a workspace…" autocomplete="off" aria-label="Search commands"><kbd>ESC</kbd></div><div id="commandResults">${commands.map(([id,k,label])=>`<button data-go="${id}"><span class="command-no">${k}</span><strong>${label}</strong><span>↗</span></button>`).join('')}</div><div class="command-footer">ForgeTwin Studio 0.3 · Offline engineering pilot · Physical outputs disabled</div></div>`;
  overlay.addEventListener('click',e=>{if(e.target===overlay)commandPalette();});document.body.append(overlay);ui.commandOpen=true;
  const input=$('#commandSearch');input.focus();
  const filter=()=>{$$('#commandResults button').forEach(button=>button.hidden=!button.textContent.toLowerCase().includes(input.value.trim().toLowerCase()));};
  input.addEventListener('input',filter);
  $$('#commandResults button').forEach(button=>button.addEventListener('click',()=>{selectMode(button.dataset.go);commandPalette();}));
  input.addEventListener('keydown',e=>{if(e.key==='Enter'){const first=$$('#commandResults button').find(b=>!b.hidden);if(first)first.click();}});
}
function wirePremiumUI(){
  $('#commandButton')?.addEventListener('click',commandPalette);
  document.addEventListener('keydown',event=>{
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();commandPalette();}
    else if(event.key==='Escape'&&ui.commandOpen){commandPalette();}
  });
  void loadProfessionalData();
}
window.addEventListener('DOMContentLoaded',wirePremiumUI);
