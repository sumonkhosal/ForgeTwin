'use strict';
/* Shared presentation only. Existing button actions are used, never machine APIs. */
(()=>{
  const path=document.body.dataset.ftPage||'';
  const shortcuts={
    manufacturing:{Space:'nxPlayback',f:'nxFit','1':'nxIso','2':'nxTop'},
    'robot-workcell':{Space:'playBtn',f:'fitBtn','1':'homeBtn','2':'topBtn'},
    'robot-validation':{Space:'btnPlayBottom',f:'btnFit'},
    world3d:{Space:'playPause',f:'homeView'},
    automotive:{Space:'playBottom',f:'frameAll','2':'topView'},
    fries:{Space:'play',f:'home'},
    'analytics-studio':{f:'fitCanvas'}
  }[path]||{};
  const visible=e=>e&&!e.disabled&&e.getClientRects().length>0;
  for(const [key,id] of Object.entries(shortcuts)){
    const e=document.getElementById(id);if(!e)continue;
    const label=e.title||e.getAttribute('aria-label')||e.textContent.trim();
    e.title=label+' ('+key.toUpperCase()+')';
  }
  document.addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.target.closest('input,textarea,select,button,a,[contenteditable], [role=button]'))return;
    const id=shortcuts[e.code==='Space'?'Space':e.key.toLowerCase()];
    const button=id&&document.getElementById(id);if(!visible(button))return;
    e.preventDefault();button.click();
  });
  // Numeric-only cell values receive a stable monospace face. Identifiers and mixed labels are untouched.
  const numeric=/^[+−-]?(?:(?:\d{1,3}(?:[, ]\d{3})+)|\d+)(?:[.,]\d+)?(?:\s*(?:%|s|ms|min|h|mm|m|mm\/s|mm\/min|rpm|kWh|kW|EUR|€|°))?$/i;
  const mark=(cell)=>cell.classList.toggle('ft-numeric',numeric.test(cell.textContent.trim()));
  document.querySelectorAll('td').forEach(mark);
  const pending=new Set();let scheduled=false;
  const collect=(node)=>{if(node.nodeType===1){if(node.tagName==='TD')pending.add(node);node.querySelectorAll('td').forEach(e=>pending.add(e));const cell=node.closest('td');if(cell)pending.add(cell)}else if(node.parentElement){const cell=node.parentElement.closest('td');if(cell)pending.add(cell)}};
  new MutationObserver(records=>{for(const r of records){if(r.type==='characterData')collect(r.target);else {if(r.target.nodeType===1&&r.target.closest('td'))pending.add(r.target.closest('td'));for(const n of r.addedNodes)collect(n)}}if(pending.size&&!scheduled){scheduled=true;requestAnimationFrame(()=>{scheduled=false;for(const c of pending)if(c.isConnected)mark(c);pending.clear()})}}).observe(document.body,{childList:true,characterData:true,subtree:true});
})();
