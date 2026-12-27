"""Append-only engineering scenario configuration revisions, bound to a virtual PLM release.
This changes executable scenario parameters, not physical drawings or CAD.
"""
import json
from .plm import digest

class ChangeStore:
    def __init__(self,store,products):
        self.store=store;self.products=products
        with store.lock:
            store.db.execute('CREATE TABLE IF NOT EXISTS engineering_configs(network TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(network,revision))');store.db.commit()
    def _records(self,key):
        n=self.products.network(key)
        rows=self.store.db.execute('SELECT payload FROM engineering_configs WHERE network=? ORDER BY revision',(key,)).fetchall();out=[json.loads(x[0]) for x in rows]
        for i,r in enumerate(out):
            if r['revision']!=i+1 or r['previous']!=(out[i-1]['sha256'] if i else None) or r['sha256']!=digest({k:v for k,v in r.items() if k!='sha256'}):raise ValueError('Engineering configuration history integrity failure')
            n.validate(r['config'])
        return out
    def history(self,key):
        with self.store.lock:return {'history':self._records(key),'product_sha256':self.products.current(key)['sha256']}
    def release(self,key,expected,product_sha256,config,note):
        if type(expected) is not int or not isinstance(note,str) or not 1<=len(note.strip())<=400:raise ValueError('Expected revision and nonempty change note required')
        n=self.products.network(key);c=n.validate(config)
        with self.store.lock:
            records=self._records(key);current=self.products.current(key);last=records[-1] if records else None
            if expected!=len(records):raise ValueError('Engineering revision conflict; reload history')
            if product_sha256!=current['sha256']:raise ValueError('Product revision conflict; reload history')
            if last and last['config']==c and last['product_sha256']==product_sha256:raise ValueError('No engineering configuration change')
            old=last['config'] if last else n.DEFAULT
            changes=[{'key':k,'before':old.get(k),'after':c.get(k)} for k in sorted(set(old)|set(c)) if old.get(k)!=c.get(k)]
            record={'revision':expected+1,'previous':last['sha256'] if last else None,'product_sha256':product_sha256,'config':c,'config_binding':digest({'definition':product_sha256,'configuration':c}),'change_note':note.strip(),'changes':changes}
            record['sha256']=digest(record);self.store.db.execute('INSERT INTO engineering_configs VALUES (?,?,?)',(key,record['revision'],json.dumps(record,allow_nan=False)));self.store.db.commit();return record
