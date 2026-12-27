/* ForgeTwin 3.0.3: domain 3D product renderer using universal_product_catalog_v180.json
 * and recognizable procedural assemblies across conveyors, stations, carts, AGVs, and docks.
 */
const ProductVisuals303 = (() => {
 'use strict';
 const catalog = new Map();
 const metaCache = new Map();

 function computeMeta(entry) {
  const parts = Array.isArray(entry?.parts) ? entry.parts : [];
  if (!parts.length) return null;
  let minY = Infinity, maxY = -Infinity, maxXZ = 0.25, tris = 0;
  for (const pt of parts) {
   const s = pt.size || [0.5, 0.5, 0.5], off = pt.offset || [0, 0.25, 0];
   minY = Math.min(minY, off[1] - s[1] * 0.5);
   maxY = Math.max(maxY, off[1] + s[1] * 0.5);
   maxXZ = Math.max(maxXZ, (Math.abs(off[0]) + s[0] * 0.5) * 2, (Math.abs(off[2]) + s[2] * 0.5) * 2);
   tris += pt.mesh?.triangles?.length || 12;
  }
  return { name: entry.name || 'Product', parts, minY, maxY, height: Math.max(0.1, maxY - minY), spanXZ: maxXZ, tris };
 }

 function setCatalog(raw) {
  if (!raw || typeof raw !== 'object') return;
  catalog.clear();
  metaCache.clear();
  for (const [k, v] of Object.entries(raw)) {
   catalog.set(k, v);
   const m = computeMeta(v);
   if (m) metaCache.set(k, m);
  }
  // Synthesize complete multi-part assembled Survey UAV drone from shell + arms + rotors + camera.
  const shell = raw.survey_shell, arms = raw.survey_arms, rot = raw.survey_rotors, cam = raw.survey_camera;
  if (shell && arms && cam) {
   const parts = [
    ...(shell.parts || []),
    ...(arms.parts || []),
    ...(rot?.parts || []).slice(0, 5),
    ...(cam.parts || []),
   ];
   const m = computeMeta({ name: 'Survey UAV Complete', parts });
   if (m) metaCache.set('survey_drone', m);
  }
 }

 function bufferMaterialMap(project) {
  const map = new Map();
  for (const b of project?.buffers || []) map.set(b.id, b.material);
  return map;
 }

 function materialNameMap(project) {
  const map = new Map();
  for (const m of project?.materials || []) map.set(m.id, m.name || m.id);
  return map;
 }

 function projectDomain(project) {
  const txt = (
   (project?.name || '') + ' ' +
   (project?.materials || []).map(m => (m.id || '') + ' ' + (m.name || '')).join(' ') + ' ' +
   (project?.stations || []).map(s => (s.id || '') + ' ' + (s.name || '')).join(' ')
  ).toLowerCase();
  if (/(uav|drone|airframe|gimbal|avionics|flight_test|imaging)/.test(txt)) return 'uav';
  if (/(pulseforge|beverage|carbonat|premix|mixkit|can_set|pack_set)/.test(txt)) return 'beverage';
  if (/(classic|car\b|vehicle|boxer|transaxle|floorpan|rolling_chassis|bare_shell|axle|gearbox)/.test(txt)) return 'car';
  return 'generic';
 }

 function resolveModel(project, matId, hint = '') {
  const domain = projectDomain(project);
  if (domain === 'generic' && !project?.material_visuals?.[matId]) return null;
  const matNames = materialNameMap(project);
  const label = `${matId || ''} ${matNames.get(matId) || ''} ${hint || ''}`.toLowerCase();
  const explicit = project?.material_visuals?.[matId]?.model;

  if (domain === 'uav') {
   if (/integrated|environment|finished|dispatch|repaired|rework/.test(label)) return { key: 'survey_drone', kind: 'uav' };
   if (explicit) return { key: explicit, kind: 'uav' };
   if (/imaging|camera|optic|sensor|gimbal/.test(label)) return { key: 'survey_camera', kind: 'uav' };
   if (/power|rotor|propul/.test(label)) return { key: 'survey_rotors', kind: 'uav' };
   if (/electronics|pcb|avionics/.test(label)) return { key: 'electronics_tray', kind: 'uav' };
   if (/module|m10|m20/.test(label)) return { key: 'module_tray', kind: 'uav' };
   if (/airframe|frame|f10|f20|f30/.test(label)) return { key: 'survey_shell', kind: 'uav' };
   if (/pack/.test(label)) return { key: 'shipping_case', kind: 'uav' };
   return { key: 'survey_drone', kind: 'uav' };
  }

  if (domain === 'beverage') {
   if (/pack|carton|case|finished|dispatch|reject/.test(label)) return { key: 'beverage_case', kind: 'beverage' };
   return { key: 'beverage_can', kind: 'beverage' };
  }

  // Automotive / Car Company
  if (/gearset|gear_steel|gear_castings|\bgear\b|hob/.test(label)) return { key: explicit || 'transaxle', kind: 'car', gearWheel: true };
  if (explicit) return { key: explicit, kind: 'car', gearWheel: /gear/.test(label) };
  if (/married|untested|finished|repaired|rework|complete|final|dealer|port/.test(label)) return { key: 'classic_complete', kind: 'car' };
  if (/rolling_chassis|chassis|wheel|c20/.test(label)) return { key: 'rolling_chassis', kind: 'car' };
  if (/coated|painted_shell|trimmed_shell|paint|t20|t30|c30/.test(label)) return { key: 'classic_painted', kind: 'car' };
  if (/subshell|bare_shell|prepared|body|b10|b20|t10/.test(label)) return { key: 'classic_body', kind: 'car' };
  if (/pan_steel|pans|platform|floorpan|c10/.test(label)) return { key: 'floorpan', kind: 'car' };
  if (/panels|body_steel|p10|p20/.test(label)) return { key: 'panel_kit', kind: 'car' };
  if (/engine|longblock|castings|e10|e20|e30/.test(label)) return { key: 'boxer_engine', kind: 'car' };
  if (/transaxle|gearbox|housing|bearings|g10|g30/.test(label)) return { key: 'transaxle', kind: 'car', gearWheel: false };
  if (/g20/.test(label)) return { key: 'transaxle', kind: 'car', gearWheel: true };
  if (/axle|beam|brake|a10|a20/.test(label)) return { key: 'axle_set', kind: 'car' };
  return { key: 'classic_complete', kind: 'car' };
 }

 function addPrim(objects, origin, yaw, shape, x, z, base, w, d, h, color, rot = null) {
  objects.push({ origin, yaw, shape, x, y: base + h * 0.5, z, w, d, h, color, rot, layer: 2 });
 }

 function emitProcedural(objects, origin, yaw, baseY, resolved, span) {
  const s = span;
  const k = resolved.key;

  if (resolved.gearWheel || k === 'transaxle') {
   // Precision automotive helical/bevel gear set + carrier plate
   addPrim(objects, origin, yaw, 'cylinder', -s * 0.08, 0, baseY + 0.03, s * 0.58, s * 0.58, s * 0.16, '#8ea0ad');
   addPrim(objects, origin, yaw, 'cylinder', -s * 0.08, 0, baseY + 0.18, s * 0.24, s * 0.24, s * 0.14, '#c7a454');
   for (let i = 0; i < 8; i++) {
    const a = (i * Math.PI) / 4;
    addPrim(objects, origin, yaw + a, 'box', -s * 0.08 + Math.cos(a) * s * 0.30, Math.sin(a) * s * 0.30, baseY + 0.04, s * 0.09, s * 0.07, s * 0.14, '#c8d4dc');
   }
   addPrim(objects, origin, yaw, 'cylinder', s * 0.26, 0, baseY + 0.05, s * 0.28, s * 0.28, s * 0.14, '#c7a454');
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY, s * 0.92, s * 0.72, 0.03, '#4c606d');
   return;
  }

  if (k === 'boxer_engine') {
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY + 0.02, s * 0.56, s * 0.42, s * 0.34, '#667580');
   for (const sz of [-1, 1]) {
    addPrim(objects, origin, yaw, 'box', 0, sz * s * 0.30, baseY + 0.10, s * 0.52, s * 0.24, s * 0.22, '#9aa8b2');
    addPrim(objects, origin, yaw, 'cylinder', 0, sz * s * 0.34, baseY + 0.31, s * 0.14, s * 0.14, s * 0.10, '#cfd8de');
   }
   addPrim(objects, origin, yaw, 'cylinder', -s * 0.30, 0, baseY + 0.12, s * 0.16, s * 0.16, s * 0.22, '#2d3b44');
   return;
  }

  if (k === 'axle_set') {
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY + s * 0.14, s * 0.14, s * 0.86, s * 0.10, '#5a6a75');
   addPrim(objects, origin, yaw, 'sphere', 0, 0, baseY + s * 0.10, s * 0.24, s * 0.24, s * 0.22, '#7c8d98');
   for (const sz of [-1, 1]) addPrim(objects, origin, yaw, 'cylinder', 0, sz * s * 0.44, baseY + 0.02, s * 0.30, s * 0.12, s * 0.30, '#364652', [Math.PI / 2, 0, 0]);
   return;
  }

  if (k === 'rolling_chassis' || k === 'floorpan') {
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY + s * 0.08, s * 0.96, s * 0.46, s * 0.10, '#53626d');
   if (k === 'rolling_chassis') {
    for (const wx of [-s * 0.32, s * 0.32]) for (const wz of [-s * 0.24, s * 0.24]) addPrim(objects, origin, yaw, 'cylinder', wx, wz, baseY, s * 0.20, s * 0.10, s * 0.20, '#1e272e', [Math.PI / 2, 0, 0]);
    addPrim(objects, origin, yaw, 'box', -s * 0.24, 0, baseY + s * 0.16, s * 0.24, s * 0.34, s * 0.16, '#8796a0');
   }
   return;
  }

  if (k === 'classic_complete' || k === 'classic_painted' || k === 'classic_body') {
   const shellCol = k === 'classic_body' ? '#a6b3bc' : k === 'classic_painted' ? '#3d7e9e' : '#2e6f95';
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY + s * 0.07, s * 0.98, s * 0.48, s * 0.20, shellCol);
   addPrim(objects, origin, yaw, 'box', -s * 0.04, 0, baseY + s * 0.26, s * 0.54, s * 0.40, s * 0.16, k === 'classic_body' ? '#8f9ea8' : '#233b4a');
   if (k === 'classic_complete') {
    for (const wx of [-s * 0.30, s * 0.30]) for (const wz of [-s * 0.24, s * 0.24]) addPrim(objects, origin, yaw, 'cylinder', wx, wz, baseY, s * 0.20, s * 0.09, s * 0.20, '#182026', [Math.PI / 2, 0, 0]);
   }
   return;
  }

  if (resolved.kind === 'uav') {
   if (k === 'electronics_tray' || k === 'module_tray') {
    addPrim(objects, origin, yaw, 'box', 0, 0, baseY, s * 0.84, s * 0.60, 0.06, k === 'electronics_tray' ? '#246b42' : '#40505d');
    for (const cx of [-s * 0.20, s * 0.16]) addPrim(objects, origin, yaw, 'box', cx, 0, baseY + 0.06, s * 0.24, s * 0.28, 0.07, '#1d252b');
    return;
   }
   if (k === 'survey_camera') {
    addPrim(objects, origin, yaw, 'box', 0, 0, baseY + 0.04, s * 0.42, s * 0.36, s * 0.24, '#36434d');
    addPrim(objects, origin, yaw, 'cylinder', s * 0.22, 0, baseY + 0.08, s * 0.18, s * 0.18, s * 0.14, '#1b415a', [0, 0, Math.PI / 2]);
    return;
   }
   // Quadcopter Drone X-frame + central carbon canopy + 4 rotor discs + gimbal pod
   addPrim(objects, origin, yaw + Math.PI / 4, 'box', 0, 0, baseY + s * 0.10, s * 0.96, s * 0.09, 0.06, '#232c35');
   addPrim(objects, origin, yaw - Math.PI / 4, 'box', 0, 0, baseY + s * 0.10, s * 0.96, s * 0.09, 0.06, '#232c35');
   addPrim(objects, origin, yaw, 'box', 0, 0, baseY + s * 0.12, s * 0.42, s * 0.26, s * 0.13, '#e4ebf0');
   for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    addPrim(objects, origin, yaw, 'cylinder', sx * s * 0.34, sz * s * 0.34, baseY + s * 0.14, s * 0.28, s * 0.28, 0.025, '#89b4c9');
    addPrim(objects, origin, yaw, 'cylinder', sx * s * 0.34, sz * s * 0.34, baseY + s * 0.02, s * 0.06, s * 0.06, s * 0.12, '#1c242b');
   }
   addPrim(objects, origin, yaw, 'sphere', s * 0.16, 0, baseY + 0.04, s * 0.14, s * 0.14, s * 0.12, '#1f4f6b');
   return;
  }

  if (resolved.kind === 'beverage') {
   if (k === 'beverage_case') {
    for (let ix = -1; ix <= 1; ix += 2) for (let iz = -1; iz <= 1; iz += 2) addPrim(objects, origin, yaw, 'cylinder', ix * s * 0.16, iz * s * 0.16, baseY + 0.03, s * 0.24, s * 0.24, s * 0.34, '#c8d6df');
    addPrim(objects, origin, yaw, 'box', 0, 0, baseY, s * 0.68, s * 0.68, 0.05, '#2b6f86');
   } else {
    addPrim(objects, origin, yaw, 'cylinder', 0, 0, baseY, s * 0.34, s * 0.34, s * 0.42, '#cfdbe3');
    addPrim(objects, origin, yaw, 'cylinder', 0, 0, baseY + s * 0.16, s * 0.35, s * 0.35, s * 0.12, '#2d82a3');
   }
   return;
  }

  addPrim(objects, origin, yaw, 'box', 0, 0, baseY, s * 0.72, s * 0.56, s * 0.34, '#889ba6');
 }

 function emit(objects, origin, yaw, baseY, matId, project, opts = {}) {
  const resolved = resolveModel(project, matId, opts.hint || '');
  if (!resolved) return false;
  const span = Number(opts.span) || 0.88;
  const detail = opts.detail !== false;
  const meta = !resolved.gearWheel ? metaCache.get(resolved.key) : null;
  if (detail && meta) {
   const left = opts.budget ? opts.budget.tris : 16000;
   if (meta.tris <= left) {
    if (opts.budget) opts.budget.tris -= meta.tris;
    const sc = span / Math.max(0.35, meta.spanXZ);
    for (const pt of meta.parts) {
     objects.push({
      origin,
      yaw,
      shape: 'mesh',
      mesh: pt.mesh,
      x: pt.offset[0] * sc,
      y: baseY + (pt.offset[1] - meta.minY) * sc,
      z: pt.offset[2] * sc,
      w: pt.size[0] * sc,
      h: pt.size[1] * sc,
      d: pt.size[2] * sc,
      color: pt.color,
      layer: 2,
     });
    }
    return true;
   }
  }
  emitProcedural(objects, origin, yaw, baseY, resolved, span);
  return true;
 }

 return Object.freeze({ setCatalog, bufferMaterialMap, projectDomain, resolveModel, emit });
})();
