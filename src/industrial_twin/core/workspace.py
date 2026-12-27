"""Versioned operator workspaces for the offline, simulation-only reference pilot.

No vendor CAD geometry, physical controls, or claims of safety-rated clearance.
"""
from __future__ import annotations
import math
from .catalog import ASSETS

HALL = (14.0, 11.0)
DEFAULT_POSITIONS = {a['asset_id']: list(a['position']) for a in ASSETS}


def validate_layout(positions: dict) -> dict:
    """Validate rectangles on the drawing; this is NOT an industrial safety clearance audit."""
    if not isinstance(positions, dict) or set(positions) != set(DEFAULT_POSITIONS):
        raise ValueError('Layout must specify exactly the seven registered equipment assets')
    cleaned = {}
    for asset in ASSETS:
        key = asset['asset_id']
        pos = positions[key]
        if not isinstance(pos, (list, tuple)) or len(pos) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) for v in pos):
            raise ValueError('Each asset requires three finite numeric coordinates')
        x, y, z = map(float, pos)
        if z != float(asset['position'][2]):
            raise ValueError('Z coordinate is fixed in the 2D layout editor')
        sx, sy, _ = asset['size']
        if not sx / 2 <= x <= HALL[0] - sx / 2 or not sy / 2 <= y <= HALL[1] - sy / 2:
            raise ValueError(f'{asset["name"]} extends outside the hall boundary')
        cleaned[key] = [round(x, 3), round(y, 3), z]
    # Safety clearances, doors and real robot swept volumes are NOT assessed here.
    # This is a plan-view footprint collision check only.
    for i, a in enumerate(ASSETS):
        for b in ASSETS[i + 1:]:
            ax, ay, _ = cleaned[a['asset_id']]
            bx, by, _ = cleaned[b['asset_id']]
            if abs(ax - bx) < (a['size'][0] + b['size'][0])/2 + 0.1 and abs(ay - by) < (a['size'][1] + b['size'][1])/2 + 0.1:
                raise ValueError(f'Footprints conflict: {a["name"]} / {b["name"]} (0.1 m drawing margin)')
    return cleaned
