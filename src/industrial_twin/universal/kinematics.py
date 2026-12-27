"""Local, bounded URDF import and position-only motion studies. No controller or safety certification."""
import math, re, xml.etree.ElementTree as ET
from copy import deepcopy
from itertools import product, combinations
from pathlib import PurePosixPath
from .assembly import transform_point,joint_value,validate_assemblies


def vector(text,n=3):
    try:v=[float(x) for x in text.split()]
    except (AttributeError,ValueError):raise ValueError('Invalid numeric vector') from None
    if len(v)!=n or not all(math.isfinite(x) for x in v):raise ValueError('Invalid numeric vector')
    return v


def unit(v):
    length=math.sqrt(sum(x*x for x in v))
    if not 1e-10<length<1e10:raise ValueError('Invalid joint axis')
    return [x/length for x in v]


def frame(node):
    a=node.find('origin')
    if a is None:return [0.,0.,0.],[0.,0.,0.]
    return vector(a.get('xyz','0 0 0')),[math.degrees(x) for x in vector(a.get('rpy','0 0 0'))]


def obj_geometry(text,scale):
    if not isinstance(text,str) or len(text.encode('utf8'))>500000:raise ValueError('OBJ file exceeds 500 KB')
    vs=[];ts=[]
    for line in text.splitlines():
        parts=line.split('#',1)[0].split()
        if not parts:continue
        if parts[0]=='v':
            v=vector(' '.join(parts[1:]));vs.append([x*s for x,s in zip(v,scale)])
            if len(vs)>3000:raise ValueError('OBJ vertex limit 3000')
        elif parts[0]=='f':
            try:
                ids=[int(x.split('/')[0]) for x in parts[1:]]
                ids=[i-1 if i>0 else len(vs)+i for i in ids]
            except ValueError:raise ValueError('Invalid OBJ face') from None
            if len(ids)!=3 or len(set(ids))!=3 or any(i<0 or i>=len(vs) for i in ids):raise ValueError('Use triangular OBJ faces with valid preceding vertices')
            ts.append(ids)
            if len(ts)>2000:raise ValueError('OBJ triangle limit 2000')
    if len(vs)<3 or not ts:raise ValueError('OBJ requires vertices and triangles')
    lo=[min(v[i] for v in vs) for i in range(3)];hi=[max(v[i] for v in vs) for i in range(3)]
    dims=[max(.01,b-a) for a,b in zip(lo,hi)];center=[(a+b)/2 for a,b in zip(lo,hi)]
    return dims,center,{'vertices':[[max(0,min(1,(x-c)/d+.5)) for x,c,d in zip(v,center,dims)] for v in vs],'triangles':ts}


