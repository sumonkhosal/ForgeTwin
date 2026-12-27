/* v2.01 adapter: original multiplant renderer isolated from legacy global state. */
const ConnectedRenderer=(()=>{
let drawCalls=[];const COLOR={silver:[.67,.74,.79]};let ctx=null;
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
function pvMat(cam,aspect){return mul(perspective(50*Math.PI/180,aspect,.12,cam.far||350),lookAt(cam.eye,cam.target,cam.up||[0,1,0]))}
function pointOnFloor(clientX,clientY){let rect=$('auto3d').getBoundingClientRect(),x=(clientX-rect.left)/rect.width*2-1,y=1-(clientY-rect.top)/rect.height*2,c=viewCamera(),forward=norm(sub(c.target,c.eye)),right=norm(cross(forward,[0,1,0])),up=cross(right,forward),d=norm(add(add(forward,right.map(v=>v*x*Math.tan(25*Math.PI/180)*rect.width/rect.height)),up.map(v=>v*y*Math.tan(25*Math.PI/180))));if(d[1]>=-1e-5)return null;let t=-c.eye[1]/d[1];return [c.eye[0]+d[0]*t,c.eye[2]+d[2]*t]}
function projectedPoint(p,canvas,cam){if(!canvas||!cam)return null;const m=pvMat(cam,canvas.clientWidth/canvas.clientHeight);let q=mulvec(m,[...p,1]);if(q[3]<=0)return null;let x=q[0]/q[3],y=q[1]/q[3];if(Math.abs(x)>1.4||Math.abs(y)>1.4)return null;return [(.5+.5*x)*canvas.clientWidth,(.5-.5*y)*canvas.clientHeight]}
// ======= source-owned primitive mesh geometry =======
function meshCube(){let v=[];const faces=[[[1,0,0],[1,2,6,5]],[[-1,0,0],[0,4,7,3]],[[0,1,0],[3,7,6,2]],[[0,-1,0],[0,1,5,4]],[[0,0,1],[4,5,6,7]],[[0,0,-1],[0,3,2,1]]];const corners=[[-.5,-.5,-.5],[.5,-.5,-.5],[.5,.5,-.5],[-.5,.5,-.5],[-.5,-.5,.5],[.5,-.5,.5],[.5,.5,.5],[-.5,.5,.5]];for(const [n,ids] of faces){for(const i of [0,1,2,0,2,3])v.push(...corners[ids[i]],...n)}return new Float32Array(v)}
function meshCylinder(sides=20,r0=.5,r1=.5){let v=[];const emit=(p,n)=>v.push(...p,...n);for(let i=0;i<sides;i++){const a=2*Math.PI*i/sides,b=2*Math.PI*(i+1)/sides;let n1=[Math.cos(a),0,Math.sin(a)],n2=[Math.cos(b),0,Math.sin(b)];let a0=[r0*Math.cos(a),-.5,r0*Math.sin(a)],b0=[r0*Math.cos(b),-.5,r0*Math.sin(b)],a1=[r1*Math.cos(a),.5,r1*Math.sin(a)],b1=[r1*Math.cos(b),.5,r1*Math.sin(b)];emit(a0,n1);emit(a1,n1);emit(b1,n2);emit(a0,n1);emit(b1,n2);emit(b0,n2);emit([0,.5,0],[0,1,0]);emit(b1,[0,1,0]);emit(a1,[0,1,0]);emit([0,-.5,0],[0,-1,0]);emit(a0,[0,-1,0]);emit(b0,[0,-1,0])}return new Float32Array(v)}
function meshSphere(stacks=10,slices=16){let v=[];const emit=(p)=>{const n=norm(p);v.push(...p,...n)};for(let i=0;i<stacks;i++){const p0=-Math.PI/2+i*Math.PI/stacks,p1=-Math.PI/2+(i+1)*Math.PI/stacks;for(let j=0;j<slices;j++){const a=2*Math.PI*j/slices,b=2*Math.PI*(j+1)/slices;const vtx=(p,u)=>[.5*Math.cos(p)*Math.cos(u),.5*Math.sin(p),.5*Math.cos(p)*Math.sin(u)];const q=[vtx(p0,a),vtx(p1,a),vtx(p1,b),vtx(p0,b)];for(const idx of [0,1,2,0,2,3])emit(q[idx])}}return new Float32Array(v)}
const G={box:meshCube(),cylinderLow:meshCylinder(8),cylinder:meshCylinder(16),cone:meshCylinder(10,.5,.07),sphere:meshSphere(6,10)};
function buildRenderer110(canvas){const gl=FTGraphics.safe()?null:canvas.getContext('webgl2',{antialias:false,alpha:false,depth:true,preserveDrawingBuffer:false,powerPreference:"default"});if(!gl){const fallback=canvas.getContext('2d');return fallback?{canvas,software:true,ctx2d:fallback,lastSoftware:0}:null;}
 const vs=`#version 300 es\nprecision highp float;in vec3 aPos;in vec3 aNorm;uniform mat4 uPV;uniform mat4 uModel;out vec3 vNormal;out vec3 vWorld;void main(){vec4 world=uModel*vec4(aPos,1.0);vWorld=world.xyz;vNormal=transpose(inverse(mat3(uModel)))*aNorm;gl_Position=uPV*world;}`;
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


/* Clip one 3D triangle against near clip plane w >= wMin in clip space, preserving world XYZ. */
function clipTriNear(verts, wMin=.12){
 let cur=verts;const out=[];
 for(let i=0;i<cur.length;i++){
  const a=cur[i],b=cur[(i+1)%cur.length],ain=a.c[3]>=wMin,bin=b.c[3]>=wMin;
  if(ain&&bin){out.push(b);continue;}
  if(ain!==bin){
   const t=(wMin-a.c[3])/(b.c[3]-a.c[3]);
   out.push({c:a.c.map((v,k)=>v+(b.c[k]-v)*t),w:a.w.map((v,k)=>v+(b.w[k]-v)*t)});
   if(bin)out.push(b);
  }
 }
 const tris=[];for(let i=1;i+1<out.length;i++)tris.push([out[0],out[i],out[i+1]]);
 return tris;
}
/* Subdivide large axis-aligned box faces in software mode so long walls/slabs depth-sort accurately against machines. */
function boxSubdivTris(m,tile=4.5){
 const sx=Math.hypot(m[0],m[1],m[2]),sy=Math.hypot(m[4],m[5],m[6]),sz=Math.hypot(m[8],m[9],m[10]);
 if(Math.max(sx,sy,sz)<=tile)return null;
 const nx=Math.min(18,Math.max(1,Math.ceil(sx/tile))),ny=Math.min(8,Math.max(1,Math.ceil(sy/tile))),nz=Math.min(18,Math.max(1,Math.ceil(sz/tile)));
 const faces=[[1,0,0,ny,nz,(u,v)=>[.5,u-.5,v-.5]],[-1,0,0,ny,nz,(u,v)=>[-.5,v-.5,u-.5]],[0,1,0,nx,nz,(u,v)=>[u-.5,.5,v-.5]],[0,-1,0,nx,nz,(u,v)=>[v-.5,-.5,u-.5]],[0,0,1,nx,ny,(u,v)=>[u-.5,v-.5,.5]],[0,0,-1,nx,ny,(u,v)=>[v-.5,u-.5,-.5]]];
 const tris=[];
 for(const [ax,ay,az,nu,nv,pt] of faces){
  const n=norm([m[0]*ax+m[4]*ay+m[8]*az,m[1]*ax+m[5]*ay+m[9]*az,m[2]*ax+m[6]*ay+m[10]*az]);
  for(let iu=0;iu<nu;iu++)for(let iv=0;iv<nv;iv++){
   const u0=iu/nu,u1=(iu+1)/nu,v0=iv/nv,v1=(iv+1)/nv;
   const a=pt(u0,v0),b=pt(u1,v0),c=pt(u1,v1),d=pt(u0,v1);
   tris.push([a,b,c,n],[a,c,d,n]);
  }
 }
 return tris;
}
function renderSoftware(ctx,cam){
 const {canvas,ctx2d:c}=ctx,now=performance.now();ctx.lastSoftware=now;ctx.softwareFrames=(ctx.softwareFrames||0)+1;
 const rect=canvas.getBoundingClientRect(),w=Math.max(1,rect.width),h=Math.max(1,rect.height);
 if(canvas.width!==Math.floor(w)||canvas.height!==Math.floor(h)){canvas.width=Math.floor(w);canvas.height=Math.floor(h)}
 const gr=c.createLinearGradient(0,0,0,h);gr.addColorStop(0,'#E9EDF1');gr.addColorStop(1,'#FFFFFF');c.fillStyle=gr;c.fillRect(0,0,w,h);
 const pv=pvMat(cam,w/h),fwd=norm(sub(cam.target,cam.eye)),light=norm([-.4,.8,.45]),rim=norm([.55,.65,-.4]),polys=[];
 for(const d of drawCalls){
  const v=G[d.shape],subTris=d.shape==='box'?boxSubdivTris(d.m):null;
  const emitTri=(p0,p1,p2,faceNormal)=>{
   const worldPts=[transform(d.m,p0),transform(d.m,p1),transform(d.m,p2)];
   const n=faceNormal||norm(cross(sub(worldPts[1],worldPts[0]),sub(worldPts[2],worldPts[0])));
   const rawMid=worldPts[0].map((val,k)=>(val+worldPts[1][k]+worldPts[2][k])/3);
   if(dot(n,norm(sub(cam.eye,rawMid)))<-.08)return;
   const clipVerts=worldPts.map(wp=>({w:wp,c:mulvec(pv,[...wp,1])}));
   const clipped=clipVerts.every(q=>q.c[3]>=.12)?[clipVerts]:clipVerts.every(q=>q.c[3]<.12)?[]:clipTriNear(clipVerts,.12);
   for(const tri of clipped){
    const pts=tri.map(q=>[(.5+.5*q.c[0]/q.c[3])*w,(.5-.5*q.c[1]/q.c[3])*h]);
    const minx=Math.min(...pts.map(p=>p[0])),maxx=Math.max(...pts.map(p=>p[0])),miny=Math.min(...pts.map(p=>p[1])),maxy=Math.max(...pts.map(p=>p[1]));
    if(maxx<-50||minx>w+50||maxy<-50||miny>h+50)continue;
    const mid=tri[0].w.map((val,k)=>(val+tri[1].w[k]+tri[2].w[k])/3);
    const illum=.61+.38*Math.max(0,dot(n,light))+.15*Math.max(0,dot(n,rim))+.28*d.glow;
    const col=d.color.map(ch=>Math.max(0,Math.min(255,Math.round(ch*255*illum))));
    const depth=dot(sub(mid,cam.eye),fwd),dist=Math.hypot(mid[0]-cam.eye[0],mid[1]-cam.eye[1],mid[2]-cam.eye[2]);
    polys.push({pts,depth,dist,baseY:mid[1],layer:d.layer??1,fill:`rgb(${col.join(',')})`});
   }
  };
  if(subTris){for(const [a,b,q,n] of subTris)emitTri(a,b,q,n);}
  else{for(let i=0;i<v.length;i+=18)emitTri([v[i],v[i+1],v[i+2]],[v[i+6],v[i+7],v[i+8]],[v[i+12],v[i+13],v[i+14]],null);}
 }
 polys.sort((a,b)=>a.layer!==b.layer?a.layer-b.layer:a.layer<=1?(a.baseY!==b.baseY?a.baseY-b.baseY:b.dist-a.dist):(b.dist-a.dist||b.depth-a.depth));
 for(const f of polys){c.beginPath();c.moveTo(f.pts[0][0],f.pts[0][1]);c.lineTo(f.pts[1][0],f.pts[1][1]);c.lineTo(f.pts[2][0],f.pts[2][1]);c.closePath();c.fillStyle=f.fill;c.fill();if(ctx.solidEdges){c.strokeStyle=f.fill;c.lineWidth=.6;c.stroke()}}
}




const rgb=c=>Array.isArray(c)?c:typeof c==='string'&&/^#[0-9a-f]{6}$/i.test(c)?[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)/255):COLOR.silver;
function meshData(mesh){const out=[];const vs=mesh.vertices.map(v=>[v[0]-.5,v[1]-.5,v[2]-.5]);for(const t of mesh.triangles){const a=vs[t[0]],b=vs[t[1]],c=vs[t[2]],n=norm(cross(sub(b,a),sub(c,a)));for(const v of [a,b,c])out.push(...v,...n);}return new Float32Array(out);}
let meshKeys=new WeakMap(),meshSerial=0;const legacy=new Map();
async function loadLegacyCatalog(){for(const file of ['classic_assets.json','uav_assets.json']){const response=await fetch('/'+file);if(!response.ok)throw Error('Legacy catalog unavailable: '+file);const data=await response.json();for(const [name,a] of Object.entries(data.assets)){if(legacy.has(name))continue;const [lo,hi]=a.bounds_m;const dims=hi.map((v,i)=>v-lo[i]);const parts=a.parts.map((part,i)=>{const key='legacy_'+name+'_'+i,v=part.triangles.slice();for(let j=0;j<v.length;j+=6){for(let k=0;k<3;k++)v[j+k]=(v[j+k]-lo[k])/Math.max(.001,dims[k])-.5;const n=norm([v[j+3]*dims[0],v[j+4]*dims[1],v[j+5]*dims[2]]);for(let k=0;k<3;k++)v[j+3+k]=n[k];}G[key]=new Float32Array(v);return {key,color:part.rgb,faces:v.length/18,tag:part.color};});legacy.set(name,{parts,faces:a.faces});}}}
function legacyParts(name){return legacy.get(name)||null;}

function clearMeshes(){if(ctx)FTGraphics.trim(ctx);for(const key of Object.keys(G))if(key.startsWith('nativeMesh'))delete G[key];meshKeys=new WeakMap();meshSerial=0;}
function present(canvas,objects,cam,refresh){if(!ctx){ctx=FTGraphics.create(canvas,buildRenderer110,refresh);if(!ctx)throw Error('Perspective renderer unavailable');ctx.solidEdges=true;}if(ctx.lost)throw Error('Perspective graphics context lost; switch view or recover.');drawCalls=[];let meshFallbacks=0;for(const d of objects){const parent=xform(tr(d.origin[0],0,d.origin[1]),ry(-d.yaw));let shape=d.shape;if(shape==='mesh'){let key=meshKeys.get(d.mesh);if(!key){if(meshSerial>=320){shape='box';meshFallbacks++;}else{key='nativeMesh'+(++meshSerial);G[key]=meshData(d.mesh);meshKeys.set(d.mesh,key);}}if(key)shape=key;}if(shape==='legacy'){const a=legacy.get(d.model);if(a){for(const part of a.parts){prim(parent,part.key,d.x,d.y,d.z,d.w,d.h,d.d,d.tint&&part.tag==='paint'?d.tint:part.color,null,d.glow||0);drawCalls.at(-1).layer=d.layer??2;}continue;}shape='box';}prim(parent,shape,d.x,d.y,d.z,d.w,d.h,d.d,rgb(d.color),d.rot||null,d.glow||0);drawCalls.at(-1).layer=d.layer??2;}renderGL(ctx,cam);return {software:!!ctx.software,objects:drawCalls.length,meshFallbacks};}
return {present,clearMeshes,projectedPoint,loadLegacyCatalog,legacyParts};
})();
