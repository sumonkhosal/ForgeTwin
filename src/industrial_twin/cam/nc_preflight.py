"""Fail-closed shallow preflight of a tiny generated RS274 linear-motion subset.
NOT a controller, cutter, workholding, stock-removal or safety validator.
Reject unsupported dialect features rather than guessing their semantics.
"""
from __future__ import annotations
import math
import re
from .toolpath import MACHINE
VALID_G={'G0','G1','G17','G21','G54','G90','G94'}
VALID_M={'M3','M5','M6','M30'}
TOKEN=re.compile(r'([A-Z])([-+]?\d+(?:\.\d+)?)')

def preflight(text,safe_z_mm=8.):
    if not isinstance(text,str) or not 1<=len(text)<=85000:raise ValueError('NC program must have 1..85000 characters')
    if type(safe_z_mm) not in (int,float) or not math.isfinite(safe_z_mm) or not 0<=safe_z_mm<=100:raise ValueError('Invalid safe Z')
    position=[0.,0.,float(safe_z_mm)];mode=None;errors=[];movements=0;ended=False
    for i,raw in enumerate(text.splitlines(),1):
        line=re.sub(r'\([^)]*\)','',raw).split(';',1)[0].strip().upper()
        if not line:continue
        cursor=0;coords={}
        for match in TOKEN.finditer(line):
            if line[cursor:match.start()].strip():errors.append(f'L{i}: unsupported token');break
            cursor=match.end();axis,value=match.groups();val=float(value)
            if not math.isfinite(val):errors.append(f'L{i}: nonfinite parameter');continue
            if axis in 'GM':
                valint=int(val)
                if valint!=val:errors.append(f'L{i}: invalid {axis} code');continue
                token=axis+str(valint)
                if axis=='G':
                    if token not in VALID_G:errors.append(f'L{i}: unsupported {token}')
                    elif token in ('G0','G1'):mode=token
                elif token not in VALID_M:errors.append(f'L{i}: unsupported {token}')
                elif token=='M30':ended=True
            elif axis in 'XYZFS':coords[axis]=val
            elif axis=='T':
                if int(val)!=val or val<1 or val>100:errors.append(f'L{i}: invalid tool number')
            else:errors.append(f'L{i}: unsupported {axis} word')
        else:
            if line[cursor:].strip():errors.append(f'L{i}: unsupported suffix')
        if any(axis in coords for axis in 'XYZ'):
            if mode is None:errors.append(f'L{i}: move before G0/G1 mode');continue
            next_pos=[coords.get(ax,old) for ax,old in zip('XYZ',position)]
            if not (0<=next_pos[0]<=MACHINE['x_travel_mm'] and 0<=next_pos[1]<=MACHINE['y_travel_mm'] and -MACHINE['z_travel_mm']<=next_pos[2]<=100):errors.append(f'L{i}: travel outside generic profile')
            if mode=='G0' and next_pos[:2]!=position[:2] and (position[2]<safe_z_mm-1e-7 or next_pos[2]<safe_z_mm-1e-7):errors.append(f'L{i}: horizontal rapid below assumed safe Z')
            position=next_pos;movements+=1
    if not ended:errors.append('Missing M30 program end')
    if len(errors)>100:errors=errors[:100]+['Additional errors omitted']
    return {'syntax_subset_passed':not errors,'controller_validated':False,'real_machine_safe':False,'movement_count':movements,'errors':errors,'limitations':['Only G0/G1 XYZ absolute linear reference coordinates plus minimal modal codes are understood.','Does not handle arcs, canned cycles, coordinate offsets, cutter compensation, macros, machine axes, tool-length offsets, clamping or stock removal.','A passing result DOES NOT authorize executing on a CNC.']}