def import_urdf(xml,asset,meshes=None,z_up=True):
    """Import a single rooted fixed/revolute/prismatic tree. External OBJ only via explicit uploaded files."""
    if not isinstance(xml,str) or len(xml.encode('utf8'))>500000 or '<!' in xml or not isinstance(asset,str) or not asset:raise ValueError('Select a plain URDF up to 500 KB; DTD/entity declarations forbidden')
    if type(z_up) is not bool:raise ValueError('Specify coordinate conversion')
    if meshes is None:meshes={}
    if not isinstance(meshes,dict) or len(meshes)>30:raise ValueError('Provide at most 30 explicit OBJ files')
    try:root=ET.fromstring(xml)
    except ET.ParseError:raise ValueError('Invalid URDF XML') from None
    if root.tag!='robot':raise ValueError('Expected URDF robot element')
    if any(x.tag not in ('link','joint','material','transmission','gazebo') for x in root):raise ValueError('Unsupported URDF top-level element; expand Xacro first')
    links={}
    for x in root.findall('link'):
        name=x.get('name')
        if not name or name in links or len(name)>100:raise ValueError('Invalid or duplicated URDF link name')
        links[name]=x
    if not 1<=len(links)<=30:raise ValueError('URDF limits: 1–30 source links')
    parents={};joint_names=set();warnings=[]
    for j in root.findall('joint'):
        parent=j.find('parent');child=j.find('child');name=j.get('name');kind=j.get('type')
        if not name or name in joint_names or parent is None or child is None:raise ValueError('Invalid or duplicate URDF joint')
        joint_names.add(name);a=parent.get('link');b=child.get('link')
        if a not in links or b not in links or b in parents or a==b or j.find('mimic') is not None or kind not in ('fixed','revolute','continuous','prismatic'):raise ValueError('Unsupported joint, mimic, duplicate child or missing link')
        parents[b]=(a,j)
    roots=set(links)-set(parents)
    if len(roots)!=1:raise ValueError('URDF must have a single root')
    ids={name:f'urdf-{i+1}' for i,name in enumerate(links)};rows=[];mapping=[]
    def row(k,parent,origin,rpy,kind='fixed',axis=None,limits=None):
        axis=axis or [1.,0.,0.];lim=limits or [0.,0.];q=max(lim[0],min(0.,lim[1]));return dict(id=k,asset=asset,parent=parent,type='box',origin=origin,frame_rpy=rpy,offset=[0.,0.,0.],size=[.01,.01,.01],joint=kind,axis='x',axis_vector=axis,limits=lim,keys=[[0.,q],[1.,q]],frame_only=True)
    for name,node in links.items():
        k=ids[name];mapping.append({'source_link':name,'id':k,'joint':parents[name][1].get('name') if name in parents else None})
        if name not in parents:r=row(k,'',[0.,0.,0.],[-90.,0.,0.] if z_up else [0.,0.,0.])
        else:
            par,j=parents[name];origin,rpy=frame(j);kind=j.get('type');axisnode=j.find('axis');axis=unit(vector(axisnode.get('xyz','1 0 0') if axisnode is not None else '1 0 0'));lim=[0.,0.]
            if kind=='continuous':kind='revolute';lim=[-360.,360.];warnings.append(f'{name}: continuous joint bounded to ±360° for this study')
            elif kind!='fixed':
                l=j.find('limit')
                if l is None:raise ValueError('Nonfixed joint needs explicit lower and upper limits')
                lim=vector(f"{l.get('lower')} {l.get('upper')}",2)
                if kind=='revolute':lim=[math.degrees(x) for x in lim]
            r=row(k,ids[par],origin,rpy,kind,axis,lim)
        rows.append(r)
        for i,vis in enumerate(node.findall('visual')):
            origin,rpy=frame(vis);g=vis.find('geometry')
            if g is None or len(g)!=1:raise ValueError('Visual must contain exactly one supported geometry')
            elem=g[0];v=row(f'{k}-visual-{i+1}',k,origin,rpy);v['frame_only']=False
            if elem.tag=='box':v['size']=vector(elem.get('size'))
            elif elem.tag=='cylinder':
                rad,length=vector(f"{elem.get('radius')} {elem.get('length')}",2);v['size']=[2*rad,2*rad,length];warnings.append(f'{name}: cylinder represented by bounding box')
            elif elem.tag=='sphere':
                rad=vector(elem.get('radius'),1)[0];v['size']=[2*rad]*3;warnings.append(f'{name}: sphere represented by bounding box')
            elif elem.tag=='mesh':
                filename=elem.get('filename','');base=PurePosixPath(filename.replace('\\','/')).name
                if not base.lower().endswith('.obj') or base not in meshes:raise ValueError(f'Explicitly upload matching OBJ file: {base}; no external files fetched')
                scale=vector(elem.get('scale','1 1 1'))
                if any(x<=0 or x>1000 for x in scale):raise ValueError('Mesh scales must be positive and <= 1000')
                v['size'],v['offset'],v['mesh']=obj_geometry(meshes[base],scale);v['type']='custom_mesh'
            else:raise ValueError('Unsupported URDF visual geometry')
            rows.append(v)
    fake={'geometry':{'hall':{'assets':[{'id':asset,'type':'bench'}]}},'assembly_links':{'hall':rows}};validate_assemblies(fake)
    return {'rows':rows,'mapping':mapping,'warnings':warnings,'notice':'Visual geometry only; inertial, collision tags, materials, velocity/effort limits and controller data are not imported. No STEP or Xacro support.'}


