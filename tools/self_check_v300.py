"""Offline built-in acceptance of the five bundled ForgeTwin 3.0 scenarios."""
from pathlib import Path
import json,sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'src'))
from industrial_twin.universal_project import validate,simulate
from industrial_twin.universal_assets import unpack

rows=[]
for file in sorted((root/'examples/showcases').glob('*.json')):
 if file.name=='MANIFEST.json':continue
 raw=json.loads(file.read_text(encoding='utf-8'))
 project=unpack(raw) if raw.get('format')=='forgetwin-asset-package-1' else raw
 validate(project)
 result=simulate(project)
 g=result.get('genealogy') or {}
 audit=result['summary']['audit_errors'];gaudit=g.get('summary',{}).get('audit_errors',-1)
 if audit or gaudit:raise AssertionError((file.name,audit,gaudit))
 rows.append((file.name,result['summary']['delivered']))
print('PASS: validated and simulated',len(rows),'projects; all ledgers balanced')
for name,delivered in rows:print(' ',name,':',delivered,'delivered (synthetic)')
