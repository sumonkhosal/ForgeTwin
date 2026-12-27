'use strict';
/* ForgeTwin v0.50 — unified local navigation. No APIs, machinery controls or external dependencies. */
(() => {
  const GROUPS = [
    {id:'projects', name:'Projects & examples', icon:'▣', items:[
      {path:'/project-builder',name:'Universal Project Builder',icon:'⬡',desc:'Build editable factories and run generic simulation'},
      {path:'/uav-network',name:'Survey UAV network',icon:'▦',desc:'Civilian inspection product and subsystem logistics'},
      {path:'/multiplant',name:'Classic 1600 network',icon:'▦',desc:'Multi-plant manufacturing, logistics and vehicle genealogy'},
      {path:'/home',name:'Project hub',icon:'⌂',desc:'Choose a plant or continue recent work'},
      {path:'/automotive',name:'Automotive assembly',icon:'🚙',desc:'BMW-themed fictional plant with robots and conveyors'},
      {path:'/fries',name:'French-fry factory',icon:'▤',desc:'Food processing and packaging example'}
    ]},
    {id:'factory', name:'Factory & production', icon:'▦', items:[
      {path:'/world3d',name:'3D Factory World',icon:'⬡',desc:'Layout, synchronized motion and factory intelligence'},
      {path:'/production-studio',name:'Production engineering',icon:'⚙',desc:'Production stations, machine setup and process studies'},
      {path:'/workbench',name:'Industrial workbench',icon:'▥',desc:'Unified industrial modules and workflows'},
      {path:'/',name:'Operations dashboard',icon:'◉',desc:'Synthetic monitoring and facility planning'}
    ]},
    {id:'robotics', name:'Robotics', icon:'⌁', items:[
      {path:'/robot-workcell',name:'Robot workcell editor',icon:'⬡',desc:'Workcell, robots, frames, targets and programs'},
      {path:'/robot-validation',name:'Program validation',icon:'✓',desc:'Diagnostics, proxy clearance and simulated motion'},
      {path:'/robot-manufacturing',name:'Robot manufacturing',icon:'⌁',desc:'CAM-to-robot operation study'},
      {path:'/gantry-optimizer',name:'Gantry optimization',icon:'⇄',desc:'Placement and transfer optimization'},
      {path:'/external-axis-studio',name:'External axes',icon:'⊞',desc:'Rail and XYZ gantry coordination'},
      {path:'/robot-studio',name:'Classic robot programmer',icon:'☷',desc:'Earlier 6D MoveJ and MoveL editor'},
      {path:'/robotpaths',name:'Robot path planner',icon:'➝',desc:'Alternative cobot path studies'},
      {path:'/robot-accuracy',name:'Joint accuracy studies',icon:'◎',desc:'Research-backed robot model studies'},
      {path:'/heavy-robots',name:'Heavy robot catalog',icon:'▧',desc:'High-payload reference robots'},
      {path:'/oem-cobots',name:'Cobot CAD library',icon:'⬢',desc:'Manufacturer-source geometry registration'}
    ]},
    {id:'manufacturing', name:'Manufacturing & CAM', icon:'⚒', items:[
      {path:'/manufacturing',name:'CNC / CAM Studio',icon:'⚒',desc:'Toolpaths, strategy comparison and NC studies'},
      {path:'/engineering',name:'Engineering tools',icon:'⛭',desc:'Equipment and mechanical engineering tools'}
    ]},
    {id:'analytics', name:'Analysis', icon:'▤', items:[
      {path:'/analytics-studio',name:'Visual analytics',icon:'▤',desc:'Data processing, model diagnostics and workflows'},
      {path:'/motion-studio',name:'Motion analytics',icon:'⌁',desc:'Time histories and industrial motion analysis'}
    ]}
  ];
  const ALL=GROUPS.flatMap(g=>g.items.map(x=>({...x,group:g.name,groupId:g.id})));
  const ALIASES={'/bmw-factory':'/automotive','/automotive.html':'/automotive','/fries.html':'/fries','/world3d.html':'/world3d','/robot-workcell-v044':'/robot-workcell','/robot-studio-v035':'/robot-validation','/robot-studio-v029':'/robot-studio','/robot-studio-v028':'/robot-studio','/index.html':'/','/workbench.html':'/workbench','/home.html':'/home'};
  for(const item of ALL){const base=item.path.slice(1);if(base)ALIASES['/'+base+'.html']=item.path;}
  const path=ALIASES[location.pathname]||location.pathname;
  const current=ALL.find(x=>x.path===path)||ALL[0];
  const PAGE_IDS={'/project-builder':'project-builder','/uav-network':'uav-network','/multiplant':'multiplant','/':'dashboard','/home':'home','/workbench':'workbench','/automotive':'automotive','/fries':'fries','/world3d':'world3d','/engineering':'engineering','/robot-workcell':'robot-workcell','/robot-validation':'robot-validation','/robot-manufacturing':'robot-manufacturing','/external-axis-studio':'external-axis-studio','/gantry-optimizer':'gantry-optimizer','/robot-studio':'robot-studio','/robotpaths':'robotpaths','/production-studio':'production-studio','/heavy-robots':'heavy-robots','/oem-cobots':'oem-cobots','/robot-accuracy':'robot-accuracy','/manufacturing':'manufacturing','/analytics-studio':'analytics-studio','/motion-studio':'motion-studio'};
  const pageId=PAGE_IDS[path]||'module';
  document.body.dataset.ftPage=pageId;
  const isEmbedded=(()=>{try{return window.self!==window.top||new URLSearchParams(location.search).get('embedded')==='1';}catch(_){return true;}})();
  const LOCAL_RECENT='ft-nav-v050-recent';const LOCAL_PINS='ft-nav-v050-pins';
  const safeRead=(key,fallback)=>{try{const j=JSON.parse(localStorage.getItem(key));return Array.isArray(j)?j:fallback;}catch(_){return fallback;}};
  const safeSave=(key,data)=>{try{localStorage.setItem(key,JSON.stringify(data));}catch(_){}};
  let recent=safeRead(LOCAL_RECENT,[]).filter(p=>ALL.some(i=>i.path===p));
  if(path!=='/home')recent=[path,...recent.filter(p=>p!==path)].slice(0,8);
  safeSave(LOCAL_RECENT,recent);
  let pinned=safeRead(LOCAL_PINS,['/automotive','/fries','/world3d','/robot-workcell','/manufacturing']);
  pinned=pinned.filter(p=>ALL.some(i=>i.path===p));
  window.ForgeTwinNavigation={groups:GROUPS,items:ALL,current:current.path,embedded:isEmbedded,recent:()=>recent.slice(),pinned:()=>pinned.slice()};
  if(isEmbedded){
    document.documentElement.classList.add('ft-embedded');
    document.body.dataset.ftPage=pageId;
    const activateInnerTab=(tab)=>{
      if(!tab)return;
      const btn=document.querySelector(`[data-tab="${tab}"]`);
      if(btn){btn.click();setTimeout(()=>window.dispatchEvent(new Event('resize')),60);}
    };
    const applyHashTab=()=>{const h=(location.hash||'').replace(/^#/,'');if(h)setTimeout(()=>activateInnerTab(h),120);};
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',applyHashTab);else applyHashTab();
    window.addEventListener('hashchange',applyHashTab);
    window.addEventListener('message',(ev)=>{
      if(ev.origin!==location.origin||!ev.data)return;
      if(ev.data.type==='ft-switch-tab')activateInnerTab(ev.data.tab);
    });
    document.addEventListener('click',(e)=>{
      const a=e.target.closest('a[href]');
      if(!a||a.hasAttribute('download')||a.target==='_blank')return;
      const href=a.getAttribute('href')||'';
      if(!href||href.startsWith('#')||href.startsWith('/api/'))return;
      let parsed;
      try{parsed=new URL(a.href,location.href);}catch(_){return;}
      if(parsed.origin!==location.origin)return;
      if(parsed.pathname.startsWith('/api/'))return;
      e.preventDefault();
      window.parent.postMessage({type:'ft-navigate',path:parsed.pathname,hash:parsed.hash},location.origin);
    },true);
    document.addEventListener('keydown',(e)=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault();e.stopImmediatePropagation();
        window.parent.postMessage({type:'ft-open-search'},location.origin);
      }
    },true);
    setTimeout(()=>window.dispatchEvent(new Event('resize')),150);
    return;
  }
  const create=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;};
  const root=create('div','ft50-system');document.body.append(root);
  const rail=create('nav','ft50-rail');rail.setAttribute('aria-label','ForgeTwin primary navigation');root.append(rail);
  const home=create('a','ft50-logo','⬡');home.href='/app';home.title='ForgeTwin Unified Studio';home.setAttribute('aria-label','ForgeTwin Unified Studio');rail.append(home);
  const menuButton=create('button','ft50-rail-button ft50-mainmenu','☰');menuButton.type='button';menuButton.title='Browse all workspaces (Ctrl+K)';menuButton.setAttribute('aria-label','Browse workspaces');menuButton.setAttribute('aria-expanded','false');rail.append(menuButton);
  const favorites=create('div','ft50-rail-group');rail.append(favorites);
  const addRail=(item)=>{const a=create('a','ft50-rail-link'+(item.path===path?' is-active':''));const icon=create('span','ft50-rail-symbol',item.icon);const label=create('span','ft50-rail-label',({ '/automotive':'CARS','/fries':'FOOD','/world3d':'FACTORY','/robot-workcell':'ROBOT','/manufacturing':'CAM' })[item.path]||item.name);a.append(icon,label);a.href=item.path;a.title=item.name;a.setAttribute('aria-label',item.name);if(item.path===path)a.setAttribute('aria-current','page');favorites.append(a);};
  const renderRail=()=>{favorites.replaceChildren();for(const p of ['/automotive','/fries','/world3d','/robot-workcell','/manufacturing']){let item=ALL.find(i=>i.path===p);addRail(item);}};
  renderRail();
  const railFoot=create('div','ft50-rail-foot');rail.append(railFoot);
  const searchBtn=create('button','ft50-rail-button','⌕');searchBtn.type='button';searchBtn.title='Search workspaces (Ctrl+K)';searchBtn.setAttribute('aria-label','Search workspaces');railFoot.append(searchBtn);
  const helpBtn=create('button','ft50-rail-button','?');helpBtn.type='button';helpBtn.title='Navigation help';helpBtn.setAttribute('aria-label','Navigation help');railFoot.append(helpBtn);
  const mask=create('div','ft50-mask');mask.hidden=true;root.append(mask);
  const drawer=create('aside','ft50-drawer');drawer.hidden=true;drawer.setAttribute('aria-label','All ForgeTwin workspaces');root.append(drawer);
  const head=create('div','ft50-drawer-head');drawer.append(head);
  const heading=create('div','ft50-drawer-heading');heading.innerHTML='<strong>ForgeTwin</strong><span>Workspace navigator · v0.67</span>';head.append(heading);
  const close=create('button','ft50-close','×');close.type='button';close.setAttribute('aria-label','Close navigation');head.append(close);
  const crumbs=create('div','ft50-crumbs',current.group+'  /  '+current.name);drawer.append(crumbs);
  const input=create('input','ft50-search');input.type='search';input.placeholder='Search projects and tools…  Ctrl+K';input.setAttribute('aria-label','Search workspaces');drawer.append(input);
  const contents=create('div','ft50-drawer-content');drawer.append(contents);
  const footer=create('div','ft50-drawer-footer','LOCAL SIMULATION ONLY · NO MACHINE CONTROL');drawer.append(footer);
  function linkRow(item){
    const a=create('a','ft50-result'+(item.path===path?' is-current':''));a.href=item.path;
    const icon=create('span','ft50-result-icon',item.icon);a.append(icon);
    const body=create('span','ft50-result-body');const nm=create('strong',null,item.name);const desc=create('small',null,item.desc);body.append(nm,desc);a.append(body);
    if(item.path===path){const active=create('span','ft50-active-badge','HERE');a.append(active);}return a;
  }
  const section=(name,items)=>{if(!items.length)return;const s=create('section','ft50-group');s.append(create('h3',null,name));for(const item of items)s.append(linkRow(item));contents.append(s);};
  function render(q=''){
    contents.replaceChildren();const query=q.trim().toLowerCase();
    if(query){const matches=ALL.filter(i=>[i.name,i.desc,i.group].some(v=>v.toLowerCase().includes(query)));section(matches.length?`${matches.length} MATCH${matches.length===1?'':'ES'}`:'NO MATCHES',matches);if(!matches.length)contents.append(create('p','ft50-empty','No workspace found. Try “robot”, “factory” or “CAM”.'));return;}
    if(recent.length)section('RECENT WORKSPACES',recent.map(p=>ALL.find(i=>i.path===p)).filter(Boolean));
    if(pinned.length)section('QUICK ACCESS',pinned.map(p=>ALL.find(i=>i.path===p)).filter(Boolean));
    for(const g of GROUPS)section(g.name.toUpperCase(),g.items.map(i=>({...i,group:g.name})));
  }
  let open=false, priorFocus=null;
  function toggle(shouldOpen,focusSearch=false){
    open=shouldOpen; drawer.hidden=!open;mask.hidden=!open;menuButton.setAttribute('aria-expanded',String(open));document.body.classList.toggle('ft50-nav-open',open);
    if(open){priorFocus=document.activeElement;render(input.value);if(focusSearch)input.focus();else close.focus();}
    else{input.value='';if(priorFocus&&priorFocus.isConnected)priorFocus.focus();}
  }
  menuButton.addEventListener('click',()=>toggle(!open));searchBtn.addEventListener('click',()=>toggle(true,true));close.addEventListener('click',()=>toggle(false));mask.addEventListener('click',()=>toggle(false));input.addEventListener('input',()=>render(input.value));
  document.addEventListener('keydown',e=>{
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();toggle(true,true);return;}
    if(e.key==='Escape'&&open){e.preventDefault();toggle(false);return;}
    if(open&&e.key==='Enter'&&document.activeElement===input){const first=contents.querySelector('a.ft50-result');if(first){e.preventDefault();location.href=first.href;}}
    if(open&&e.key==='Tab'){
      const focusable=[...drawer.querySelectorAll('button:not([disabled]),input,a[href]')].filter(el=>el.getClientRects().length);
      if(!focusable.length)return;const first=focusable[0],last=focusable[focusable.length-1];
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
      else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
    }
  });
  helpBtn.addEventListener('click',()=>{toggle(true,false);contents.replaceChildren();const h=create('section','ft50-help');h.append(create('h3',null,'How to navigate ForgeTwin'));
    ['Use the left rail to jump to your main tools.','Open the menu ☰ to see every workspace grouped by task.','Press Ctrl+K to search for a tool, then Enter to open the first result.','Use the Project Hub to start the automotive or French-fry example.','Your recently visited pages are stored only in this browser.','Each engineering tool keeps its own project and simulation controls. Navigating does not transfer a project automatically.'].forEach(t=>h.append(create('p',null,t)));contents.append(h);});
})();
