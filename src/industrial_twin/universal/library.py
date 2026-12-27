"""Installation-local immutable equipment templates. Projects embed copies for portability."""
from copy import deepcopy
import hashlib,json
from .geometry import validate_assets

class EquipmentLibrary:
    def __init__(self,store):
        self.store=store
        with store.lock,store.db:
            store.db.execute('CREATE TABLE IF NOT EXISTS universal_equipment_library (digest TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, bytes INTEGER NOT NULL)')

    def save(self,asset):
        if not isinstance(asset,dict):raise ValueError('Equipment template must be an object')
        a=deepcopy(asset);a.update(id='template',x=0,z=0,yaw=0)
        validate_assets([a],500,500)
        body=json.dumps(a,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False);n=len(body.encode())
        if n>1_000_000:raise ValueError('Equipment template exceeds 1 MB')
        key=hashlib.sha256(body.encode()).hexdigest();st=self.store
        with st.lock,st.db:
            if not st.db.execute('SELECT 1 FROM universal_equipment_library WHERE digest=?',(key,)).fetchone():
                count,size=st.db.execute('SELECT COUNT(*),COALESCE(SUM(bytes),0) FROM universal_equipment_library').fetchone()
                if count>=256 or size+n>32_000_000:raise ValueError('Equipment library capacity reached; remove unused templates')
                st.db.execute('INSERT INTO universal_equipment_library VALUES(?,?,?,?,?)',(key,a['name'],a['type'],body,n))
        return {'id':key,'name':a['name'],'type':a['type'],'bytes':n}

    def list(self):
        with self.store.lock:
            return [dict(zip(('id','name','type','bytes'),row)) for row in self.store.db.execute('SELECT digest,name,kind,bytes FROM universal_equipment_library ORDER BY name,digest')]

    def get(self,key):
        if not isinstance(key,str) or len(key)!=64:raise ValueError('Invalid template ID')
        with self.store.lock:
            row=self.store.db.execute('SELECT body FROM universal_equipment_library WHERE digest=?',(key,)).fetchone()
        if not row:raise ValueError('Equipment template not found')
        if hashlib.sha256(row[0].encode()).hexdigest()!=key:raise ValueError('Equipment template integrity failure')
        return json.loads(row[0])

    def remove(self,key):
        self.get(key)
        with self.store.lock,self.store.db:
            self.store.db.execute('DELETE FROM universal_equipment_library WHERE digest=?',(key,))
        return {'removed':key}
