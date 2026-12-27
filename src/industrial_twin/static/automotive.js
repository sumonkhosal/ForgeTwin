/* ForgeTwin Automotive Studio 0.49: entirely synthetic automotive assembly example.
   No BMW/robot manufacturer CAD, controller programs, real industrial values, or physical outputs. */
'use strict';
const $ = id => document.getElementById(id);
const COLOR={white:[.88,.92,.98],silver:[.67,.77,.88],dark:[.10,.17,.26],steel:[.33,.45,.59],navy:[.13,.23,.38],cyan:[.26,.69,.97],mint:[.27,.81,.61],orange:[.97,.39,.11],yellow:[.98,.72,.23],brown:[.46,.35,.25],red:[.94,.33,.34],pale:[.78,.83,.93],cold:[.28,.51,.78],glass:[.20,.36,.52],green:[.26,.75,.43],wood:[.48,.30,.16],cream:[.89,.84,.74],blue:[.14,.34,.78],floor:[.32,.41,.50],wall:[.49,.60,.74],shadow:[.055,.09,.15]};
const state={doc:null,config:null,revision:0,selected:'GA-40',dirty:false,time:1510,playing:true,speed:5,
  cam:{yaw:.68,pitch:.59,dist:73,target:[0,1.8,0]},cameraView:null,drag:null,showLabels:true,showRobots:true,showConveyors:true,
  tab:'general',logs:[],frames:0,lastDraw:0,lastLabels:0,mode:'select',reportOnly:false};
let drawCalls=[],main=null,last=0,rendererReady=false;
const num=(v,p=1)=>Number(v).toLocaleString('en-GB',{maximumFractionDigits:p,minimumFractionDigits:p});
function notify(text,error=false){$('footMsg').textContent=text;$('footMsg').style.color=error?'#ef9b86':'#8dd8ac';$('hint').textContent=text;clearTimeout(notify.timer);notify.timer=setTimeout(()=>{$('hint').textContent='Drag to orbit · Mouse wheel to zoom · Right-drag to pan · Select a station'},5000)}
function log(text){const ts=Math.floor(state.time);state.logs.unshift(`${formatClock(ts)} · ${text}`);state.logs=state.logs.slice(0,35);$('eventsLog').replaceChildren(...state.logs.map(line=>{let d=document.createElement('div');d.textContent=line;return d}))}
async function get(url){let r=await fetch(url,{cache:'no-store'}),j=await r.json();if(!r.ok)throw Error(j.error||r.statusText);return j}
async function post(url,data){let r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}),j=await r.json();if(!r.ok)throw Error(j.error||r.statusText);return j}
function download(content,name,mime='application/json'){let a=document.createElement('a'),url=URL.createObjectURL(new Blob([content],{type:mime}));a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500)}
function formatClock(t){const s=Math.max(0,Math.floor(t));return [Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(v=>String(v).padStart(2,'0')).join(':')}
function selected(){return state.doc?.stations.find(st=>st.id===state.selected)}
function setDirty(){state.dirty=true;$('footMsg').textContent='UNSAVED · Scenario changed';$('simulationState').textContent='● DRAFT CONFIGURATION'}
function applyReport(data,resetDraft=true){state.doc=data;if(resetDraft){state.config=structuredClone(data.config);state.revision=data.revision;state.dirty=false}
  $('robotCount').textContent=`(${data.production.robots})`;
  $('statusOutput').textContent=`${num(data.production.available_vehicles_per_hour)} cars/h`;
  $('beltSpeed').value=state.config.line_speed_mps;
  $('availability').value=state.config.availability_pct;
  $('bottleneckLabel').textContent=(data.production.bottleneck_station_ids||[]).join(', ')||'Production paused';
  updateMetrics();renderTree();renderInspector();renderTimeline();labels();}
function updateMetrics(){if(!state.doc)return;const d=state.doc.production,t=state.time;
  $('statusCars').textContent=d.nominal_takt_s?Math.max(0,Math.floor((t-d.line_lead_time_s)/d.nominal_takt_s)+1):0;
  $('statusTime').textContent=formatClock(t);$('timecode').textContent=formatClock(t)+'.'+(Math.floor(t*10)%10);
  $('simulationState').textContent=state.playing?'● RUNNING · SIMULATED':'● PAUSED · SIMULATED';$('runningLabel').textContent=state.playing?'▶  Simulated Motion Running':'Ⅱ  Simulated Motion Paused';
  $('playTop').querySelector('span').textContent=state.playing?'Ⅱ':'▶';$('playBottom').textContent=state.playing?'❚❚':'▶'}
function renderTree(){const root=$('stationTree');root.replaceChildren();if(!state.doc)return;let last=null;const q=$('treeSearch').value.toLowerCase().trim();
  const robots=$('robotExamples');robots.replaceChildren();let rn=0;for(const st of state.doc.stations){for(let i=0;i<st.robots;i++){rn++;let b=document.createElement('button');b.textContent=`R${String(rn).padStart(2,'0')} · ${st.id} · ${st.category==='body'?'Weld/Handle':st.category==='paint'?'Paint':'Assembly'}`;b.title=`Focus robot ${rn} within ${st.name}`;b.onclick=()=>{select(st.id);focus()};robots.append(b)}}
  for(const st of state.doc.stations){const group=st.category_label;if(q&&!(`${st.id} ${st.name} ${group}`).toLowerCase().includes(q))continue;
    if(group!==last){const section=document.createElement('div');section.className='tree-section';section.textContent='▾  '+group;root.append(section);last=group}
    const row=document.createElement('button');row.className='cell-row'+(st.id===state.selected?' active':'');row.dataset.stage=st.id;
    const symbol=document.createElement('span');symbol.className='dot';symbol.textContent=st.category==='body'?'⌁':st.category==='paint'?'◈':'▧';
    const desc=document.createElement('span');desc.textContent=st.id+'  '+st.name;desc.style.cssText='overflow:hidden;text-overflow:ellipsis;white-space:nowrap';
    const robots=document.createElement('small');robots.textContent=st.robots?st.robots+'R':'';row.append(symbol,desc,robots);row.onclick=()=>select(st.id);root.append(row);
  }}
function select(id){if(!state.doc?.stations.some(x=>x.id===id))return;state.selected=id;renderTree();renderInspector();labels();log('Selected workcell '+id)}
function renderInspector(){const st=selected();if(!st)return;$('selectedTitle').textContent=st.id+' · '+st.name;
 $('selectedKind').textContent=st.category_label+' · Synthetic cell';document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('active',b.dataset.tab===state.tab));const root=$('inspector');root.replaceChildren();
 function row(a,b){const d=document.createElement('div');d.className='statrow';const name=document.createElement('span');name.textContent=a;const val=document.createElement('b');val.textContent=b;d.append(name,val);root.append(d)}
 if(state.tab==='general'){row('Cell ID',st.id);row('Type',st.category_label);row('Location (m)',`X ${st.x_m} · Z ${st.z_m}`);row('Cycle time (s)',num(state.config.station_cycle_s[st.id]));row('Robots',st.robots);row('Estimated utilization',num(st.utilization_pct)+'%');row('Evidence status','Simulation only')}
 if(state.tab==='robots'){row('Robot instances',st.robots);row('Model','Generic six-axis proxy');row('Trajectory','Procedural illustration');row('Tool','Virtual weld/handling');row('Collision verification','Not performed')}
 if(state.tab==='process'){row('Production stage',st.name);row('Category',st.category_label);row('Takt bottleneck',state.doc.production.bottleneck_station_ids.includes(st.id)?'YES':'No');const field=document.createElement('label');field.textContent='Cycle seconds';const input=document.createElement('input');input.type='number';input.id='stageCycle';input.min='15';input.max='600';input.step='1';input.value=state.config.station_cycle_s[st.id];input.onchange=()=>{let v=Number(input.value);if(!Number.isFinite(v)||v<15||v>600){notify('Cycle time must be 15–600 seconds',true);return}state.config.station_cycle_s[st.id]=v;setDirty()};field.append(input);root.append(field)}
 if(state.tab==='io'){row('Virtual sensors','Illustrative status only');row('PLC outputs','DISABLED');row('Robot controller','None connected');row('Verification','No physical data')}
 let p=document.createElement('p');p.textContent=st.details;root.append(p)}
