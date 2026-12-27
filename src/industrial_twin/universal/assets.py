"""Portable, deduplicated asset packages for universal project transport/storage.

The simulation and release hashes still consume the exact legacy logical project.
Library entries are shared mesh values, not instance transforms or operational data.
No filesystem paths or executable assets are accepted by this codec.
"""
import json

FORMAT = 'forgetwin-asset-package-1'
FILE_LIMIT = 16_000_000
REQUEST_LIMIT = 20_000_000
EXPANDED_MESH_LIMIT = 128_000_000
MAX_MESHES = 4096


def _json_size(value):
    return len(json.dumps(value, separators=(',', ':'), allow_nan=False))


def _map_assets(value, fn):
    """Transform only recognized project/request/release mesh locations."""
    if not isinstance(value, dict):
        raise ValueError('Asset package payload must be an object')
    out = dict(value)
    if 'geometry' in value:
        g = value['geometry']
        if not isinstance(g, dict):
            raise ValueError('Invalid geometry')
        out['geometry'] = {k: {**v, 'assets': _assets(v['assets'], fn)} for k, v in g.items()
                           if isinstance(v, dict) and 'assets' in v}
        if len(out['geometry']) != len(g):
            raise ValueError('Invalid plant geometry')
    if 'assembly_links' in value:
        links=value['assembly_links']
        if not isinstance(links,dict): raise ValueError('Invalid assembly links')
        out['assembly_links']={k:_assets(rows,fn) for k,rows in links.items()}
    if 'material_visuals' in value:
        rows=value['material_visuals']
        if not isinstance(rows,dict): raise ValueError('Invalid material visual assignments')
        out['material_visuals']={k:{**r,'asset':fn(r['asset'])} if isinstance(r,dict) and isinstance(r.get('asset'),dict) and r['asset'].get('type')=='custom_mesh' else r for k,r in rows.items()}
    if 'assets' in value:
        out['assets'] = _assets(value['assets'], fn)
    for key in ('project', 'release', 'template'):
        if key in value:
            out[key] = _map_assets(value[key], fn)
    return out


def _assets(rows, fn):
    if not isinstance(rows, list):
        raise ValueError('Invalid assets')
    return [fn(a) if isinstance(a, dict) and a.get('type') == 'custom_mesh' else a for a in rows]


def pack(value):
    """Keep old format if no geometry repeats (backward compatibility)."""
    meshes, lookup, identity = [], {}, {}
    count = expanded = 0
    sizes = []
    def replace(a):
        nonlocal count, expanded
        if 'mesh' not in a or 'mesh_ref' in a:
            raise ValueError('Invalid embedded mesh')
        mesh = a['mesh']
        count += 1
        ref = identity.get(id(mesh))
        if ref is None:
            key = json.dumps(mesh, sort_keys=True, separators=(',', ':'), allow_nan=False)
            if key not in lookup:
                lookup[key] = len(meshes)
                meshes.append(mesh)
                sizes.append(len(key))
            ref = identity[id(mesh)] = lookup[key]
        expanded += sizes[ref]
        if expanded > EXPANDED_MESH_LIMIT:
            raise ValueError('Expanded geometry budget exceeded')
        return {**{k: v for k, v in a.items() if k != 'mesh'}, 'mesh_ref': ref}
    payload = _map_assets(value, replace)
    if count == len(meshes):
        return value
    if len(meshes) > MAX_MESHES:
        raise ValueError('Mesh library limit exceeded')
    return {'format': FORMAT, 'payload': payload, 'meshes': meshes}


def unpack(value):
    if not isinstance(value, dict) or value.get('format') != FORMAT:
        return value
    if set(value) != {'format', 'payload', 'meshes'} or not isinstance(value['meshes'], list) or not 1 <= len(value['meshes']) <= MAX_MESHES:
        raise ValueError('Invalid asset package')
    meshes = value['meshes']
    sizes = [_json_size(m) for m in meshes]
    seen = set()
    expanded = 0
    def replace(a):
        nonlocal expanded
        ref = a.get('mesh_ref')
        if 'mesh' in a or type(ref) is not int or not 0 <= ref < len(meshes):
            raise ValueError('Missing or invalid mesh reference')
        seen.add(ref)
        expanded += sizes[ref]
        if expanded > EXPANDED_MESH_LIMIT:
            raise ValueError('Expanded geometry budget exceeded')
        return {**{k: v for k, v in a.items() if k != 'mesh_ref'}, 'mesh': meshes[ref]}
    out = _map_assets(value['payload'], replace)
    if len(seen) != len(meshes):
        raise ValueError('Unused mesh library entries')
    return out
