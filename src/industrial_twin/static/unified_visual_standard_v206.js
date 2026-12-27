/* ForgeTwin 2.06: unified presentation policy for all user-created networks.
   Visual-only: selects existing Classic / UAV meshes by declared machine type and
   standardizes a fallback workcell. It NEVER changes the operational project. */
const UnifiedVisualStandard = (() => {
 'use strict';
 const legacyByType = Object.freeze({
  beverage_tank:'tank',beverage_carbonator:'tank',
  beverage_former:'press',beverage_case_maker:'press',
  beverage_inspection:'test',beverage_dispatch:'lift',
  // Process-specific can filling/packing machines keep their procedural geometry.
  cnc:'cnc',lathe:'lathe',weld:'weld',press:'press',bench:'bench',
  test:'test',tank:'tank',paint:'paint_booth',paint_booth:'paint_booth',
  oven:'oven',lift:'lift',rack:'rack',composite_chamber:'composite_chamber',
  electronics_station:'electronics_station',optical_station:'optical_station',
  visual_inspection:'visual_inspection',integration_bench:'integration_bench',
  environment_chamber:'environment_chamber',qa_cell:'qa_cell'
 });
 const legacyByKind = Object.freeze({
  cnc:'cnc',lathe:'lathe',weld:'weld',press:'press',bench:'bench',
  test:'test',tank:'tank',paint:'paint_booth',oven:'oven',lift:'lift',
  inspection:'visual_inspection',integration:'integration_bench'
 });
 const nonMachine = new Set(['roof_panel','wall','column','fence','aisle_marker','loading_dock','storage_zone']);
 const specific = new Set(['beverage_filler','beverage_packer']);
 const provenance = Object.freeze({
  original:'Original Classic/UAV reusable colored geometry',
  specific:'Process-specific procedural machinery',
  native:'Bundled reusable reference mesh',
  custom:'User-supplied local mesh',
  fallback:'Schematic standardized cell (no equivalent equipment model)',
  none:'No operational machine geometry mapped'
 });
 function catalogName(asset,station){
  if(!asset||asset.type==='custom_mesh'||nonMachine.has(asset.type)||specific.has(asset.type))return null;
  return legacyByType[asset.type]||legacyByKind[station?.kind]||null;
 }
 function classification(asset,station,legacyLookup,nativeLookup,enabled){
  if(!asset)return {source:'none',model:null};
  if(asset.type==='custom_mesh'&&asset.mesh)return {source:'custom',model:'Local OBJ'};
  if(enabled){const candidate=catalogName(asset,station);if(candidate&&legacyLookup(candidate))return {source:'original',model:candidate};}
  if(asset.type.startsWith('beverage_'))return {source:'specific',model:asset.type};
  const direct=legacyByType[asset.type];if(direct&&legacyLookup(direct))return {source:'original',model:direct};
  if(specific.has(asset.type))return {source:'specific',model:asset.type};
  if(nativeLookup(asset.type))return {source:'native',model:asset.type};
  return {source:'fallback',model:asset.type+' · simplified'};
 }
 // Small additive cues distinguish job state without pretending to simulate
 // controller kinematics, fluid motion, physical conveyor geometry or clearances.
 function accessories(asset,station,block,cyl,w,d,h,busy,progress,overview){
  const steel='#758d99',screen='#6c9aaf',running=busy?'#2bbc85':'#8a9ca5';
  const size=Math.max(.08,Math.min(.19,w*.09,d*.09));
  block(w*.35,d*.33,0,size,size,h*.76,'#435766');
  cyl(w*.35,d*.33,h*.76,size*1.1,size*1.1,Math.max(.09,h*.09),running);
  block(w*.36,d*.14,.25*h,Math.max(.13,.16*w),.055*d,.26*h,'#d1dce0');
  block(w*.36,d*.14,.39*h,Math.max(.11,.13*w),.058*d,.075*h,screen);
  // Recorded job progress, not a physical displacement or joint coordinate.
  if(busy){const start=-.26*w,travel=.52*w;
   block(start+travel*Math.max(0,Math.min(1,progress)),-.36*d,.055*h,
     Math.max(.12,.10*w),Math.max(.08,.06*d),Math.max(.04,.035*h),'#e9bf51');
  }
  const kind=station?.kind||asset.type;
  if(kind==='tank'||asset.type==='beverage_tank'||asset.type==='beverage_carbonator'){
   block(-.38*w,0,.58*h,.08*w,.54*d,.07*h,steel);
   block(-.38*w,-.25*d,.28*h,.07*w,.07*d,.37*h,steel);
  }
 }
 function fallback(asset,station,block,cyl,w,d,h,busy,progress,overview){
  const steel='#869dab',dark='#324955',light='#c7d5db',glass='#729caf',accent=busy?'#36ba8c':'#889aa5';
  // Standardized industrial cell rather than the historical plain proxy cube.
  block(0,0,0,.92*w,.88*d,.12*h,dark);
  for(const x of [-.41,.41])for(const z of [-.39,.39])block(x*w,z*d,.12*h,.07*w,.065*d,.73*h,steel);
  block(0,0,.84*h,.9*w,.85*d,.075*h,light);
  block(0,0,.22*h,.72*w,.65*d,.11*h,steel);
  block(0,0,.37*h,.60*w,.53*d,.25*h,glass);
  const kind=station?.kind||asset.type;
  if(['test','inspection','aoi'].includes(kind)){
   block(-.18*w,0,.63*h,.09*w,.52*d,.22*h,dark);
   block(0,0,.70*h,.55*w,.06*d,.09*h,light);
  } else if(['tank','mix','blend'].includes(kind)){
   cyl(0,0,.32*h,.52*w,.48*d,.51*h,steel);
  } else if(['conveyor','packaging_cell','packing'].includes(kind)){
   block(0,0,.58*h,.85*w,.40*d,.07*h,dark);
   for(let i=0;i<4;i++){const x=(-.3+i*.2+.16*(busy?progress:0))%1;
    cyl(x*w,0,.61*h,.08*w,.09*d,.12*h,'#c9a56f');}
  } else if(kind==='press'){
   block(0,0,(.70-(busy?Math.sin(progress*Math.PI)*.10:0))*h,.62*w,.55*d,.12*h,'#e8b752');
  }
  block(.39*w,.34*d,0,.16*w,.19*d,.48*h,dark);
  block(.39*w,.35*d,.31*h,.13*w,.06*d,.12*h,glass);
  cyl(.39*w,.35*d,.45*h,.10*w,.10*d,.08*h,accent);
 }
 return Object.freeze({catalogName,classification,accessories,fallback,provenance,legacyByType,nonMachine});
})();