function renderTimeline(){if(!state.doc)return;let root=$('taskRows');root.replaceChildren();let total=state.doc.production.line_lead_time_s;
 const end=Math.max(2400,Math.ceil((total+650)/300)*300);$('seek').max=end;$('seek').value=Math.min(state.time,end);
 const ticks=$('tickLabels');ticks.replaceChildren();for(let i=0;i<=8;i++){let span=document.createElement('span');span.textContent=formatClock(i*end/8).slice(3);ticks.append(span)}
 for(const st of state.doc.stations){let row=document.createElement('div');row.className='task-row';let label=document.createElement('div');label.className='task-name';label.textContent=st.id+'  '+st.name;let track=document.createElement('div');track.className='task-track';const bar=document.createElement('i');bar.className=st.category;bar.style.left=(100*st.offset_s/end)+'%';bar.style.width=Math.max(.5,100*st.cycle_s/end)+'%';track.append(bar);const time=document.createElement('span');time.className='task-duration';time.textContent=num(st.cycle_s,0)+'s';row.append(label,track,time);row.onclick=()=>{select(st.id);state.time=st.offset_s+st.cycle_s*.5;state.playing=false;updateMetrics()};root.append(row)}
}
async function evaluate(){try{state.config.line_speed_mps=Number($('beltSpeed').value);state.config.availability_pct=Number($('availability').value);let result=await post('/api/v1/automotive/evaluate',{config:state.config,time_s:state.time});applyReport(result,false);setDirty();log('Scenario recalculated');notify('Updated virtual line timing and bottleneck model')}catch(e){notify('Scenario rejected: '+e.message,true);log('Error: '+e.message)}}
async function savePlant(){try{const r=await post('/api/v1/automotive/save',{config:state.config,expected_revision:state.revision});applyReport(r,true);log('Plant configuration saved, revision '+r.revision);notify('Saved fictional automotive plant configuration')}catch(e){notify('Save failed: '+e.message,true)}}
async function resetPlant(){try{const r=await post('/api/v1/automotive/reset',{expected_revision:state.revision});applyReport(r,true);state.time=1510;log('Factory assumptions reset');notify('Default BMW-themed example restored')}catch(e){notify(e.message,true)}}
function runComparison(){if(!state.doc)return;const base=state.doc.production.available_vehicles_per_hour;let cfg=structuredClone(state.config);cfg.station_cycle_s['PT-20']=Math.max(15,cfg.station_cycle_s['PT-20']*.8);
  post('/api/v1/automotive/evaluate',{config:cfg,time_s:state.time}).then(r=>{state.playing=false;updateMetrics();$('eventsTab').click();log(`WHAT-IF / paint cycle ×0.80: ${num(r.production.available_vehicles_per_hour,1)} cars/h vs baseline ${num(base,1)} cars/h`);log('This ignores transfer blocking, buffers, quality and downtime distribution');notify('What-if result added to Event Log')}).catch(e=>notify(e.message,true))}

