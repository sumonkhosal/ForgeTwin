"""Import a user-owned/permitted GLB with explicit provenance into the Godot catalog.
Does not perform or imply legal license verification or machine safety validation.
"""
import argparse, hashlib, json, os, re, shutil, struct, tempfile
from pathlib import Path

DEST=Path(__file__).resolve().parent.parent/'godot_factory'/'assets'/'custom'

def parse_glb(path):
    path=Path(path)
    if not path.is_file() or path.suffix.lower()!='.glb':
        raise ValueError('A local .glb file is required (STEP/IGES must first be converted externally)')
    if not 20<=path.stat().st_size<=100*1024*1024:
        raise ValueError('GLB size outside supported 20 B..100 MB')
    with path.open('rb') as f:
        hdr=f.read(20)
        if len(hdr)<20 or hdr[:4]!=b'glTF' or struct.unpack_from('<I',hdr,4)[0]!=2:
            raise ValueError('Invalid glTF 2.0 binary header')
        size=struct.unpack_from('<I',hdr,8)[0]
        if size!=path.stat().st_size or hdr[16:20]!=b'JSON':
            raise ValueError('Invalid GLB JSON chunk or total size')
        n=struct.unpack_from('<I',hdr,12)[0]
        if n<2 or n>10*1024*1024:
            raise ValueError('GLB JSON chunk exceeds limit')
        payload=hdr[20:20]+f.read(n)
        obj=json.loads(payload.decode('utf-8').rstrip(' \x00'))
        if str(obj.get('asset',{}).get('version',''))!='2.0':
            raise ValueError('Unsupported GLB asset version')
        if not obj.get('scenes') and not obj.get('nodes') and not obj.get('meshes'):
            raise ValueError('No mesh/scene/node content in GLB')
    return {'bytes':size,'nodes':len(obj.get('nodes',[])),'meshes':len(obj.get('meshes',[]))}

def install(path,name,license_id,source,permission):
    if not re.fullmatch(r'[a-z][a-z0-9_]{2,55}',name):
        raise ValueError('Asset ID must be lowercase ASCII letters, digits and underscores')
    for field,value in [('license',license_id),('source',source),('permission',permission)]:
        if not isinstance(value,str) or not 5<=len(value.strip())<=500:
            raise ValueError(field+' provenance statement required (5..500 characters)')
    result=parse_glb(path)
    DEST.mkdir(parents=True,exist_ok=True)
    dst=DEST/(name+'.glb')
    if dst.exists():raise FileExistsError('Asset already registered; never overwrite licensed assets implicitly')
    records_path=DEST/'authorized_assets.json'
    records=json.loads(records_path.read_text(encoding='utf-8')) if records_path.exists() else {'schema':'forgetwin-authorized-assets-v1','assets':{}}
    if name in records['assets']:raise FileExistsError('Asset ID already registered')
    data=Path(path).read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    records['assets'][name]={'source':source,'license':license_id,'permission_evidence':permission,
      'sha256':digest,'imported_bytes':result['bytes'],'mesh_count':result['meshes'],
      'validation':'structure-only; axes, units, origin, geometry accuracy and kinematics not validated'}
    # Install atomically on the same filesystem. No extraction or asset scripts executed.
    fd,tmp=tempfile.mkstemp(prefix='.asset_',dir=DEST,suffix='.tmp')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
        os.replace(tmp,dst)
        records_path.write_text(json.dumps(records,indent=2,sort_keys=True),encoding='utf-8')
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
    return {'path':str(dst),'sha256':digest,**result}

def main():
    p=argparse.ArgumentParser(description='Import an expressly authorized glTF/GLB CAD asset. No license clearance is performed by this tool.')
    p.add_argument('glb',type=Path);p.add_argument('--name',required=True)
    p.add_argument('--license',dest='license_id',required=True)
    p.add_argument('--source',required=True)
    p.add_argument('--permission',required=True)
    args=p.parse_args()
    print(json.dumps(install(args.glb,args.name,args.license_id,args.source,args.permission),indent=2))
if __name__=='__main__':main()