def selected(p,pid,asset):
    from .project import validate
    validate(p)
    rows=[r for r in p.get('assembly_links',{}).get(pid,[]) if r['asset']==asset]
    if not rows:raise ValueError('Select equipment with an articulated assembly')
    return rows


def solve_waypoints(p,pid,asset,tip,point,targets,tolerance=.005):
    """Bounded deterministic damped least squares, position only, sequential warm start."""
    from .project import num
    rows=selected(p,pid,asset);by={r['id']:r for r in rows}
    if not isinstance(tip,str) or tip not in by:raise ValueError('Unknown tip link')
    def validvec(v):return isinstance(v,list) and len(v)==3 and all(num(x,-30,30) for x in v)
    if not validvec(point) or not isinstance(targets,list) or not 1<=len(targets)<=20 or any(not validvec(v) for v in targets) or not num(tolerance,.0001,.1):raise ValueError('Provide 1–20 XYZ waypoints, tool offset and tolerance 0.1–100 mm')
    chain=[];k=tip
    while k:
        r=by[k]
        if r['joint']!='fixed' and r['limits'][0]<r['limits'][1]:chain.append(r)
        k=r['parent']
    if not 1<=len(chain)<=12:raise ValueError('Tip requires 1–12 movable ancestor joints')
    q={r['id']:joint_value(r,0) for r in rows};frames=[dict(q)];results=[]
    def fk(q):return transform_point(rows,tip,point,0,q)
    def err(target,actual):return math.dist(target,actual)
    # Gauss-Jordan 3x3; DLS J^T (J J^T + lambda^2 I)^-1 e.
    def solve3(a,b):
        m=[list(row)+[value] for row,value in zip(a,b)]
        for i in range(3):
            k=max(range(i,3),key=lambda j:abs(m[j][i]));m[i],m[k]=m[k],m[i];d=m[i][i];m[i]=[v/d for v in m[i]]
            for j in range(3):
                if i!=j:
                    d=m[j][i];m[j]=[v-d*w for v,w in zip(m[j],m[i])]
        return [r[-1] for r in m]
    for target in targets:
        for step in range(160):
            actual=fk(q);error=err(target,actual)
            if error<=tolerance:break
            cols=[]
            for r in chain:
                k=r['id'];h=.05 if r['joint']=='revolute' else .0001;old=q[k];q[k]=old+h;a=fk(q);q[k]=old-h;b=fk(q);q[k]=old;cols.append([(x-y)/(2*h) for x,y in zip(a,b)])
            # Normalize per-joint step units: degrees -> 25°, metres -> 0.1 m.
            scales=[25. if r['joint']=='revolute' else .1 for r in chain];cols=[[x*s for x in c] for c,s in zip(cols,scales)]
            rhs=[x-y for x,y in zip(target,actual)];mat=[[sum(c[i]*c[j] for c in cols)+(.002**2 if i==j else 0) for j in range(3)] for i in range(3)];w=solve3(mat,rhs)
            dq=[max(-1,min(1,sum(x*y for x,y in zip(c,w))))*s for c,s in zip(cols,scales)]
            improved=False
            for factor in (1,.5,.25,.125,.0625):
                trial=dict(q)
                for r,d in zip(chain,dq):trial[r['id']]=max(r['limits'][0],min(r['limits'][1],q[r['id']]+d*factor))
                if err(target,fk(trial))<error-1e-10:q=trial;improved=True;break
            if not improved:break
        actual=fk(q);e=err(target,actual);results.append({'target':target,'actual':list(actual),'error_m':e,'converged':e<=tolerance})
        if e>tolerance:return {'converged':False,'waypoints':results,'rows':None,'notice':'No motion applied. Local numerical solver may fail even for reachable targets; no orientation or collision constraints.'}
        frames.append(dict(q))
    output=deepcopy(rows)
    for r in output:
        if r['id'] in {j['id'] for j in chain}:r['keys']=[[i/(len(frames)-1),f[r['id']]] for i,f in enumerate(frames)];r.pop('source',None)
    return {'converged':True,'waypoints':results,'rows':output,'notice':'Position-only waypoints in equipment coordinates, equal normalized-time intervals; joint-linear interpolation, not Cartesian straight line or time-optimal motion. Review sampled collisions before applying.'}