// Shared WebGL / software triangle renderer, reused from Foodworks.
const I=()=>[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
function mul(a,b){const o=new Array(16);for(let c=0;c<4;c++)for(let r=0;r<4;r++){let t=0;for(let k=0;k<4;k++)t+=a[k*4+r]*b[c*4+k];o[c*4+r]=t}return o}
function tr(x,y,z){let m=I();m[12]=x;m[13]=y;m[14]=z;return m}
function sc(x,y,z){let m=I();m[0]=x;m[5]=y;m[10]=z;return m}
function ry(a){const c=Math.cos(a),s=Math.sin(a);return [c,0,-s,0,0,1,0,0,s,0,c,0,0,0,0,1]}
function rx(a){const c=Math.cos(a),s=Math.sin(a);return [1,0,0,0,0,c,s,0,0,-s,c,0,0,0,0,1]}
function rz(a){const c=Math.cos(a),s=Math.sin(a);return [c,s,0,0,-s,c,0,0,0,0,1,0,0,0,0,1]}
function xform(...m){return m.reduce((a,b)=>mul(a,b),I())}
function transform(m,p){return [m[0]*p[0]+m[4]*p[1]+m[8]*p[2]+m[12],m[1]*p[0]+m[5]*p[1]+m[9]*p[2]+m[13],m[2]*p[0]+m[6]*p[1]+m[10]*p[2]+m[14]]}
const add=(a,b)=>a.map((v,i)=>v+b[i]),sub=(a,b)=>a.map((v,i)=>v-b[i]),dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],norm=a=>{let l=Math.hypot(...a)||1;return a.map(v=>v/l)};
function perspective(fovy,aspect,near,far){let f=1/Math.tan(fovy/2);let m=Array(16).fill(0);m[0]=f/aspect;m[5]=f;m[10]=(far+near)/(near-far);m[11]=-1;m[14]=2*far*near/(near-far);return m}
function lookAt(eye,target,up=[0,1,0]){let z=norm(sub(eye,target)),x=norm(cross(up,z)),y=cross(z,x);return [x[0],y[0],z[0],0,x[1],y[1],z[1],0,x[2],y[2],z[2],0,-dot(x,eye),-dot(y,eye),-dot(z,eye),1]}
function mulvec(m,v){return [m[0]*v[0]+m[4]*v[1]+m[8]*v[2]+m[12]*v[3],m[1]*v[0]+m[5]*v[1]+m[9]*v[2]+m[13]*v[3],m[2]*v[0]+m[6]*v[1]+m[10]*v[2]+m[14]*v[3],m[3]*v[0]+m[7]*v[1]+m[11]*v[2]+m[15]*v[3]]}
function viewCamera(){if(state.cameraView)return {...state.cameraView,up:[0,1,0]};const c=state.cam;return {eye:[c.target[0]+c.dist*Math.cos(c.pitch)*Math.sin(c.yaw),c.target[1]+c.dist*Math.sin(c.pitch),c.target[2]+c.dist*Math.cos(c.pitch)*Math.cos(c.yaw)],target:c.target.slice(),up:[0,1,0]}}
function pvMat(cam,aspect){return mul(perspective(50*Math.PI/180,aspect,.12,350),lookAt(cam.eye,cam.target,cam.up||[0,1,0]))}
function pointOnFloor(clientX,clientY){let rect=$('auto3d').getBoundingClientRect(),x=(clientX-rect.left)/rect.width*2-1,y=1-(clientY-rect.top)/rect.height*2,c=viewCamera(),forward=norm(sub(c.target,c.eye)),right=norm(cross(forward,[0,1,0])),up=cross(right,forward),d=norm(add(add(forward,right.map(v=>v*x*Math.tan(25*Math.PI/180)*rect.width/rect.height)),up.map(v=>v*y*Math.tan(25*Math.PI/180))));if(d[1]>=-1e-5)return null;let t=-c.eye[1]/d[1];return [c.eye[0]+d[0]*t,c.eye[2]+d[2]*t]}
function projectedPoint(p,canvas,cam){if(!canvas||!cam)return null;const m=pvMat(cam,canvas.clientWidth/canvas.clientHeight);let q=mulvec(m,[...p,1]);if(q[3]<=0)return null;let x=q[0]/q[3],y=q[1]/q[3];if(Math.abs(x)>1.4||Math.abs(y)>1.4)return null;return [(.5+.5*x)*canvas.clientWidth,(.5-.5*y)*canvas.clientHeight]}
// ======= source-owned primitive mesh geometry =======
function meshCube(){let v=[];const faces=[[[1,0,0],[1,2,6,5]],[[-1,0,0],[0,4,7,3]],[[0,1,0],[3,7,6,2]],[[0,-1,0],[0,1,5,4]],[[0,0,1],[4,5,6,7]],[[0,0,-1],[0,3,2,1]]];const corners=[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,.5,-.5],[-.5,.5,-.5],[-.5,-.5,.5],[.5,-.5,.5],[.5,.5,.5],[-.5,.5,.5]];for(const [n,ids] of faces){for(const i of [0,1,2,0,2,3])v.push(...corners[ids[i]],...n)}return new Float32Array(v)}
function meshCylinder(sides=20,r0=.5,r1=.5){let v=[];const emit=(p,n)=>v.push(...p,...n);for(let i=0;i<sides;i++){const a=2*Math.PI*i/sides,b=2*Math.PI*(i+1)/sides;let n1=[Math.cos(a),0,Math.sin(a)],n2=[Math.cos(b),0,Math.sin(b)];let a0=[r0*Math.cos(a),-.5,r0*Math.sin(a)],b0=[r0*Math.cos(b),-.5,r0*Math.sin(b)],a1=[r1*Math.cos(a),.5,r1*Math.sin(a)],b1=[r1*Math.cos(b),.5,r1*Math.sin(b)];emit(a0,n1);emit(a1,n1);emit(b1,n2);emit(a0,n1);emit(b1,n2);emit(b0,n2);emit([0,.5,0],[0,1,0]);emit(a1,[0,1,0]);emit(b1,[0,1,0]);emit([0,-.5,0],[0,-1,0]);emit(b0,[0,-1,0]);emit(a0,[0,-1,0])}return new Float32Array(v)}
function meshSphere(stacks=10,slices=16){let v=[];const emit=(p)=>{const n=norm(p);v.push(...p,...n)};for(let i=0;i<stacks;i++){const p0=-Math.PI/2+i*Math.PI/stacks,p1=-Math.PI/2+(i+1)*Math.PI/stacks;for(let j=0;j<slices;j++){const a=2*Math.PI*j/slices,b=2*Math.PI*(j+1)/slices;const vtx=(p,u)=>[.5*Math.cos(p)*Math.cos(u),.5*Math.sin(p),.5*Math.cos(p)*Math.sin(u)];const q=[vtx(p0,a),vtx(p1,a),vtx(p1,b),vtx(p0,b)];for(const idx of [0,1,2,0,2,3])emit(q[idx])}}return new Float32Array(v)}
const G={box:meshCube(),cylinder:meshCylinder(),cone:meshCylinder(20,.5,.07),sphere:meshSphere()};
function buildRenderer110(canvas){const gl=FTGraphics.safe()?null:canvas.getContext('webgl2',{antialias:false,alpha:false,depth:true,preserveDrawingBuffer:false,powerPreference:"default"});if(!gl){const fallback=canvas.getContext('2d');return fallback?{canvas,software:true,ctx2d:fallback,lastSoftware:0}:null;}
 const vs=`#version 300 es\nprecision highp float;in vec3 aPos;in vec3 aNorm;uniform mat4 uPV;uniform mat4 uModel;out vec3 vNormal;out vec3 vWorld;void main(){vec4 world=uModel*vec4(aPos,1.0);vWorld=world.xyz;vNormal=mat3(uModel)*aNorm;gl_Position=uPV*world;}`;
 const fs=`#version 300 es\nprecision highp float;in vec3 vNormal;in vec3 vWorld;uniform vec3 uColor;uniform float uGlow;out vec4 oColor;void main(){vec3 n=normalize(vNormal);float d=max(dot(n,normalize(vec3(-0.42,0.85,0.45))),0.0);float s=max(dot(n,normalize(vec3(0.45,0.65,-0.45))),0.0);vec3 color=uColor*(0.48+0.42*d+0.13*s)+uColor*uGlow*.55;float fog=clamp((length(vWorld.xz)-15.0)/70.0,0.0,.18);oColor=vec4(mix(color,vec3(.055,.105,.15),fog),1.0);}`;
 const compile=(type,src)=>{let s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s};let prog=gl.createProgram();const vert=compile(gl.VERTEX_SHADER,vs),frag=compile(gl.FRAGMENT_SHADER,fs);gl.attachShader(prog,vert);gl.attachShader(prog,frag);gl.linkProgram(prog);gl.deleteShader(vert);gl.deleteShader(frag);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(prog));gl.useProgram(prog);
 const u={pv:gl.getUniformLocation(prog,'uPV'),model:gl.getUniformLocation(prog,'uModel'),color:gl.getUniformLocation(prog,'uColor'),glow:gl.getUniformLocation(prog,'uGlow')};const meshes={};
 gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.enable(gl.CULL_FACE);gl.cullFace(gl.BACK);return {gl,prog,u,meshes,canvas};}

