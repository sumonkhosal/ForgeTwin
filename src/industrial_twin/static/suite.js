'use strict';
/* ForgeTwin Unified Studio — Single-window workspace shell. Local simulation only. */
(() => {
  const MAX_WARM_FRAMES = 6;
  const RECENT_KEY = 'ft-unified-recent-v1';

  const WORKSPACES = [
    {
      id: 'overview',
      name: 'Start',
      native: true,
      tabs: []
    },
    {
      id: 'builder',
      name: 'Project Builder',
      tabs: [{id:'universal', name:'Universal Project Builder', path:'/project-builder', innerTab:'design', keywords:'new blank custom company multi plant 2d 3d requirements simulation pulseforge energy drink open project file', desc:'Create and simulate your own connected manufacturing network in 2D and 3D'}]
    },
    {
      id: 'plants',
      name: 'Demo Plants',
      tabs: [
        { id: 'automotive', name: 'Automotive Assembly', path: '/automotive', keywords: 'bmw car vehicle welding conveyor plant auto', desc: 'BMW-themed fictional assembly plant with 24 robots, 14 conveyors & cycle analysis' },
        { id: 'fries', name: 'French-Fry Factory', path: '/fries', keywords: 'fries pommes potato food foodworks fryer thermal', desc: '18-stage frozen potato processing line, thermal stages & staffing scenarios' }
      ]
    },
    {
      id: 'network',
      name: 'Multi-Plant',
      tabs: [{id:'classic1600', name:'Classic 1600 Network', path:'/multiplant', keywords:'vw volkswagen beetle supply chain manufacturing bom inventory logistics mrp network discrete event', desc:'Fictional multi-site manufacturing, component traceability, 3D halls and distribution'}, {id:'survey-uav', name:'Survey UAV Network', path:'/uav-network', keywords:'drone uav civilian inspection supply chain electronics inventory logistics', desc:'Civilian subsystem supply, integration, inspection and distribution'}, {id:'universal3d',name:'Your Company 3D',path:'/project-builder',innerTab:'campus',keywords:'custom multi plant 3d pulseforge factories trucks',desc:'Explore your current editable company in a shared 3D network'}]
    },
    {
      id: 'factory',
      name: '3D Factory',
      tabs: [
        { id: 'world3d', name: '3D Factory & Motion', path: '/world3d', keywords: 'world3d hall layout motion timeline interference intelligence godot export glb', desc: 'Interactive 3D hall, layout editor, unified motion timeline, intelligence & Godot export' },
        { id: 'ops', name: 'Live Ops & Replay', path: '/', keywords: 'dashboard monitoring simulation replay hybrid commissioning evidence zip events', desc: 'Real-time synthetic monitoring, simulation, hybrid comparison, commissioning & evidence ZIP' },
        { id: 'engineering', name: 'Engineering Lab', path: '/engineering', keywords: 'discrete batch staffing workforce thermal pid forklift fleet catalog', desc: 'Discrete lot trace, workforce coverage, virtual thermal PID, forklift routing & asset catalog' }
      ]
    },
    {
      id: 'robotics',
      name: 'Robotics',
      tabs: [
        { id: 'workcell', name: 'Workcell Editor', path: '/robot-workcell', keywords: 'robot workcell v044 movej movel frames targets calibration schedule', desc: 'Unified 3D robot workcell, frames, MoveJ/MoveL programs, calibration & task schedule' },
        { id: 'validation', name: 'Validation', path: '/robot-validation', keywords: 'robot validation v035 diagnostics collision clearance safety check', desc: 'Program diagnostics, proxy collision clearance & simulated motion check' },
        { id: 'cam-robot', name: 'CAM to Robot', path: '/robot-manufacturing', keywords: 'robot manufacturing v032 cam machining milling toolpath', desc: 'CAM-to-robot operation feasibility & placement studies' },
        { id: 'axes', name: 'External Axes', path: '/external-axis-studio', keywords: 'external axis v031 rail linear track gantry coordinated', desc: 'Linear rail & XYZ gantry coordinated robot motion studies', sepBefore: true },
        { id: 'gantry-opt', name: 'Gantry Optimizer', path: '/gantry-optimizer', keywords: 'gantry optimizer v033 v034 relocation placement link geometry', desc: 'Operation-wise placement, relocation & articulated link geometry' },
        { id: 'heavy', name: 'Heavy Robots', path: '/heavy-robots', keywords: 'heavy high payload kuka abb fanuc yaskawa kawasaki catalog', desc: '10 high-payload industrial reference robots with 3D factory insertion', sepBefore: true },
        { id: 'cobots', name: 'OEM Cobot CAD', path: '/oem-cobots', keywords: 'cobot oem glb cad import ur5e ur10e fanuc', desc: 'Import manufacturer-sourced cobot GLB geometry & URDF descriptions' },
        { id: 'accuracy', name: 'Joint Accuracy', path: '/robot-accuracy', keywords: 'joint accuracy kinematics dh urdf inspect limits', desc: 'Source-backed robot joint kinematics & custom URDF inspector' }
      ],
      classic: [
        { id: 'robot-studio', name: 'Classic Robot Programmer (v0.30)', path: '/robot-studio', keywords: 'robot studio v030 v029 v028 rrt singularity reach cloud', desc: '6D MoveJ/MoveL editor with singularity diagnostics & RRT planner' },
        { id: 'robotpaths', name: 'Cobot Path Planner', path: '/robotpaths', keywords: 'robotpaths cobot path waypoints ik', desc: 'Alternative UR-class cobot path candidates & factory playback bridge' },
        { id: 'prod-robot', name: 'Robot Base & TCP Wizard', path: '/production-studio', innerTab: 'robot', keywords: 'production studio base tcp cage fence obstacles', desc: 'Step-by-step base/TCP setup, obstacles & fenced cell visuals' }
      ]
    },
    {
      id: 'cam',
      name: 'CAM & CNC',
      tabs: [
        { id: 'cam-studio', name: 'CNC / CAM Studio', path: '/manufacturing', innerTab: 'cam', keywords: 'cnc cam gcode ngc step stl brep boolean holder strategy process rest freecad', desc: 'STEP/STL B-Rep inspection, Smart CAM, Solid Boolean, Holder check, Strategy & Process Lab, FreeCAD bridge' },
        { id: 'xyz-gantry', name: 'XYZ Gantry Planner', path: '/manufacturing', innerTab: 'gantry', keywords: 'xyz gantry cartesian overhead planner obstacle clearance', desc: 'Overhead Cartesian XYZ gantry motion optimization & obstacle clearance' },
        { id: 'cad-assist', name: 'CAD to CAM Wizard', path: '/production-studio', innerTab: 'cam', keywords: 'cad cam wizard step stl holes preview', desc: 'Guided STEP/STL hole inspection & simulation toolpath preview' }
      ]
    },
    {
      id: 'analytics',
      name: 'Analytics & Motion',
      tabs: [
        { id: 'visual-analytics', name: 'Visual Analytics Studio', path: '/analytics-studio', keywords: 'analytics knime visual graph nodes ml forest tree ridge profiling csv', desc: '5-phase KNIME-style visual workflow graph, dataset profiling & tree/forest/ridge ML' },
        { id: 'motion', name: 'Motion & Timing', path: '/motion-studio', keywords: 'motion timing velocity acceleration jerk dwell cycle time scrubber', desc: 'Time scrubber, velocity/acceleration traces, dwell & cycle-time comparisons' },
        { id: 'flow-spc', name: 'Quick Flow & SPC', path: '/manufacturing', innerTab: 'analytics', keywords: 'spc statistical process control benchmark regression flow', desc: 'Linear CSV/telemetry regression workflow, benchmarks & statistical process control' }
      ]
    }
  ];

  // Build flat lookup tables
  const ALL_VIEWS = [];
  const VIEW_BY_ROUTE = new Map();
  for (const ws of WORKSPACES) {
    if (ws.native) continue;
    for (const t of ws.tabs) {
      const entry = { ...t, wsId: ws.id, wsName: ws.name, wsIcon: ws.icon, key: `${ws.id}/${t.id}`, isClassic: false };
      ALL_VIEWS.push(entry);
      VIEW_BY_ROUTE.set(entry.key, entry);
    }
    for (const c of (ws.classic || [])) {
      const entry = { ...c, wsId: ws.id, wsName: ws.name, wsIcon: ws.icon, key: `${ws.id}/${c.id}`, isClassic: true };
      ALL_VIEWS.push(entry);
      VIEW_BY_ROUTE.set(entry.key, entry);
    }
  }

  // Map raw server paths to unified route keys
  const PATH_MAP = {
    '/home': 'overview',
    '/project-builder': 'builder/universal',
    '/app': 'overview',
    '/multiplant': 'network/classic1600',
    '/uav-network': 'network/survey-uav',
    '/uav_network_v068.html': 'network/survey-uav',
    '/multiplant_v065.html': 'network/classic1600',
    '/home.html': 'overview',
    '/workbench': 'overview',
    '/workbench.html': 'overview',
    '/automotive': 'plants/automotive',
    '/bmw-factory': 'plants/automotive',
    '/automotive.html': 'plants/automotive',
    '/fries': 'plants/fries',
    '/fries.html': 'plants/fries',
    '/world3d': 'factory/world3d',
    '/world3d.html': 'factory/world3d',
    '/': 'factory/ops',
    '/index.html': 'factory/ops',
    '/engineering': 'factory/engineering',
    '/engineering.html': 'factory/engineering',
    '/robot-workcell': 'robotics/workcell',
    '/robot-workcell-v044': 'robotics/workcell',
    '/robot-validation': 'robotics/validation',
    '/robot-studio-v035': 'robotics/validation',
    '/robot-manufacturing': 'robotics/cam-robot',
    '/external-axis-studio': 'robotics/axes',
    '/gantry-optimizer': 'robotics/gantry-opt',
    '/heavy-robots': 'robotics/heavy',
    '/oem-cobots': 'robotics/cobots',
    '/robot-accuracy': 'robotics/accuracy',
    '/robot-studio': 'robotics/robot-studio',
    '/robot-studio-v029': 'robotics/robot-studio',
    '/robot-studio-v028': 'robotics/robot-studio',
    '/robotpaths': 'robotics/robotpaths',
    '/production-studio': 'robotics/prod-robot',
    '/manufacturing': 'cam/cam-studio',
    '/analytics-studio': 'analytics/visual-analytics',
    '/motion-studio': 'analytics/motion'
  };

  // DOM refs
  const primaryNav = document.getElementById('primaryNav');
  const docTitle = document.getElementById('docTitle');
  const sbPath = document.getElementById('sbPath');
  const sbRuntime = document.getElementById('sbRuntime');
  const subBar = document.getElementById('subBar');
  const subTabs = document.getElementById('subTabs');
  const subDesc = document.getElementById('subDesc');
  const classicWrap = document.getElementById('classicWrap');
  const classicMenuBtn = document.getElementById('classicMenuBtn');
  const classicPopover = document.getElementById('classicPopover');
  const reloadTabBtn = document.getElementById('reloadTabBtn');
  const popoutTabBtn = document.getElementById('popoutTabBtn');
  const overviewView = document.getElementById('overviewView');
  const frameHost = document.getElementById('frameHost');
  const recentSection = document.getElementById('recentSection');
  const recentRow = document.getElementById('recentRow');

  // Command palette DOM
  const cmdOpenBtn = document.getElementById('cmdOpenBtn');
  const cmdCloseBtn = document.getElementById('cmdCloseBtn');
  const cmdMask = document.getElementById('cmdMask');
  const cmdModal = document.getElementById('cmdModal');
  const cmdInput = document.getElementById('cmdInput');
  const cmdResults = document.getElementById('cmdResults');

  // Drawer DOM
  const exportDrawerBtn = document.getElementById('exportDrawerBtn');
  const drawerMask = document.getElementById('drawerMask');
  const sysDrawer = document.getElementById('sysDrawer');
  const drawerCloseBtn = document.getElementById('drawerCloseBtn');
  const warmList = document.getElementById('warmList');
  const clearWarmBtn = document.getElementById('clearWarmBtn');
  const drawerGoGodot = document.getElementById('drawerGoGodot');

  // Telemetry DOM
  const healthDot = document.getElementById('healthDot');
  const simClock = document.getElementById('simClock');
  const simToggleBtn = document.getElementById('simToggleBtn');
  const simStepBtn = document.getElementById('simStepBtn');
  const ovHealthBadge = document.getElementById('ovHealthBadge');
  const ovClock = document.getElementById('ovClock');
  const ovDelivered = document.getElementById('ovDelivered');
  const ovWip = document.getElementById('ovWip');
  const ovThroughput = document.getElementById('ovThroughput');
  const ovRunId = document.getElementById('ovRunId');
  const sysHealthy = document.getElementById('sysHealthy');
  const sysRun = document.getElementById('sysRun');
  const sysRev = document.getElementById('sysRev');

  // State
  let currentKey = 'overview';
  const networkActive=()=>currentKey==='network/classic1600'||currentKey==='network/survey-uav';
  const networkPath=()=>currentKey==='network/survey-uav'?'/uav-network':'/multiplant';
  const liveOpsActive=()=>currentKey==='overview'||currentKey==='factory/ops';
  function networkCommand(action){const frame=warmFrames.get(networkPath())?.iframe;if(frame)frame.contentWindow.postMessage({type:'ft-network-action',action},location.origin);}
  function setClockContext(){const strip=document.getElementById('simPill');strip.hidden=!(networkActive()||liveOpsActive());document.getElementById('simContext').textContent=networkActive()?'Multi-Plant':'Live Ops';if(networkActive()){simClock.textContent='—';simToggleBtn.disabled=true;simStepBtn.disabled=true;simStepBtn.textContent='+1h';healthDot.className='ft-dot is-paused';networkCommand('state')}else{simToggleBtn.disabled=false;simStepBtn.disabled=false;simStepBtn.textContent='+10s';if(liveOpsActive())pollTelemetry();}}
  let lastTabPerWs = {};
  let simRunning = false;
  // Map of frameKey (pathname) -> { iframe, path, lastUsed, label }
  const warmFrames = new Map();

  function loadRecent() {
    try {
      const parsed = JSON.parse(localStorage.getItem(RECENT_KEY));
      return Array.isArray(parsed) ? parsed.filter(k => VIEW_BY_ROUTE.has(k)) : [];
    } catch (_) { return []; }
  }
  function saveRecent(list) {
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(list)); } catch (_) {}
  }
  let recentKeys = loadRecent();

  function recordRecent(key) {
    if (!VIEW_BY_ROUTE.has(key)) return;
    recentKeys = [key, ...recentKeys.filter(k => k !== key)].slice(0, 6);
    saveRecent(recentKeys);
    renderRecent();
  }

  function renderRecent() {
    recentRow.replaceChildren();
    if (!recentKeys.length) {
      recentSection.hidden = true;
      return;
    }
    recentSection.hidden = false;
    for (const key of recentKeys) {
      const v = VIEW_BY_ROUTE.get(key);
      if (!v) continue;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ft-recent-item';
      const nm = document.createElement('span');
      nm.textContent = v.name;
      const ws = document.createElement('small');
      ws.textContent = v.wsName;
      btn.append(nm, ws);
      btn.addEventListener('click', () => navigate(key));
      recentRow.append(btn);
    }
  }

  function renderPrimaryNav() {
    primaryNav.replaceChildren();
    const activeWsId = currentKey === 'overview' ? 'overview' : currentKey.split('/')[0];
    for (const ws of WORKSPACES) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ft-nav-tab' + (ws.id === activeWsId ? ' is-active' : '');
      btn.dataset.ws = ws.id;
      btn.textContent = ws.name;
      btn.addEventListener('click', () => {
        if (ws.native) {
          navigate('overview');
        } else {
          const target = lastTabPerWs[ws.id] || `${ws.id}/${ws.tabs[0].id}`;
          navigate(target);
        }
      });
      primaryNav.append(btn);
    }
  }

  function renderSubBar() {
    if (currentKey === 'overview') {
      subBar.hidden = true;
      return;
    }
    const view = VIEW_BY_ROUTE.get(currentKey);
    if (!view) {
      subBar.hidden = true;
      return;
    }
    const ws = WORKSPACES.find(w => w.id === view.wsId);
    subBar.hidden = false;
    subTabs.replaceChildren();

    for (const tab of ws.tabs) {
      if (tab.sepBefore) {
        const sep = document.createElement('span');
        sep.className = 'ft-sub-sep';
        subTabs.append(sep);
      }
      const key = `${ws.id}/${tab.id}`;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.role = 'tab';
      btn.className = 'ft-subtab' + (key === currentKey ? ' is-active' : '') + (warmFrames.has(tab.path) ? ' is-warm' : '');
      btn.setAttribute('aria-selected', String(key === currentKey));
      const dot = document.createElement('span');
      dot.className = 'ft-warm-dot';
      btn.append(dot, document.createTextNode(tab.name));
      btn.addEventListener('click', () => navigate(key));
      subTabs.append(btn);
    }

    if (view.isClassic) {
      const sep = document.createElement('span');
      sep.className = 'ft-sub-sep';
      subTabs.append(sep);
      const pill = document.createElement('button');
      pill.type = 'button';
      pill.className = 'ft-subtab is-active is-warm';
      pill.textContent = view.name;
      subTabs.append(pill);
    }

    subDesc.textContent = view.desc;
    subDesc.title = view.desc;
    subDesc.hidden = ws.tabs.length >= 5;
    popoutTabBtn.href = view.path + (view.innerTab ? '#' + view.innerTab : '');

    // Classic dropdown if workspace has secondary/legacy tools
    if (ws.classic && ws.classic.length) {
      classicWrap.hidden = false;
      classicPopover.replaceChildren();
      const ttl = document.createElement('div');
      ttl.className = 'ft-popover-title';
      ttl.textContent = 'LEGACY & SPECIALIST TOOLS';
      classicPopover.append(ttl);
      for (const item of ws.classic) {
        const row = document.createElement('button');
        row.type = 'button';
        row.className = 'ft-popover-item';
        const s = document.createElement('strong');
        s.textContent = item.name;
        const d = document.createElement('small');
        d.textContent = item.desc;
        row.append(s, d);
        row.addEventListener('click', () => {
          classicPopover.hidden = true;
          classicMenuBtn.setAttribute('aria-expanded', 'false');
          navigate(`${ws.id}/${item.id}`);
        });
        classicPopover.append(row);
      }
    } else {
      classicWrap.hidden = true;
      classicPopover.hidden = true;
    }
  }

  function evictOldestIfNeeded(keepPath) {
    if (warmFrames.size < MAX_WARM_FRAMES) return;
    let oldestKey = null;
    let oldestTime = Infinity;
    for (const [k, entry] of warmFrames.entries()) {
      // Keep the editable builder alive when switching between other workspaces.
      if (k === keepPath || k === '/project-builder') continue;
      if (entry.lastUsed < oldestTime) {
        oldestTime = entry.lastUsed;
        oldestKey = k;
      }
    }
    if (oldestKey) {
      const entry = warmFrames.get(oldestKey);
      entry.iframe.remove();
      warmFrames.delete(oldestKey);
    }
  }

  function sendInnerTab(iframe, innerTab) {
    if (!innerTab || !iframe.contentWindow) return;
    try {
      iframe.contentWindow.postMessage({ type: 'ft-switch-tab', tab: innerTab }, location.origin);
    } catch (_) {}
  }

  function mountAndShowView(view, forceReload = false) {
    const frameKey = view.path;
    const url = view.path + '?embedded=1' + (view.innerTab ? '#' + view.innerTab : '');

    if (forceReload && warmFrames.has(frameKey)) {
      warmFrames.get(frameKey).iframe.remove();
      warmFrames.delete(frameKey);
    }

    let entry = warmFrames.get(frameKey);
    if (!entry) {
      evictOldestIfNeeded(frameKey);
      const iframe = document.createElement('iframe');
      iframe.className = 'ft-frame';
      iframe.title = view.name;
      iframe.src = url;
      iframe.dataset.frameKey = frameKey;
      iframe.addEventListener('load', () => {
        if (entry && entry.pendingInnerTab) {
          sendInnerTab(iframe, entry.pendingInnerTab);
        }
      });
      frameHost.append(iframe);
      entry = { iframe, path: frameKey, lastUsed: Date.now(), label: view.name, pendingInnerTab: view.innerTab || null };
      warmFrames.set(frameKey, entry);
    } else {
      entry.lastUsed = Date.now();
      entry.label = view.name;
      entry.pendingInnerTab = view.innerTab || null;
      if (view.innerTab) sendInnerTab(entry.iframe, view.innerTab);
    }

    for (const [k, item] of warmFrames.entries()) {
      item.iframe.classList.toggle('is-active', k === frameKey);
      item.iframe.contentWindow?.postMessage({type:'ft-graphics-visibility',active:k===frameKey},location.origin);
    }
    overviewView.hidden = true;
    frameHost.hidden = false;
    renderWarmList();
  }

  function navigate(routeKey, opts = {}) {
    const normalized = routeKey === 'overview' || !routeKey ? 'overview' : routeKey;
    if (normalized !== 'overview' && !VIEW_BY_ROUTE.has(normalized)) {
      return navigate('overview');
    }
    if(networkActive()&&normalized!==currentKey)networkCommand('pause');
    currentKey = normalized;

    if (!opts.skipHash) {
      const wantHash = '#' + currentKey;
      if (location.hash !== wantHash) {
        history.pushState(null, '', wantHash);
      }
    }

    if (currentKey === 'overview') {
      overviewView.hidden = false;
      frameHost.hidden = true;
      for (const item of warmFrames.values()) {item.iframe.classList.remove('is-active');item.iframe.contentWindow?.postMessage({type:'ft-graphics-visibility',active:false},location.origin);}
      document.title = 'ForgeTwin Studio — Gateway';
      if (docTitle) docTitle.textContent = 'Gateway — Start';
      if (sbPath) sbPath.textContent = 'Ready — ForgeTwin > Gateway';
    } else {
      const view = VIEW_BY_ROUTE.get(currentKey);
      lastTabPerWs[view.wsId] = currentKey;
      mountAndShowView(view, Boolean(opts.reload));
      recordRecent(currentKey);
      document.title = `${view.name} — ForgeTwin Studio`;
      if (docTitle) docTitle.textContent = `${view.wsName} — ${view.name}`;
      if (sbPath) sbPath.textContent = `Ready — ForgeTwin > ${view.wsName} > ${view.name}`;
    }

    renderPrimaryNav();
    renderSubBar();
    setClockContext();
    if(!networkActive()&&!liveOpsActive()&&sbRuntime)sbRuntime.textContent='Workspace-local simulation controls';
  }

  function resolveRawPath(rawPath, rawHash = '') {
    const cleanPath = (rawPath || '/home').replace(/\/+$/, '') || '/';
    const hash = (rawHash || '').replace(/^#/, '').toLowerCase();
    if (cleanPath === '/manufacturing') {
      if (hash === 'gantry') return 'cam/xyz-gantry';
      if (hash === 'analytics') return 'analytics/flow-spc';
      return 'cam/cam-studio';
    }
    if (cleanPath === '/production-studio') {
      if (hash === 'cam') return 'cam/cad-assist';
      return 'robotics/prod-robot';
    }
    return PATH_MAP[cleanPath] || 'overview';
  }

  // Receive navigation & command-palette events from embedded modules
  window.addEventListener('message', (event) => {
    if (event.origin !== location.origin || !event.data || typeof event.data !== 'object') return;
    if(event.data.type==='ft-network-clock'){if(!networkActive()||event.source!==warmFrames.get(networkPath())?.iframe?.contentWindow)return;const d=event.data;simClock.textContent=String(d.time);simToggleBtn.textContent=d.playing?'Pause':'Play';simStepBtn.textContent='+1h';simToggleBtn.disabled=!d.ready;simStepBtn.disabled=!d.ready;healthDot.className='ft-dot '+(d.playing?'is-ok':'is-paused');if(sbRuntime)sbRuntime.textContent='Multi-Plant | '+d.time+' | '+(d.playing?'Playing':'Paused');return;}
    if (event.data.type === 'ft-navigate') {
      const targetKey = resolveRawPath(event.data.path, event.data.hash);
      navigate(targetKey);
    } else if (event.data.type === 'ft-open-search') {
      openCmdPalette();
    }
  });

  // Overview buttons with data-go
  document.addEventListener('click', (e) => {
    const go = e.target.closest('[data-go]');
    if (go) {
      navigate(go.dataset.go);
      return;
    }
    if (!classicWrap.contains(e.target)) {
      classicPopover.hidden = true;
      classicMenuBtn.setAttribute('aria-expanded', 'false');
    }
  });

  document.getElementById('brandHome').addEventListener('click', () => navigate('overview'));
  reloadTabBtn.addEventListener('click', () => {
    if ((currentKey === 'builder/universal'||currentKey==='network/universal3d') && !confirm('Reload Project Builder? Unsaved edits and simulation results will be lost. Save locally or export first.')) return;
    if (currentKey !== 'overview') navigate(currentKey, { reload: true, skipHash: true });
  });
  classicMenuBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    const next = classicPopover.hidden;
    classicPopover.hidden = !next;
    classicMenuBtn.setAttribute('aria-expanded', String(next));
  });

  // ── Quick Open (Ctrl+K) ───────────────────────────────────
  const QUICK_ACTIONS = [
    { id: 'act-overview', name: 'Start Page', desc: 'Projects, workspaces, and runtime status', group: 'Actions', run: () => navigate('overview') },
    { id: 'act-evidence', name: 'Download Evidence Bundle (.zip)', desc: 'Export simulation run report, events & layout', group: 'Actions', run: () => { location.href = '/api/v1/evidence.zip'; } },
    { id: 'act-csv', name: 'Export Event Log (.csv)', desc: 'Download source-tagged event timeline CSV', group: 'Actions', run: () => { location.href = '/api/v1/events.csv'; } },
    { id: 'act-drawer', name: 'Open Exports & Session Panel', desc: 'Manage exports, loaded tabs & Godot sync', group: 'Actions', run: () => toggleDrawer(true) }
  ];

  let cmdIndex = 0;
  let cmdFlat = [];

  function buildCmdItems(query) {
    const q = query.trim().toLowerCase();
    const items = [
      ...ALL_VIEWS.map(v => ({
        name: v.name,
        desc: v.desc,
        keywords: v.keywords || '',
        group: v.isClassic ? `${v.wsName} (Classic)` : v.wsName,
        icon: v.wsIcon,
        tag: v.wsName,
        run: () => navigate(v.key)
      })),
      ...QUICK_ACTIONS.map(a => ({ ...a, keywords: 'export download zip csv godot', tag: 'Action' }))
    ];
    if (!q) return items;
    return items.filter(it => `${it.name} ${it.desc} ${it.group} ${it.keywords || ''}`.toLowerCase().includes(q));
  }

  function renderCmdResults(query = '') {
    cmdFlat = buildCmdItems(query);
    if (cmdIndex >= cmdFlat.length) cmdIndex = 0;
    cmdResults.replaceChildren();
    if (!cmdFlat.length) {
      const empty = document.createElement('div');
      empty.className = 'ft-cmd-empty';
      empty.textContent = 'No matching workspace or action. Try "robot", "CAM", "automotive", "fries", "gantry", or "analytics".';
      cmdResults.append(empty);
      return;
    }
    let lastGroup = '';
    cmdFlat.forEach((item, idx) => {
      if (item.group !== lastGroup) {
        lastGroup = item.group;
        const g = document.createElement('div');
        g.className = 'ft-cmd-group';
        g.textContent = item.group.toUpperCase();
        cmdResults.append(g);
      }
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.role = 'option';
      btn.className = 'ft-cmd-row' + (idx === cmdIndex ? ' is-selected' : '');
      const body = document.createElement('span');
      body.className = 'ft-cmd-row-body';
      const strong = document.createElement('strong');
      strong.textContent = item.name;
      const small = document.createElement('small');
      small.textContent = item.desc;
      body.append(strong, small);
      const tag = document.createElement('span');
      tag.className = 'ft-cmd-row-tag';
      tag.textContent = item.tag;
      btn.append(body, tag);
      btn.addEventListener('click', () => { closeCmdPalette(); item.run(); });
      btn.addEventListener('mouseenter', () => { cmdIndex = idx; highlightCmd(); });
      cmdResults.append(btn);
    });
  }

  function highlightCmd() {
    const rows = cmdResults.querySelectorAll('.ft-cmd-row');
    rows.forEach((r, i) => r.classList.toggle('is-selected', i === cmdIndex));
    const active = rows[cmdIndex];
    if (active) active.scrollIntoView({ block: 'nearest' });
  }

  function openCmdPalette() {
    cmdMask.hidden = false;
    cmdModal.hidden = false;
    cmdIndex = 0;
    cmdInput.value = '';
    renderCmdResults('');
    cmdInput.focus();
  }

  function closeCmdPalette() {
    cmdMask.hidden = true;
    cmdModal.hidden = true;
  }

  cmdOpenBtn.addEventListener('click', openCmdPalette);
  if (cmdCloseBtn) cmdCloseBtn.addEventListener('click', closeCmdPalette);
  cmdMask.addEventListener('click', closeCmdPalette);
  cmdInput.addEventListener('input', () => { cmdIndex = 0; renderCmdResults(cmdInput.value); });

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (cmdModal.hidden) openCmdPalette(); else closeCmdPalette();
      return;
    }
    if (!cmdModal.hidden) {
      if (e.key === 'Escape') { e.preventDefault(); closeCmdPalette(); return; }
      if (e.key === 'ArrowDown' && cmdFlat.length) { e.preventDefault(); cmdIndex = (cmdIndex + 1) % cmdFlat.length; highlightCmd(); return; }
      if (e.key === 'ArrowUp' && cmdFlat.length) { e.preventDefault(); cmdIndex = (cmdIndex - 1 + cmdFlat.length) % cmdFlat.length; highlightCmd(); return; }
      if (e.key === 'Enter' && cmdFlat[cmdIndex]) { e.preventDefault(); const fn = cmdFlat[cmdIndex].run; closeCmdPalette(); fn(); return; }
    } else if (e.key === 'Escape' && !sysDrawer.hidden) {
      toggleDrawer(false);
    }
  });

  // ── Exports & System Drawer ───────────────────────────────
  function renderWarmList() {
    warmList.replaceChildren();
    if (!warmFrames.size) {
      const p = document.createElement('div');
      p.className = 'ft-warm-row';
      p.textContent = 'No background workspaces loaded yet.';
      warmList.append(p);
      return;
    }
    for (const [key, entry] of warmFrames.entries()) {
      const row = document.createElement('div');
      row.className = 'ft-warm-row';
      const span = document.createElement('span');
      span.textContent = `${entry.label} (${key})`;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = 'Unload';
      btn.addEventListener('click', () => {
        if (key === '/project-builder' && !confirm('Unload Project Builder? Unsaved edits and simulation results will be lost. Save locally or export first.')) return;
        entry.iframe.remove();
        warmFrames.delete(key);
        if (currentKey !== 'overview' && VIEW_BY_ROUTE.get(currentKey)?.path === key) {
          navigate('overview');
        } else {
          renderSubBar();
          renderWarmList();
        }
      });
      row.append(span, btn);
      warmList.append(row);
    }
  }

  function toggleDrawer(open) {
    drawerMask.hidden = !open;
    sysDrawer.hidden = !open;
    if (open) renderWarmList();
  }

  exportDrawerBtn.addEventListener('click', () => toggleDrawer(sysDrawer.hidden));
  drawerCloseBtn.addEventListener('click', () => toggleDrawer(false));
  drawerMask.addEventListener('click', () => toggleDrawer(false));
  clearWarmBtn.addEventListener('click', () => {
    if (warmFrames.has('/project-builder') && !confirm('Unload all workspaces including Project Builder? Unsaved edits and simulation results will be lost. Save locally or export first.')) return;
    for (const entry of warmFrames.values()) entry.iframe.remove();
    warmFrames.clear();
    navigate('overview');
    renderWarmList();
  });
  drawerGoGodot.addEventListener('click', () => {
    toggleDrawer(false);
    navigate('factory/world3d');
  });

  // ── Live Telemetry & Quick Simulation Controls ────────────
  async function fetchJson(url, body = null) {
    const opts = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
    const res = await fetch(url, opts);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return res.json();
  }

  function applyTelemetry(state, meta) {
    const t = Math.round(state.virtual_time_s || 0);
    const clockStr = 'T+' + String(t).padStart(4, '0') + 's';
    simRunning = Boolean(state.running);
    if(liveOpsActive()){simClock.textContent = clockStr;simToggleBtn.textContent = simRunning ? 'Pause' : 'Start';healthDot.className = 'ft-dot ' + (simRunning ? 'is-ok' : 'is-paused');}

    ovHealthBadge.textContent = simRunning ? 'Running' : 'Paused';
    ovClock.textContent = clockStr;
    const m = state.metrics || state.kpis || {};
    const delivered = m.delivered ?? state.delivered ?? '0';
    const wip = m.work_in_progress ?? m.wip ?? state.wip ?? '0';
    ovDelivered.textContent = delivered;
    ovWip.textContent = wip;
    const rate = m.throughput_per_hour ?? state.throughput_per_hour;
    ovThroughput.textContent = typeof rate === 'number' ? rate.toFixed(1) : '—';
    ovRunId.textContent = state.run_id || '—';
    if (sbRuntime && liveOpsActive()) sbRuntime.textContent = `Live Ops: ${simRunning ? 'Running' : 'Paused'} | ${clockStr} | Delivered: ${delivered} | WIP: ${wip}`;

    sysHealthy.textContent = 'Healthy (Local)';
    sysRun.textContent = state.run_id || '—';
    if (meta) sysRev.textContent = 'Rev ' + (meta.layout_revision ?? '—');
  }

  async function pollTelemetry() {
    try {
      const [state, meta] = await Promise.all([fetchJson('/api/v1/state'), fetchJson('/api/v1/metadata')]);
      applyTelemetry(state, meta);
    } catch (_) {
      if(liveOpsActive())healthDot.className = 'ft-dot is-err';
      ovHealthBadge.textContent = 'OFFLINE';
      sysHealthy.textContent = 'Disconnected';
    }
  }

  simToggleBtn.addEventListener('click', async () => {
    if(networkActive()){networkCommand('toggle');return}if(!liveOpsActive())return;
    try {
      const nextAction = simRunning ? 'pause' : 'start';
      const state = await fetchJson('/api/v1/simulation/action', { action: nextAction });
      applyTelemetry(state, null);
    } catch (_) {}
  });

  simStepBtn.addEventListener('click', async () => {
    if(networkActive()){networkCommand('step');return}if(!liveOpsActive())return;
    try {
      const state = await fetchJson('/api/v1/simulation/action', { action: 'advance', steps: 10 });
      applyTelemetry(state, null);
    } catch (_) {}
  });

  // Hash routing support
  function routeFromHash() {
    const raw = (location.hash || '').replace(/^#/, '');
    if (!raw || raw === 'overview') return navigate('overview', { skipHash: true });
    if (VIEW_BY_ROUTE.has(raw)) return navigate(raw, { skipHash: true });
    const ws = WORKSPACES.find(w => w.id === raw);
    if (ws && !ws.native && ws.tabs.length) return navigate(`${ws.id}/${ws.tabs[0].id}`, { skipHash: true });
    navigate('overview', { skipHash: true });
  }

  window.addEventListener('hashchange', routeFromHash);

  // Boot
  renderRecent();
  routeFromHash();
  pollTelemetry();
  setInterval(pollTelemetry, 3500);
  window.ForgeTwinUnifiedSuite = { workspaces: WORKSPACES, navigate, views: ALL_VIEWS };
})();
