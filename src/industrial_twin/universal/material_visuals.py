"""Explicit catalog-based visual assignments; never a DES input."""
from functools import lru_cache
from importlib import resources
import json

@lru_cache(maxsize=1)
def model_ids():
    return frozenset(json.loads(resources.files("industrial_twin").joinpath("static", "universal_product_catalog_v180.json").read_text(encoding="utf8")))

def validate_material_visuals(p, maps):
    from .project import num
    rows=p.get('material_visuals', {})
    if not isinstance(rows, dict) or len(rows)>250:
        raise ValueError('Invalid material visual assignments')
    for mid, row in rows.items():
        if mid not in maps['materials'] or not isinstance(row, dict) or not num(row.get('scale'),.01,10):
            raise ValueError(f'{mid}: invalid material visual model or scale')
        if set(row)=={'model','scale'} and isinstance(row['model'],str) and row['model'] in model_ids():
            continue
        if set(row)=={'model','scale','asset'} and row['model']=='custom' and isinstance(row['asset'],dict) and row['asset'].get('type')=='custom_mesh':
            from .geometry import validate_assets
            a=row['asset']; dims=a.get('params')
            if not isinstance(dims,dict) or set(dims)!={'width','height','depth'} or any(not num(v,.001,100) for v in dims.values()):
                raise ValueError(f'{mid}: invalid material visual dimensions')
            validate_assets([{**a,'params':{'width':1,'height':1,'depth':1}}],10000,10000)
            continue
        raise ValueError(f'{mid}: invalid material visual model or scale')