function prim(parent,shape,x,y,z,sx,sy,sz,color,rot=null,glow=0){let m=xform(parent,tr(x,y,z));if(rot){if(rot[0])m=mul(m,rx(rot[0]));if(rot[1])m=mul(m,ry(rot[1]));if(rot[2])m=mul(m,rz(rot[2]))}m=mul(m,sc(sx,sy,sz));drawCalls.push({shape,m,color:Array.isArray(color)?color:COLOR[color]||COLOR.silver,glow})}
const box=(m,x,y,z,w,h,d,col)=>prim(m,'box',x,y,z,w,h,d,col),cyl=(m,x,y,z,w,h,d,col,rot=null)=>prim(m,'cylinder',x,y,z,w,h,d,col,rot),ball=(m,x,y,z,d,col,glow=0)=>prim(m,'sphere',x,y,z,d,d,d,col,null,glow);
function line3(a,b,width,col){const mid=a.map((v,i)=>(v+b[i])/2),dir=sub(b,a),len=Math.hypot(...dir);if(len<1e-6)return;const rotation=Math.atan2(dir[0],dir[2]);let base=xform(tr(...mid),ry(rotation));let phi=-Math.atan2(dir[1],Math.hypot(dir[0],dir[2]));prim(base,'box',0,0,0,width,width,len,col,[phi,0,0],.06)}

function renderGL(ctx,cam){if(!FTGraphics.canRender(ctx))return;if(ctx.software){renderSoftware(ctx,cam);return}const {gl,canvas,prog,u,meshes}=ctx,rect=canvas.getBoundingClientRect(),{w,h}=FTGraphics.size(rect);if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}gl.viewport(0,0,w,h);gl.clearColor(233/255,237/255,241/255,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.useProgram(prog);gl.uniformMatrix4fv(u.pv,false,new Float32Array(pvMat(cam,w/h)));for(const d of drawCalls){const mesh=meshes[d.shape]||FTGraphics.activateMesh(ctx,d.shape,G[d.shape]);if(!mesh)continue;gl.bindVertexArray(mesh.vao);gl.uniformMatrix4fv(u.model,false,new Float32Array(d.m));gl.uniform3fv(u.color,new Float32Array(d.color));gl.uniform1f(u.glow,d.glow);gl.drawArrays(gl.TRIANGLES,0,mesh.count)}gl.bindVertexArray(null)}

/* Full procedural-mesh perspective software renderer when the browser blocks GPU WebGL.
   This renders the SAME triangles, world transforms, and cameras as WebGL; it is not a
   flat 2D hall drawing. Lower frame rate is expected without GPU acceleration. */


function renderSoftware(ctx,cam){
 const {canvas,ctx2d:c}=ctx,now=performance.now();if(now-ctx.lastSoftware<105)return;ctx.lastSoftware=now;ctx.softwareFrames=(ctx.softwareFrames||0)+1;
 const rect=canvas.getBoundingClientRect(),w=Math.max(1,rect.width),h=Math.max(1,rect.height);
 if(canvas.width!==Math.floor(w)||canvas.height!==Math.floor(h)){canvas.width=Math.floor(w);canvas.height=Math.floor(h)}
 const gr=c.createLinearGradient(0,0,0,h);gr.addColorStop(0,'#FFFFFF');gr.addColorStop(1,'#E9EDF1');c.fillStyle=gr;c.fillRect(0,0,w,h);
 const pv=pvMat(cam,w/h),polys=[];
 for(const d of drawCalls){const v=G[d.shape],combined=mul(pv,d.m);
  for(let i=0;i<v.length;i+=18){
   const pts=[],world=[];let invisible=false;
   for(let j=0;j<3;j++){
    const ix=i+j*6,p=[v[ix],v[ix+1],v[ix+2]];
    const projected=mulvec(combined,[...p,1]);if(projected[3]<=.08){invisible=true;break}
    pts.push([(.5+.5*projected[0]/projected[3])*w,(.5-.5*projected[1]/projected[3])*h]);world.push(transform(d.m,p));
   }
   if(invisible)continue;
   const minx=Math.min(...pts.map(p=>p[0])),maxx=Math.max(...pts.map(p=>p[0])),miny=Math.min(...pts.map(p=>p[1])),maxy=Math.max(...pts.map(p=>p[1]));
   if(maxx<-50||minx>w+50||maxy<-50||miny>h+50)continue;
   const normal=norm(cross(sub(world[1],world[0]),sub(world[2],world[0]))),mid=world[0].map((v,k)=>(v+world[1][k]+world[2][k])/3),eyeDir=norm(sub(cam.eye,mid));
   if(dot(normal,eyeDir)<-.05)continue;
   const light=norm([-.4,.8,.45]);let illum=.61+.38*Math.max(0,dot(normal,light))+.15*Math.max(0,dot(normal,norm([.55,.65,-.4])))+.28*d.glow;
   const col=d.color.map(ch=>Math.max(0,Math.min(255,Math.round(ch*255*illum))));
   const depth=dot(sub(mid,cam.eye),norm(sub(cam.target,cam.eye)));
   polys.push({pts,depth,fill:`rgb(${col.join(',')})`});
  }
 }
 polys.sort((a,b)=>b.depth-a.depth);
 for(const f of polys){c.beginPath();c.moveTo(f.pts[0][0],f.pts[0][1]);c.lineTo(f.pts[1][0],f.pts[1][1]);c.lineTo(f.pts[2][0],f.pts[2][1]);c.closePath();c.fillStyle=f.fill;c.fill()}
}