def interference(p,pid,asset,samples=41):
    """Sample moving 3D world-aligned bounding boxes; conservative proxy, no continuous collision certification."""
    from .project import num
    from .geometry import proxy
    from .assembly import rotate
    if not num(samples,2,101,True):raise ValueError('Select 2–101 samples')
    rows=selected(p,pid,asset);by={r['id']:r for r in rows};pl=next(x for x in p['plants'] if x['id']==pid);assets=p['geometry'][pid]['assets'];base=next(x for x in assets if x['id']==asset)
    obstacles=[]
    for a in assets:
        if a['id']==asset or a['type'] in ('aisle_marker','camera','rfid','roof_panel'):continue
        b=proxy(a,pl['width'],pl['depth']);x=b['x']-pl['width']/2;z=b['z']-pl['depth']/2
        obstacles.append((a['id'],[x,0,z],[x+b['width'],b['height'],z+b['depth']]))
    def world(v):
        # native canvas yaw uses X/Z rotation, opposite to right-handed Y rotation
        q=rotate(v,'y',-base['yaw']);return (q[0]+base['x'],q[1],q[2]+base['z'])
    def visible(r,t):
        while r:
            if 'visible_phase' in r and not r['visible_phase'][0]<=t<=r['visible_phase'][1]:return False
            r=by.get(r['parent'])
        return True
    def overlaps(a,b):return all(min(a[2][i],b[2][i])-max(a[1][i],b[1][i])>1e-7 for i in range(3))
    hits={};checked=0
    def record(kind,a,b,t):
        k=(kind,a,b);entry=hits.setdefault(k,{'kind':kind,'first':a,'second':b,'first_phase':t,'last_phase':t,'samples':0});entry['last_phase']=t;entry['samples']+=1
    for i in range(samples):
        t=i/(samples-1);boxes=[]
        for r in rows:
            if r.get('frame_only') or not visible(r,t):continue
            verts=[world(transform_point(rows,r['id'],[o+s*d/2 for o,s,d in zip(r['offset'],sign,r['size'])],t)) for sign in product((-1,1),repeat=3)];lo=[min(v[j] for v in verts) for j in range(3)];hi=[max(v[j] for v in verts) for j in range(3)];b=(r['id'],lo,hi);boxes.append(b)
            if lo[1]<-1e-7 or lo[0]<-pl['width']/2 or hi[0]>pl['width']/2 or lo[2]<-pl['depth']/2 or hi[2]>pl['depth']/2:record('floor_or_hall_bounds',r['id'],'hall',t)
            for other in obstacles:
                checked+=1
                if overlaps(b,other):record('static_obstacle',r['id'],other[0],t)
        for a,b in combinations(boxes,2):
            checked+=1
            if overlaps(a,b):record('self_proxy',a[0],b[0],t)
    return {'samples':samples,'pair_checks':checked,'overlap_pairs':len(hits),'findings':list(hits.values())[:500], 'truncated':len(hits)>500,'notice':'Sampled AABB overlap proxies include adjacent links (expected contact possible). Other animated assemblies, roof, sensor geometry, equipment base and between-sample contacts are not checked; no safe-path conclusion.'}
