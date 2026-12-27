/* Local WebGL/software renderer reused from ForgeTwin automotive. */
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
const G={box:meshCube(),cylinder:meshCylinder(10),cone:meshCylinder(10,.5,.07),sphere:meshSphere(6,10)};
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
 const {canvas,ctx2d:c}=ctx,now=performance.now();ctx.lastSoftware=now;ctx.softwareFrames=(ctx.softwareFrames||0)+1;
 const rect=canvas.getBoundingClientRect(),w=Math.max(1,rect.width),h=Math.max(1,rect.height);
 if(canvas.width!==Math.floor(w)||canvas.height!==Math.floor(h)){canvas.width=Math.floor(w);canvas.height=Math.floor(h)}
 const gr=c.createLinearGradient(0,0,0,h);gr.addColorStop(0,'#E9EDF1');gr.addColorStop(1,'#FFFFFF');c.fillStyle=gr;c.fillRect(0,0,w,h);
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
   polys.push({pts,depth,layer:d.layer??1,fill:`rgb(${col.join(',')})`});
  }
 }
 polys.sort((a,b)=>a.layer-b.layer||b.depth-a.depth);
 for(const f of polys){c.beginPath();c.moveTo(f.pts[0][0],f.pts[0][1]);c.lineTo(f.pts[1][0],f.pts[1][1]);c.lineTo(f.pts[2][0],f.pts[2][1]);c.closePath();c.fillStyle=f.fill;c.fill();if(ctx.solidEdges){c.strokeStyle=f.fill;c.lineWidth=.6;c.stroke()}}
}



function makeRenderer(canvas){return FTGraphics.create(canvas,buildRenderer110,()=>{if(typeof render==='function')render()});}