// ---- Procedural 3D factory geometry; geometry is illustrative, never OEM-authored. ----
const grey=[.48,.59,.71], concrete=[.34,.42,.51],steelBlue=[.29,.41,.56],fence=[.25,.38,.49],darkGlass=[.11,.24,.38];
function drawHall(){const m=I();box(m,0,-.42,0,100,.78,48,[.22,.30,.40]);box(m,0,.007,0,99.3,.045,47.3,[.23,.28,.34]);
  for(let x=-46;x<=46;x+=4){box(m,x,.041,0,.034,.006,46,[.44,.49,.55]);}
  for(let z=-22;z<=22;z+=4)box(m,0,.045,z,98,.006,.038,[.44,.49,.55]);
  // Mark the two production lanes and pedestrian safety walks.
  for(const z of [-14.3,-5.7,3.7,12.3])box(m,0,.077,z,92,.014,.095,COLOR.yellow);
  for(let x=-46;x<47;x+=2.5){box(m,x,.08,-18,.75,.012,.085,COLOR.yellow);box(m,x,.08,18,.75,.012,.085,COLOR.yellow)}
  // Hall columns, steel roof trusses and luminous strip lights.
  for(let x=-48;x<=48;x+=12){for(const z of [-22,22]){box(m,x,5.5,z,.42,11,.42,grey);box(m,x,10.9,z,.9,.35,.9,COLOR.steel)}box(m,x,10.75,0,.24,.22,44,grey);for(let z=-18;z<=18;z+=9)box(m,x,10.48,z,3.1,.13,.33,COLOR.white)}
  for(let z=-22;z<=22;z+=11){box(m,0,10.85,z,98,.18,.22,steelBlue);box(m,0,9.8,z,98,.08,.09,grey)}
  // Industrial wall panels and simple skylight strips, left partly open for visibility.
  for(let x=-48;x<=48;x+=8){box(m,x,5.7,-23.8,7.9,9.8,.12,[.44,.54,.65]);
    box(m,x,8.4,-23.67,5.6,1.45,.06,COLOR.glass)}
  for(let z=-22;z<=-12;z+=10){box(m,-49.4,5.6,z,.14,9.5,9.8,[.44,.54,.65]);box(m,49.4,5.6,z,.14,9.5,9.8,[.44,.54,.65])}
  // Mark overhead zones with cyan/blue banners in the 3D workcell, no trademark logo.
  for(const [x,z,w,col] of [[-24,-15,15,COLOR.blue],[15,-15,11,COLOR.cold],[0,16,23,COLOR.blue]]){
    box(m,x,7.7,z,w,.9,.16,col);box(m,x-w*.34,8.55,z,.1,1.2,.12,grey);box(m,x+w*.34,8.55,z,.1,1.2,.12,grey)}
  // Maintenance lockers, tool cabinets and side equipment.
  for(let i=0;i<10;i++){let x=-43+i*9;box(m,x,.62,19.6,1.7,1.18,1.1,i%2?COLOR.blue:COLOR.steel);box(m,x,1.18,20.2,1.5,.06,.06,COLOR.silver)}
}
function conveyor(x,z,l=9.6,reverse=false){const m=xform(tr(x,0,z),ry(reverse?Math.PI:0));
  box(m,0,.64,0,l,.24,2.66,COLOR.steel);box(m,0,.79,0,l,.08,2.48,COLOR.dark);
  for(const side of [-1.31,1.31]){box(m,0,.96,side,l,.25,.16,COLOR.silver);for(let xx=-l/2+.6;xx<l/2;xx+=1.5){box(m,xx,.37,side,.13,.7,.16,COLOR.steel)}}
  for(let xx=-l/2+.26;xx<l/2;xx+=.57)cyl(m,xx,.85,0,.13,2.37,.13,COLOR.silver,[Math.PI/2,0,0]);
  for(let xx=-l/2+.5;xx<l/2;xx+=1.4){box(m,xx,.90,-1.45,.15,.12,.11,COLOR.yellow);box(m,xx,.90,1.45,.15,.12,.11,COLOR.yellow)}
}
function drawConveyors(){if(!state.showConveyors)return;for(let i=0;i<7;i++)conveyor(-41+i*10.5,-10,i===6?11:9.5,false);
  for(let i=0;i<7;i++)conveyor(35-i*10.8,8,i===6?8:10.1,true);
  // Turntable / lift link from paint to general assembly.
  box(I(),35,.75,-1,2.5,.21,18,COLOR.steel);box(I(),35,.87,-1,2.15,.09,18,COLOR.dark);
  for(let z=-9;z<9;z+=1.2){box(I(),34.5,.96,z,.16,.11,.13,COLOR.yellow);box(I(),35.5,.96,z,.16,.11,.13,COLOR.yellow)}
}
function controlCabinet(x,z){box(I(),x,.95,z,1.1,1.7,.6,COLOR.silver);box(I(),x,1.33,z+.33,.64,.43,.07,COLOR.glass);ball(I(),x+.28,1.0,z+.36,.12,COLOR.green,.4);box(I(),x-.32,.79,z+.34,.19,.1,.06,COLOR.red)}
function drawFixture(st){const m=xform(tr(st.x_m,0,st.z_m));box(m,0,.2,0,6.9,.24,4.3,[.32,.38,.43]);
  for(let x=-2;x<=2;x+=2)for(const z of [-1.4,1.4]){box(m,x,.58,z,.25,.72,.25,COLOR.yellow);box(m,x,.97,z,.75,.09,.56,COLOR.silver)}
  // Side mesh cells kept partly open for visibility.
  if(st.category==='body'){
    for(let x=-4.2;x<=4.2;x+=1.9){box(m,x,1.3,-4.5,.09,2.6,.09,COLOR.yellow);box(m,x,1.3,4.5,.09,2.6,.09,COLOR.yellow)}
    for(let z of [-4.5,4.5]){box(m,0,2.55,z,8.8,.06,.09,COLOR.yellow);box(m,0,.4,z,8.8,.05,.08,COLOR.yellow)}
    // Enclosure details and a virtual machine panel.
    controlCabinet(st.x_m-3.7,st.z_m-5.3)
  }
  if(st.category==='paint'){
    box(m,0,6.0,-3.8,8.5,.35,.3,steelBlue);box(m,0,6.0,3.8,8.5,.35,.3,steelBlue);
    for(let xx of [-4.0,4.0])for(let zz of [-3.8,3.8])box(m,xx,3.2,zz,.14,5.9,.14,grey);
    for(let xx=-3;xx<=3;xx+=1.5)box(m,xx,5.9,0,.38,.08,7.6,COLOR.cold)
  }
  if(st.id==='GA-10'){ // Body-handling gantry.
    for(let xx of [-2.7,2.7])for(let zz of [-3,3])box(m,xx,3.6,zz,.18,6.8,.18,COLOR.yellow);
    box(m,0,6.7,0,6.2,.3,6.1,COLOR.yellow);box(m,0,5.45,0,1.5,2.25,.25,COLOR.orange)
  }
  if(st.id==='GA-40'){box(m,0,.56,0,2.5,.72,1.75,COLOR.orange);box(m,0,1.15,0,2.0,.34,1.3,COLOR.dark)}
  if(st.category==='testing'){box(m,0,3.4,0,6.5,.18,5.2,COLOR.silver);for(let xx of [-3.05,3.05])for(let z of [-2.5,2.5])box(m,xx,1.75,z,.14,3.5,.14,COLOR.steel);
  for(let i=0;i<4;i++)cyl(m,-2+i*1.3,.69,0,.37,2.9,.37,COLOR.dark,[Math.PI/2,0,0])}
}
function robotAt(st,index,phase,robotNumber){const n=st.robots;if(!n)return;const left=index%2===0,offset=(Math.floor(index/2)-(Math.ceil(n/2)-1)/2)*1.9;
  const side=left?-3.15:3.15;const x=st.x_m+offset,z=st.z_m+side;
  const wobble=.38*Math.sin(phase+index*.75+robotNumber*.17),base=I();
  const shoulder=[x,1.65,z],elbow=[x+(left?.8:-.8)+.55*wobble,3.7+.28*Math.sin(phase*1.3),z+(left?1.05:-1.05)],
   wrist=[st.x_m+offset*.7+1.02*Math.sin(phase*.7),2.0+.18*Math.cos(phase),st.z_m+(left?1.06:-1.06)],tip=[wrist[0],1.55,wrist[2]+(left?.6:-.6)];
  box(base,x,.32,z,1.0,.59,1.05,COLOR.dark);cyl(base,x,.76,z,.68,.84,.68,COLOR.orange);
  ball(base,...shoulder,.64,COLOR.orange);line3(shoulder,elbow,.56,COLOR.orange);ball(base,...elbow,.54,COLOR.orange);
  line3(elbow,wrist,.47,COLOR.orange);ball(base,...wrist,.45,COLOR.steel);line3(wrist,tip,.23,COLOR.steel);
  ball(base,...tip,.24,COLOR.cyan,.15);
  // Welding spark visualization is illustrative and only in body cells.
  if(st.category==='body'&&state.playing&&Math.sin(phase*2+robotNumber)>0.3){ball(base,tip[0],tip[1]-.11,tip[2],.27,COLOR.cyan,1);
    for(let i=0;i<3;i++)ball(base,tip[0]+.16*Math.sin(phase+i*2),tip[1]-.18-i*.13,tip[2]+.15*Math.cos(phase*2+i),.055,COLOR.white,.8)}
}
function drawExtraFixtures(){
  // Five additional tooling stands beyond the 13 workcell bases (18 named fixtures total).
  for(let i=0;i<5;i++){let x=-39+i*12,z=-17.3;box(I(),x,.32,z,1.45,.55,1.15,COLOR.steel);
    for(let side of [-.45,.45])box(I(),x+side,1.02,z,.13,.95,.16,COLOR.yellow);
    box(I(),x,1.54,z,1.25,.14,.90,COLOR.silver)}
}
function drawRobots(){if(!state.showRobots||!state.doc)return;let globalIndex=0;for(const st of state.doc.stations){for(let i=0;i<st.robots;i++){let phase=state.time*.007*state.config.robot_speed_pct/80+i*.36+globalIndex*.31;robotAt(st,i,phase,globalIndex);globalIndex++}}}
function carBody(m,painted,complete,color){const paint=painted?color:COLOR.silver,white=COLOR.white;
  // Long wheelbase sedan-inspired procedural vehicle, deliberately generic.
  box(m,0,1.48,0,5.45,.72,2.44,paint);box(m,1.85,1.88,0,1.65,.28,2.28,paint);box(m,-1.92,1.90,0,1.28,.24,2.25,paint);
  box(m,-.14,2.62,0,2.47,.18,2.04,paint);
  for(const zz of [-1.06,1.06]){box(m,-1.35,2.22,zz,.25,.97,.16,paint);box(m,.95,2.17,zz,.22,1.0,.16,paint);
    if(!painted){box(m,-.26,1.73,zz,2.13,.14,.12,white)}else{box(m,-.19,2.17,zz,.93,.66,.08,COLOR.glass);box(m,-1.82,1.47,zz,.1,.33,.2,COLOR.silver)}}
  // Windshield / rear glass, and roof slope represented by rotated planes.
  prim(m,'box',1.18,2.29,0,.15,.79,2.01,COLOR.glass,[0,0,.57]);prim(m,'box',-1.45,2.25,0,.13,.77,2.00,COLOR.glass,[0,0,-.48]);
  if(!painted){ // skeleton / missing doors for body-in-white
    for(const xx of [-.75,.55])for(const zz of [-1.14,1.14])box(m,xx,1.65,zz,.10,1.2,.09,COLOR.steel);
    box(m,0,1.21,0,4.8,.11,1.97,COLOR.dark);box(m,0,2.58,0,.10,.08,2.1,COLOR.steel)
  }else{
    for(const zz of [-1.23,1.23]){box(m,0,1.46,zz,2.7,.67,.07,paint);box(m,-.35,1.5,zz,.10,.12,.11,COLOR.silver)}
    // schematic grilles, headlights and taillights; no actual OEM brand asset.
    for(const zz of [-.49,.49]){box(m,2.75,1.55,zz,.09,.28,.57,COLOR.dark);box(m,2.76,1.82,zz*2.1,.08,.15,.25,COLOR.white);
      box(m,-2.74,1.65,zz*.95,.1,.17,.45,COLOR.red)}
  }
  if(complete){for(const xx of [-1.70,1.70])for(const zz of [-1.18,1.18]){cyl(m,xx,.87,zz,.91,.26,.91,COLOR.dark,[Math.PI/2,0,0]);cyl(m,xx,.87,zz+(zz>0?.14:-.14),.48,.08,.48,COLOR.silver,[Math.PI/2,0,0])}}
  else{for(const xx of [-1.7,1.7])for(const zz of [-1.18,1.18])ball(m,xx,.9,zz,.25,COLOR.dark)}
}
function cars(){if(!state.doc||!state.doc.production.nominal_takt_s)return;const st=state.doc.stations,takt=state.doc.production.nominal_takt_s,limit=state.doc.production.line_lead_time_s;
  // The production time offsets are displayed exactly as in the process timeline.
  for(let i=0;i<state.config.vehicles_in_view;i++){
    const elapsed=state.time-i*takt;if(elapsed<0||elapsed>limit+150)continue;
    let index=st.findIndex((s,idx)=>elapsed>=s.offset_s&&(elapsed<s.end_s||idx===st.length-1));if(index<0)continue;
    const stage=st[index],next=st[Math.min(index+1,st.length-1)];let frac=Math.max(0,Math.min(1,(elapsed-stage.offset_s)/stage.cycle_s));
    const transferFrac=Math.max(.12,Math.min(.75,.35*.25/state.config.line_speed_mps));
    const moving=Math.max(0,(frac-(1-transferFrac))/transferFrac),x=stage.x_m+(next.x_m-stage.x_m)*moving,z=stage.z_m+(next.z_m-stage.z_m)*moving;
    const painted=index>=7,complete=index>=11;const carColor=i%4===0?[.18,.37,.70]:i%4===1?[.87,.89,.94]:i%4===2?[.62,.69,.75]:[.91,.93,.97];
    const m=xform(tr(x,0,z),ry(index>=7?Math.PI:0));carBody(m,painted,complete,carColor)
  }
}
function makeScene(){drawCalls=[];drawHall();drawConveyors();if(!state.doc)return;for(const st of state.doc.stations)drawFixture(st);drawExtraFixtures();drawRobots();cars();}
function labels(){if(!state.doc||!state.showLabels)return $('sceneLabels').replaceChildren();const root=$('sceneLabels');root.replaceChildren();const canvas=$('auto3d'),cam=viewCamera();
  for(const s of state.doc.stations){const p=projectedPoint([s.x_m,5.0,s.z_m],canvas,cam);if(!p)continue;
    if(p[0]<30||p[0]>canvas.clientWidth-30||p[1]<30||p[1]>canvas.clientHeight-30)continue;
    if(state.cam.dist>60&&!(['BS-20','PT-20','GA-30','GA-40','FT-10'].includes(s.id)))continue;
    let tag=document.createElement('div');tag.className='station-tag'+(state.selected===s.id?' active':'');tag.style.left=p[0]+'px';tag.style.top=p[1]+'px';tag.textContent=s.id+' · '+s.name;root.append(tag)}
}
function pick(clientX,clientY){if(!state.doc)return null;let c=$('auto3d'),r=c.getBoundingClientRect(),best=null,min=70;for(const s of state.doc.stations){const p=projectedPoint([s.x_m,2,s.z_m],c,viewCamera());if(!p)continue;let d=Math.hypot(p[0]-(clientX-r.left),p[1]-(clientY-r.top));if(d<min){min=d;best=s.id}}return best}
function cameraHome(){state.cameraView=null;state.cam={yaw:.68,pitch:.59,dist:73,target:[0,1.8,0]};$('viewPill').textContent='ISOMETRIC';labels()}
function focus(){let st=selected();if(!st)return;state.cameraView=null;state.cam={yaw:.70,pitch:.56,dist:28,target:[st.x_m,2.0,st.z_m]};$('viewPill').textContent=st.id+' · FOCUS';labels()}
function objExport(){if(!state.doc)return;makeScene();let out=['# ForgeTwin automotive factory v0.49','# Synthetic geometry, metres, Y-up, not OEM CAD or production geometry'];let count=0;
 for(const [i,d] of drawCalls.entries()){let v=G[d.shape];out.push('g synthetic_'+i);for(let j=0;j<v.length;j+=6){let pt=transform(d.m,[v[j],v[j+1],v[j+2]]);out.push('v '+pt.map(q=>q.toFixed(4)).join(' '))}
   for(let j=0;j<v.length/6;j+=3)out.push('f '+(count+j+1)+' '+(count+j+2)+' '+(count+j+3));count+=v.length/6}
 download(out.join('\n'),'forgetwin-automotive-synthetic-scene.obj','text/plain');log('Synthetic geometry exported as OBJ')}
function setup(){const canvas=$('auto3d');canvas.oncontextmenu=e=>e.preventDefault();
 canvas.addEventListener('pointerdown',e=>{canvas.setPointerCapture(e.pointerId);state.drag={x:e.clientX,y:e.clientY,startX:e.clientX,startY:e.clientY,button:e.button,moved:false};canvas.classList.add('dragging')});
 canvas.addEventListener('pointermove',e=>{let d=state.drag;if(!d)return;let dx=e.clientX-d.x,dy=e.clientY-d.y;d.x=e.clientX;d.y=e.clientY;d.moved||=Math.hypot(e.clientX-d.startX,e.clientY-d.startY)>5;if(!d.moved)return;
  if(d.button===2){state.cam.target[0]-=dx*state.cam.dist*.001;state.cam.target[2]+=dy*state.cam.dist*.001}
  else{state.cam.yaw-=dx*.006;state.cam.pitch=Math.max(.13,Math.min(1.47,state.cam.pitch+dy*.006))}state.cameraView=null});
 canvas.addEventListener('pointerup',e=>{if(state.drag&&!state.drag.moved){const id=pick(e.clientX,e.clientY);if(id)select(id)}state.drag=null;canvas.classList.remove('dragging')});
 canvas.addEventListener('pointercancel',()=>{state.drag=null;canvas.classList.remove('dragging')});
 canvas.addEventListener('wheel',e=>{e.preventDefault();state.cameraView=null;state.cam.dist=Math.max(10,Math.min(235,state.cam.dist*Math.exp(e.deltaY*.001)))},{passive:false});
 $('treeSearch').addEventListener('input',renderTree);
 $('savePlant').onclick=savePlant;$('applySetup').onclick=evaluate;$('resetPlant').onclick=resetPlant;
 $('compareButton').onclick=runComparison;$('exportReport').onclick=()=>{if(!state.doc)return;download(JSON.stringify({source:'SIMULATED',revision:state.revision,report:state.doc,limitations:state.doc.warnings},null,2),'automotive_factory_study_v049.json');log('Automotive scenario report exported')};
 $('downloadData').onclick=()=>{if(!state.doc)return;download(JSON.stringify({schema_version:'forgetwin-auto-motion-evidence-1',source:'SIMULATED',time_s:state.time,model:state.doc,limitations:['Procedural car and robot animation; no physical motion validation']},null,2),'automotive_plant_motion_evidence.json')};
 $('exportObj').onclick=objExport;
 $('topView').onclick=()=>{state.cam.yaw=.005;state.cam.pitch=1.46;state.cam.dist=125;state.cam.target=[0,0,0];$('viewPill').textContent='TOP VIEW'};
 $('resetView').onclick=cameraHome;$('frameAll').onclick=cameraHome;$('focusStation').onclick=focus;
 $('zoomIn').onclick=()=>{state.cam.dist=Math.max(10,state.cam.dist*.8)};$('zoomOut').onclick=()=>{state.cam.dist=Math.min(235,state.cam.dist*1.2)};
 $('selectTool').onclick=()=>{state.mode='select';$('selectTool').classList.add('active');$('orbitTool').classList.remove('active');notify('Click a workcell to inspect it')};
 $('orbitTool').onclick=()=>{state.mode='orbit';$('orbitTool').classList.add('active');$('selectTool').classList.remove('active');notify('Drag within the viewport to orbit')};
 $('showLabels').onclick=()=>{state.showLabels=!state.showLabels;$('showLabels').classList.toggle('active',state.showLabels);labels()};
 $('showRobots').onclick=()=>{state.showRobots=!state.showRobots;$('showRobots').classList.toggle('active',state.showRobots)};
 $('showConveyors').onclick=()=>{state.showConveyors=!state.showConveyors;$('showConveyors').classList.toggle('active',state.showConveyors)};
 function toggle(){state.playing=!state.playing;updateMetrics();log(state.playing?'Motion resumed':'Motion paused')}
 $('playTop').onclick=toggle;$('playBottom').onclick=toggle;
 $('jumpStart').onclick=()=>{state.time=0;state.playing=false;updateMetrics()};$('jumpEnd').onclick=()=>{state.time=Number($('seek').max);state.playing=false;updateMetrics()};
 function step(v){state.time=Math.max(0,Math.min(Number($('seek').max),state.time+v));state.playing=false;updateMetrics();$('seek').value=state.time;labels()}
 $('stepTime').onclick=()=>step(10);$('backStep').onclick=()=>step(-10);$('forwardStep').onclick=()=>step(10);$('resetTime').onclick=()=>step(-state.time+1510);
 $('simSpeed').onchange=()=>{state.speed=Number($('simSpeed').value);log('Playback speed '+state.speed+'×')};
 $('seek').oninput=()=>{state.time=Number($('seek').value);state.playing=false;updateMetrics()};
 document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{state.tab=b.dataset.tab;renderInspector()});
 $('timelineTab').onclick=()=>{$('eventsLog').hidden=true;$('taskRows').hidden=false;$('timelineTab').classList.add('active');$('eventsTab').classList.remove('active')};
 $('eventsTab').onclick=()=>{$('eventsLog').hidden=false;$('taskRows').hidden=true;$('eventsTab').classList.add('active');$('timelineTab').classList.remove('active')};
 $('analyticsTab').onclick=()=>{runComparison()};
 window.addEventListener('beforeunload',e=>{if(state.dirty){e.preventDefault();e.returnValue=''}});
}
function frame(ts){if(!FTGraphics.visible()){last=ts;requestAnimationFrame(frame);return}const dt=last?Math.max(0,Math.min(.12,(ts-last)/1000)):0;last=ts;
 if(state.playing&&state.doc){state.time+=dt*state.speed;if(state.time>Number($('seek').max))state.time=0;}
 if(state.doc&&ts-state.lastDraw>(main?.software?200:45)){state.lastDraw=ts;makeScene();renderGL(main,viewCamera());state.frames++;}
 if(state.doc&&ts-state.lastLabels>950){state.lastLabels=ts;labels()}
 if(state.doc){updateMetrics();$('seek').value=state.time}
 requestAnimationFrame(frame)
}
async function boot(){setup();try{main=makeRenderer($('auto3d'));if(!main)throw Error('No WebGL2 or Canvas 2D renderer');rendererReady=true;$('modePill').textContent=main.software?'SOFTWARE 3D':'WEBGL 3D';if(main.software)log('WebGL unavailable; using slower perspective triangle renderer')}catch(e){$('graphicsError').hidden=false;$('graphicsError').textContent='Unable to load 3D renderer: '+e.message;notify(e.message,true)}
 try{const r=await get('/api/v1/automotive?time_s=1510');applyReport(r,true);log('Loaded 13 automotive workcells, 24 robots, 14 conveyors');log('All car bodies, controllers, sensors and manufacturing operations are simulated')}
 catch(e){notify('Automotive plant API unavailable: '+e.message,true)}
 if(rendererReady)requestAnimationFrame(frame)
}
document.addEventListener('DOMContentLoaded',boot);

function makeRenderer(canvas){return FTGraphics.create(canvas,buildRenderer110,()=>{state.lastDraw=0});}
